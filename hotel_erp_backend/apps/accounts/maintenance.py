"""Scheduled payment observation. Never calls providers or mutates payment records."""
from django.db import transaction
from django.utils import timezone

from apps.accounts.incidents import scan_payment_exceptions, audit
from apps.accounts.models import SystemIncident, SystemJobRun


JOB = "payment_exception_scan"


def run_scan(actor):
    # One execution claim per five-minute UTC-aligned slot. A crashed invocation
    # remains visible as running/overdue; do not steal its slot or replay it.
    now = timezone.now()
    slot = now.replace(minute=(now.minute // 5) * 5, second=0, microsecond=0)
    run, created = SystemJobRun.objects.get_or_create(job=JOB, slot=slot, defaults={"actor": actor})
    if not created:
        return run, False
    try:
        with transaction.atomic():
            result = scan_payment_exceptions(actor)
            run.status, run.finished_at, run.result = "succeeded", timezone.now(), result
            run.save(update_fields=["status", "finished_at", "result"])
    except Exception:
        # Do not persist raw exceptions: they may include credentials or data.
        SystemJobRun.objects.filter(pk=run.pk).update(status="failed", finished_at=timezone.now(), error_code="scan_failed")
        try:
            with transaction.atomic():
                row, new = SystemIncident.objects.filter(status__in=("open","acknowledged")).get_or_create(
                    source_key="job_payment_scan_failed",
                    defaults={"title":"Scheduled payment scan failed", "category":"scheduled_job",
                              "severity":"high", "description":"Inspect scheduler and database logs. Payment status remains unverified.",
                              "created_by":actor})
                if new:
                    audit(row, actor, "detected")
        except Exception:
            # The scheduler exit status is the fallback if the DB is unavailable.
            pass
        raise
    return run, True
