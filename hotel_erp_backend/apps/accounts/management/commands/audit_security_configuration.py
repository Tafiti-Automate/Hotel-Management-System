"""Read-only deployment security gate. Does not display secrets."""
import json
from django.conf import settings
from django.core.cache import cache
from django.core.management.base import BaseCommand,CommandError
from django.contrib.auth import get_user_model
from django.db.models import Q
from apps.accounts.login_protection import fernet
from apps.accounts.backup_evidence import backup_status

class Command(BaseCommand):
    help="Check production security settings and operational evidence without changing data."
    def add_arguments(self,p):
        p.add_argument("--strict",action="store_true")
    def handle(self,*args,**o):
        secret=str(settings.SECRET_KEY)
        key=str(getattr(settings,"AUDIT_LOG_HMAC_KEY",""))
        checks={
            "debug_disabled": not settings.DEBUG,
            "strong_secret": len(secret)>=50 and secret!="unsafe-development-secret-key" and len(set(secret))>=20,
            "dedicated_audit_key": len(key)>=32 and key!=secret,
            "secure_session_cookie": bool(settings.SESSION_COOKIE_SECURE),
            "secure_csrf_cookie": bool(settings.CSRF_COOKIE_SECURE),
            "https_redirect": bool(settings.SECURE_SSL_REDIRECT),
            "hsts_enabled": settings.SECURE_HSTS_SECONDS>=31536000,
            "host_allowlist": bool(settings.ALLOWED_HOSTS) and "*" not in settings.ALLOWED_HOSTS,
            "cors_restricted": not getattr(settings,"CORS_ALLOW_ALL_ORIGINS",False),
            "shared_redis_configured": cache.__class__.__module__.startswith("django.core.cache.backends.redis"),
            "backup_evidence_recent": backup_status()["status"]=="Evidence recorded",
        }
        try:
            fernet()
            checks["mfa_key_configured"]=True
        except (ValueError,UnicodeError):
            checks["mfa_key_configured"]=False
        admins=get_user_model().objects.filter(is_active=True).filter(Q(is_superuser=True)|Q(groups__name="System Administrator")).distinct()
        checks["privileged_mfa_enrollment"]=admins.exists() and not admins.filter(mfa_secret_encrypted="").exists()
        self.stdout.write(json.dumps(checks,sort_keys=True))
        if o["strict"] and not all(checks.values()):
            raise CommandError("Security release gate failed. Review false checks; no secrets printed.")
