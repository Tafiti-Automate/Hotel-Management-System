"""Optional read-only tenant-local overnight preview; safe for cron/scheduled jobs."""
import json
from uuid import UUID

from django.core.management.base import BaseCommand, CommandError
from rest_framework.exceptions import APIException
from apps.front_office_day_close.services import preview


class Command(BaseCommand):
    help = "Summarize next hospitality cutoff. Read-only: no journals, payment or closure."

    def add_arguments(self, parser):
        parser.add_argument("--branch", required=True, type=UUID,
                            help="Explicit active hospitality branch UUID in this tenant database.")

    def handle(self, *args, **options):
        try:
            result = preview(options["branch"])
        except APIException as exc:
            raise CommandError(str(exc.detail)) from exc
        charges = result["nightly_charges"]
        # No guest data, references, account codes, or audit documents in logs.
        data = {
            "business_date": result["business_date"], "calendar_date": result["calendar_date"],
            "last_closed_date": result["last_closed_date"], "status": result["status"],
            "eligible_count": charges["eligible_count"], "draft_count": charges["draft_count"],
            "approved_count": charges["approved_count"], "posted_count": charges["posted_count"],
            "blocked_count": charges["blocked_count"], "preparation_blocker_count": len(charges["blockers"]),
            "audit_blocker_count": len(result["readiness"]["blockers"]),
            "can_prepare": result["can_prepare"], "can_submit_audit": result["readiness"]["can_submit"],
            "read_only": True,
        }
        self.stdout.write(json.dumps(data, sort_keys=True))
