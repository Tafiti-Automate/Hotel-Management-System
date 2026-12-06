"""Provider-neutral backup evidence. Reports are attestations, not restore operations."""
from datetime import timedelta
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from apps.audit_logs.models import AuditLog

def backup_status(now=None):
    now=now or timezone.now()
    empty={"status":"Unverified","last_backup":None,"restore_test":None,"retention":None,"storage_health":None}
    report=AuditLog.objects.filter(action="security_backup_evidence",entity_type="infrastructure.backup").order_by("-created_at").first()
    if report is None:
        return empty
    data=report.metadata
    try:
        if report.calculate_hash()!=report.entry_hash:
            return empty
        backup=parse_datetime(data["backup_at"])
        restore=parse_datetime(data["restore_at"])
        if not backup or not restore or timezone.is_naive(backup) or timezone.is_naive(restore) or backup>now or restore>now:
            return empty
        success=data["backup_result"]=="passed" and data["restore_result"]=="passed"
        recent=now-backup<=timedelta(hours=26) and now-restore<=timedelta(days=30)
        return {"status":"Evidence recorded" if success and recent else "Needs review",
                "last_backup":backup.isoformat()+" · "+data["backup_result"],
                "restore_test":restore.isoformat()+" · "+data["restore_result"],
                "retention":str(data["retention_days"])+" days (reported)",
                "storage_health":None}
    except (KeyError,ValueError,TypeError):
        return empty
