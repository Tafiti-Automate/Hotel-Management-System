"""Run only from an authorized backend scheduler, not a public HTTP endpoint."""
import json
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.maintenance import run_scan


class Command(BaseCommand):
    help = "Run one scheduled payment exception scan and persist its execution evidence."

    def add_arguments(self, parser):
        parser.add_argument("--actor", required=True, help="Existing dedicated active System Administrator system-account username")

    def handle(self, *args, **options):
        if transaction.get_connection().in_atomic_block:
            raise CommandError("Scheduler requires autocommit for durable execution evidence.")
        user = get_user_model().objects.filter(username=options["actor"], is_active=True,
                   account_type="system", groups__name="System Administrator").first()
        if not user or user.is_superuser or user.must_change_password:
            raise CommandError("An approved active non-superuser system administrator account is required.")
        try:
            run, created = run_scan(user)
        except Exception:
            raise CommandError("Payment exception scan failed; inspect approved operational logs.") from None
        self.stdout.write(json.dumps({"job":run.job, "id":str(run.pk), "status":run.status, "new_run":created}))
        if run.status != "succeeded":
            raise CommandError("Current execution slot has not succeeded; do not automatically replay.")
