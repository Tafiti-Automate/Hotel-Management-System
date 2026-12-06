"""Read-only, installation-wide security overview for authorized IT administrators."""
from datetime import timedelta
from ipaddress import ip_address

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, Max, Q
from django.db.models.functions import TruncDate
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.views import IsHotelSystemAdministrator
from apps.audit_logs.models import AuditLog
from apps.audit_logs.services import record_audit


def masked_address(value):
    if not value:
        return "Unavailable"
    try:
        addr = ip_address(value)
        if addr.version == 4:
            return ".".join(str(addr).split(".")[:2]) + ".*.*"
        return ":".join(addr.exploded.split(":")[:2]) + ":…"
    except ValueError:
        return "Unavailable"


def can_revoke(actor, target):
    if actor.pk == target.pk:
        return False
    privileged = target.is_superuser or target.groups.filter(name="System Administrator").exists()
    return actor.is_superuser or not privileged


class SecurityCentreView(APIView):
    permission_classes = [IsHotelSystemAdministrator]
    http_method_names = ["get", "head", "options"]

    def get(self, request):
        now = timezone.now()
        tz = timezone.get_current_timezone()
        today = timezone.localdate(now, tz)
        start = today - timedelta(days=6)
        failures = AuditLog.objects.filter(action="login_failed", created_at__date__gte=start)
        counts = dict(failures.annotate(day=TruncDate("created_at", tzinfo=tz)).values("day").annotate(count=Count("pk")).values_list("day", "count"))
        trend = [{"date": (start + timedelta(days=i)).isoformat(), "count": counts.get(start + timedelta(days=i), 0)} for i in range(7)]
        # Only observed recorded failures. An IP signal is not evidence of compromise.
        signals = AuditLog.objects.filter(action="login_failed", created_at__gte=now-timedelta(hours=24), ip_address__isnull=False).order_by().values("ip_address").annotate(count=Count("pk"), last_seen=Max("created_at")).filter(count__gte=5).order_by("-count", "-last_seen")
        recent_signals = [{"source": masked_address(row["ip_address"]), "count": row["count"], "last_seen": row["last_seen"], "severity": "high" if row["count"] >= 10 else "medium"} for row in signals[:20]]
        users = get_user_model().objects
        restricted = users.filter(Q(login_locked_until__gt=now) | Q(is_active=False) | Q(must_change_password=True) | Q(employee_profile__is_active=False) | Q(employee_profile__branch__is_active=False)).distinct()
        accounts = []
        for user in restricted.select_related("employee_profile__branch").order_by("username")[:30]:
            employee = getattr(user, "employee_profile", None)
            reason = ("Account disabled" if not user.is_active else "Temporary login lock" if user.login_locked_until and user.login_locked_until>now else "Password setup required" if user.must_change_password else "Employment or property inactive")
            accounts.append({"user": user.get_full_name() or user.username, "reason": reason, "status": "Restricted"})
        # Do not claim a live browser/device count; idle expiry and Django admin
        # sessions are not represented in this metric. Never return token keys.
        credentials = Token.objects.filter(created__gt=now-timedelta(seconds=int(getattr(settings,"AUTH_TOKEN_MAX_AGE_SECONDS",14400))),user__is_active=True,user__must_change_password=False).exclude(Q(user__employee_profile__is_active=False) | Q(user__employee_profile__branch__is_active=False))
        distribution = list(credentials.order_by().values("user__account_type").annotate(count=Count("pk")).order_by("user__account_type"))
        session_records = [
            {"user_id": str(credential.user_id), "user": credential.user.get_full_name() or credential.user.username,
             "issued_at": credential.created, "account_type": credential.user.account_type,
             "can_revoke": can_revoke(request.user, credential.user)}
            for credential in credentials.select_related("user").order_by("-created")[:30]
        ]
        security_logs = AuditLog.objects.filter(Q(entity_type__istartswith="accounts.") | Q(action__in=["login_failed","login_succeeded","logout","first_login_password_completed"])).select_related("actor")
        events = [{"id": str(event.pk), "time": event.created_at, "action": event.action, "actor": event.actor.get_username() if event.actor else "Unauthenticated / system"} for event in security_logs.order_by("-created_at")[:30]]
        response = Response({
            "as_of": now, "scope": "Installation-wide", "sessions": sum(row["count"] for row in distribution),
            "session_distribution": [{"label": row["user__account_type"], "count": row["count"]} for row in distribution],
            "session_records": session_records,
            "failed_logins": sum(row["count"] for row in trend), "failed_login_trend": trend,
            "suspicious_count": signals.count(), "suspicious": recent_signals,
            "restricted_count": restricted.count(), "restricted": accounts,
            "audit_count": security_logs.count(), "audit": events,
            "backup": {"status": "Unverified", "last_backup": None, "restore_test": None, "retention": None, "storage_health": None}
        })
        response["Cache-Control"] = "no-store"
        return response



class RevokeCredentialInput(serializers.Serializer):
    issued_at = serializers.DateTimeField()
    reason = serializers.CharField(min_length=10, max_length=300, trim_whitespace=True)


class SecurityCredentialRevokeView(APIView):
    """Terminate one observed API credential, without suspending an account."""
    permission_classes = [IsHotelSystemAdministrator]
    http_method_names = ["post", "options"]

    @transaction.atomic
    def post(self, request, user_id):
        payload = RevokeCredentialInput(data=request.data)
        payload.is_valid(raise_exception=True)
        target = get_user_model().objects.select_for_update().filter(pk=user_id).first()
        if target is None:
            return Response({"detail": "Account not found."}, status=404)
        if not can_revoke(request.user, target):
            return Response({"detail": "You cannot terminate your own credential or a protected administrator credential."}, status=403)
        # Compare the issuance timestamp so a stale dashboard cannot revoke a
        # new credential created by a subsequent login. Login takes the same user lock.
        token = Token.objects.filter(user=target, created=payload.validated_data["issued_at"]).first()
        if token is None:
            return Response({"detail": "This credential has changed or ended. Refresh the dashboard."}, status=409)
        token.delete()
        record_audit(actor=request.user, action="security_api_credential_revoked",
                     entity_type="accounts.User", entity_id=str(target.pk),
                     metadata={"reason": payload.validated_data["reason"],
                               "issued_at": payload.validated_data["issued_at"].isoformat()})
        response = Response({"revoked": True})
        response["Cache-Control"] = "no-store"
        return response
