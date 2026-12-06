"""Account-level password throttling and opt-in encrypted TOTP."""
import logging
from datetime import timedelta
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from cryptography.fernet import Fernet, InvalidToken
import pyotp
from apps.audit_logs.services import record_audit
from apps.notifications.services import notify_employee

logger = logging.getLogger(__name__)

def resolve_login_account(identifier):
    users = get_user_model().objects
    user = users.filter(username=identifier).first()
    if user is None:
        user = users.filter(employee_code=identifier).first()
    if user is None and "@" in identifier:
        candidates = list(users.filter(email__iexact=identifier, is_active=True)[:2])
        if len(candidates) == 1:
            user = candidates[0]
    return user

def is_locked(user, now=None):
    return bool(user and user.login_locked_until and user.login_locked_until > (now or timezone.now()))

def note_failure(user):
    # Caller holds the user row lock inside the login transaction.
    now = timezone.now()
    if is_locked(user, now):
        return
    if not user.login_failure_since or now-user.login_failure_since >= timedelta(minutes=15) or user.login_locked_until:
        user.login_failure_since = now
        user.login_failure_count = 0
        user.login_locked_until = None
    user.login_failure_count += 1
    if user.login_failure_count >= 8:
        user.login_locked_until = now + timedelta(minutes=15)
        event = record_audit(action="security_login_lockout", entity_type="accounts.User", entity_id=str(user.pk),
                             metadata={"until":user.login_locked_until.isoformat()})
        from apps.employees.models import Employee
        recipients = Employee.objects.filter(is_active=True,user__is_active=True).filter(
            Q(user__is_superuser=True)|Q(user__groups__name="System Administrator")).distinct().select_related("user")
        for employee in recipients:
            notify_employee(employee,title="Security alert: temporary login restriction",
                            message="Repeated authentication failures triggered a temporary restriction. Review the Security Centre.",
                            deduplication_key="security-lockout:"+str(event.pk))
    user.save(update_fields=["login_failure_count","login_failure_since","login_locked_until"])

def clear_failures(user):
    if user.login_failure_count or user.login_locked_until:
        user.login_failure_count=0
        user.login_failure_since=None
        user.login_locked_until=None
        user.save(update_fields=["login_failure_count","login_failure_since","login_locked_until"])

def fernet():
    key = getattr(settings,"MFA_ENCRYPTION_KEY","")
    if not key:
        raise ValueError("MFA encryption key is not configured")
    return Fernet(key.encode("ascii"))

def accept_totp(user, code):
    # Called under the same account lock as password verification.
    if not isinstance(code,str) or len(code)!=6 or not code.isascii() or not code.isdigit():
        return False
    try:
        secret=fernet().decrypt(user.mfa_secret_encrypted.encode("ascii")).decode("ascii")
        totp=pyotp.TOTP(secret)
        step=int(timezone.now().timestamp())//30
        for candidate in (step,step-1,step+1):
            if candidate>user.mfa_last_step and constant_time_compare(totp.generate_otp(candidate),code):
                user.mfa_last_step=candidate
                user.save(update_fields=["mfa_last_step"])
                return True
    except (ValueError, InvalidToken, UnicodeError):
        logger.error("MFA verification unavailable; check deployment key configuration")
    return False
