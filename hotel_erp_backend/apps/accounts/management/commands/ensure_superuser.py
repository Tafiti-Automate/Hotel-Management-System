import os

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction


class Command(BaseCommand):
    help = "Bootstrap a missing superuser only. Never reset or promote existing accounts on deployment."

    @transaction.atomic
    def handle(self,*args,**options):
        username=os.environ.get("DJANGO_SUPERUSER_USERNAME","").strip()
        password=os.environ.get("DJANGO_SUPERUSER_PASSWORD","")
        if not username or not password:
            self.stdout.write("Superuser bootstrap not configured; skipped.")
            return
        User=get_user_model()
        existing=User.objects.select_for_update().filter(username=username).first()
        if existing:
            if not existing.is_superuser or not existing.is_staff:
                raise CommandError("Bootstrap username belongs to a non-superuser. Refusing automatic privilege escalation.")
            self.stdout.write("Existing superuser preserved; no credential or status changes.")
            return
        code=os.environ.get("DJANGO_SUPERUSER_EMPLOYEE_CODE",username).strip() or username
        email=os.environ.get("DJANGO_SUPERUSER_EMAIL","").strip()
        if User.objects.filter(employee_code=code).exists():
            raise CommandError("Bootstrap employee reference is already in use.")
        if email and User.objects.filter(email__iexact=email).exists():
            raise CommandError("Bootstrap recovery email is already in use.")
        candidate=User(username=username,employee_code=code,email=email,account_type=User.ACCOUNT_SYSTEM)
        if len(password)<12 or len(password)>256:
            raise CommandError("Bootstrap password must contain 12–256 characters.")
        try:validate_password(password,candidate)
        except ValidationError as error:raise CommandError("Bootstrap password did not pass validation.") from error
        candidate.is_staff=True;candidate.is_superuser=True;candidate.is_active=True
        candidate.set_password(password);candidate.save()
        self.stdout.write(self.style.SUCCESS("Created initial superuser."))
