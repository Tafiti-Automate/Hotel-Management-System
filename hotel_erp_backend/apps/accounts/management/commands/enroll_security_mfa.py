"""Privileged, interactive enrollment; never print secrets into CI logs."""
import getpass
import sys
import pyotp
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from apps.accounts.login_protection import fernet, clear_failures
from apps.accounts.lifecycle import revoke_access

class Command(BaseCommand):
    help="Enroll or rotate an administrator's TOTP in a private interactive terminal."

    def add_arguments(self, parser):
        parser.add_argument("username")

    @transaction.atomic
    def handle(self,*args,**options):
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            raise CommandError("Enrollment requires a private interactive terminal.")
        user=get_user_model().objects.select_for_update().filter(username=options["username"],is_active=True).first()
        if not user or user.must_change_password or not user.has_usable_password() or not (user.is_superuser or user.groups.filter(name="System Administrator").exists()):
            raise CommandError("Choose an active administrator with a permanent password.")
        try:
            cipher=fernet()
        except ValueError:
            raise CommandError("Configure a valid MFA_ENCRYPTION_KEY first.")
        secret=pyotp.random_base32()
        self.stdout.write("In your authenticator, add a time-based account named Tafiti Hotel. Enter this private setup key:")
        self.stdout.write(secret)
        code=getpass.getpass("Authenticator code: ").strip()
        totp=pyotp.TOTP(secret)
        now=int(timezone.now().timestamp())//30
        if not totp.verify(code,valid_window=0):
            raise CommandError("Enrollment cancelled: code invalid.")
        user.mfa_secret_encrypted=cipher.encrypt(secret.encode("ascii")).decode("ascii")
        user.mfa_last_step=now
        user.save(update_fields=["mfa_secret_encrypted","mfa_last_step"])
        clear_failures(user)
        revoke_access(user,None,"security_mfa_enrolled")
        self.stdout.write(self.style.SUCCESS("MFA enrolled. Sign in through Hotel ERP with a new code. Django password-only admin access is disabled for this account."))
