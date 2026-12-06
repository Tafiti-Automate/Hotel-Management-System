"""Record evidence supplied by a trusted backup/restore job; never claim to run a backup."""
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from apps.audit_logs.services import record_audit

class Command(BaseCommand):
    help="Record actual backup and restore-test outcomes from an authorized external job."
    def add_arguments(self,p):
        p.add_argument("--backup-at",required=True)
        p.add_argument("--restore-at",required=True)
        p.add_argument("--backup-result",choices=["passed","failed"],required=True)
        p.add_argument("--restore-result",choices=["passed","failed"],required=True)
        p.add_argument("--retention-days",type=int,required=True)
        p.add_argument("--reference",required=True,help="Non-secret external job/reference identifier")
    def handle(self,*args,**o):
        try:
            dates=[parse_datetime(o[x]) for x in ("backup_at","restore_at")]
        except ValueError:
            raise CommandError("Provide ISO timestamps with timezone.")
        if any(not d or timezone.is_naive(d) or d>timezone.now() for d in dates):
            raise CommandError("Provide past ISO timestamps with timezone.")
        if not 1<=o["retention_days"]<=3650 or not 1<=len(o["reference"].strip())<=120:
            raise CommandError("Invalid retention or evidence reference.")
        record_audit(action="security_backup_evidence",entity_type="infrastructure.backup",metadata={
            "backup_at":dates[0].isoformat(),"restore_at":dates[1].isoformat(),
            "backup_result":o["backup_result"],"restore_result":o["restore_result"],
            "retention_days":o["retention_days"],"reference":o["reference"].strip()})
        self.stdout.write("Evidence recorded. This command did not perform or independently verify a backup or restore.")
