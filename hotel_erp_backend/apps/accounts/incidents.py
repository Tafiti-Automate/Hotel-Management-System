"""Admin-only incident register. Scan records observations, never changes payments."""
from datetime import timedelta

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import SystemIncident, SystemJobRun
from apps.accounts.views import IsHotelSystemAdministrator
from apps.audit_logs.services import record_audit
from apps.hospitality.models import POSProviderAttempt


class IncidentInput(serializers.Serializer):
    id = serializers.UUIDField()
    title = serializers.CharField(max_length=120, min_length=4)
    category = serializers.ChoiceField(choices=SystemIncident._meta.get_field("category").choices)
    severity = serializers.ChoiceField(choices=SystemIncident._meta.get_field("severity").choices)
    description = serializers.CharField(min_length=12, max_length=500)


class TransitionInput(serializers.Serializer):
    action = serializers.ChoiceField(choices=("acknowledge", "resolve"))
    note = serializers.CharField(min_length=12, max_length=500)


def payload(row):
    return {
        "id": str(row.pk), "title": row.title, "category": row.category,
        "severity": row.severity, "status": row.status, "source": row.source_key or "manual",
        "description": row.description, "created_at": row.created_at,
        "created_by": row.created_by.get_username(),
        "acknowledged_at": row.acknowledged_at,
        "acknowledged_by": row.acknowledged_by.get_username() if row.acknowledged_by else None,
        "acknowledgement_note": row.acknowledgement_note,
        "resolved_at": row.resolved_at,
        "resolved_by": row.resolved_by.get_username() if row.resolved_by else None,
        "resolution_note": row.resolution_note,
    }


def audit(row, actor, action):
    record_audit(action="incident_"+action, entity_type="accounts.SystemIncident",
                 entity_id=str(row.pk), actor=actor,
                 metadata={"category": row.category, "severity": row.severity, "status": row.status, "source": row.source_key or "manual"})


class IncidentBase(APIView):
    permission_classes = [IsHotelSystemAdministrator]

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "no-store"
        return response


class IncidentRegister(IncidentBase):
    def get(self, request):
        qs = SystemIncident.objects.all()
        counts = qs.aggregate(open=Count("pk", filter=Q(status="open")),
                              acknowledged=Count("pk", filter=Q(status="acknowledged")),
                              resolved=Count("pk", filter=Q(status="resolved")),
                              critical_active=Count("pk", filter=Q(severity="critical", status__in=("open","acknowledged"))))
        status = request.query_params.get("status", "active")
        if status == "active":
            qs = qs.filter(status__in=("open", "acknowledged"))
        elif status == "resolved":
            qs = qs.filter(status="resolved")
        else:
            raise ValidationError("Choose active or resolved incidents.")
        runs = list(SystemJobRun.objects.filter(job="payment_exception_scan")[:20])
        now = timezone.now()
        latest = runs[0] if runs else None
        last_success = SystemJobRun.objects.filter(job="payment_exception_scan", status="succeeded").first()
        state = "Unverified"
        if latest:
            if latest.status == "running":
                state = "Overdue" if latest.started_at < now-timedelta(minutes=10) else "Running"
            elif latest.status == "failed":
                state = "Failed"
            elif not last_success or last_success.finished_at < now-timedelta(minutes=15):
                state = "Overdue"
            else:
                state = "Recently succeeded"
        history = {"status": state, "last_success": last_success.finished_at if last_success else None,
                   "expected_interval_minutes": 5, "runs": [
                       {"id": str(run.pk), "status": run.status, "slot": run.slot, "started_at": run.started_at,
                        "finished_at": run.finished_at, "result": run.result, "error_code": run.error_code}
                       for run in runs]}
        return Response({"counts": counts, "total": qs.count(), "limit": 100, "maintenance": history,
                         "results": [payload(row) for row in qs.select_related("created_by","acknowledged_by","resolved_by")[:100]]})

    @transaction.atomic
    def post(self, request):
        s = IncidentInput(data=request.data)
        s.is_valid(raise_exception=True)
        fields = dict(s.validated_data)
        key = fields.pop("id")
        row, created = SystemIncident.objects.get_or_create(pk=key, defaults={**fields, "created_by": request.user})
        if not created:
            if row.created_by_id != request.user.pk or row.source_key or any(getattr(row, k) != v for k,v in fields.items()):
                raise ValidationError("Incident reference already used for a different report.")
        else:
            audit(row, request.user, "created")
        return Response(payload(row), status=201 if created else 200)


class IncidentTransition(IncidentBase):
    @transaction.atomic
    def post(self, request, incident_id):
        s = TransitionInput(data=request.data)
        s.is_valid(raise_exception=True)
        action, note = s.validated_data["action"], s.validated_data["note"]
        row = SystemIncident.objects.select_for_update().filter(pk=incident_id).first()
        if not row:
            raise NotFound("Incident not found.")
        if action == "acknowledge":
            if row.status == "acknowledged" and row.acknowledged_by_id == request.user.pk and row.acknowledgement_note == note:
                return Response(payload(row))
            if row.status != "open":
                raise ValidationError("Only open incidents may be acknowledged.")
            row.status, row.acknowledged_by, row.acknowledged_at, row.acknowledgement_note = "acknowledged", request.user, timezone.now(), note
            row.save(update_fields=["status","acknowledged_by","acknowledged_at","acknowledgement_note"])
        else:
            if row.status == "resolved" and row.resolved_by_id == request.user.pk and row.resolution_note == note:
                return Response(payload(row))
            if row.status != "acknowledged":
                raise ValidationError("Acknowledge the incident before resolving it.")
            row.status, row.resolved_by, row.resolved_at, row.resolution_note = "resolved", request.user, timezone.now(), note
            row.save(update_fields=["status","resolved_by","resolved_at","resolution_note"])
        audit(row, request.user, action)
        return Response(payload(row))


@transaction.atomic
def scan_payment_exceptions(actor):
    counts = POSProviderAttempt.objects.aggregate(
        unknown=Count("pk", filter=Q(status="unknown")),
        mismatch=Count("pk", filter=Q(status="mismatch")),
        overdue=Count("pk", filter=Q(status="pending", created_at__lt=timezone.now()-timedelta(minutes=15))),
    )
    created_count = 0
    for signal, title, severity in (
        ("unknown", "Uncertain electronic collections", "high"),
        ("mismatch", "Electronic payment verification mismatches", "high"),
        ("overdue", "Electronic payments pending over 15 minutes", "medium"),
    ):
        if not counts[signal]:
            continue
        row, created = SystemIncident.objects.filter(status__in=("open","acknowledged")).get_or_create(
            source_key="payment_"+signal,
            defaults={"title": title, "severity": severity, "category": "payment",
                      "description": "Observed payment exception signal. Review Finance evidence and authenticated provider status. Do not resend collections.",
                      "created_by": actor},
        )
        if created:
            audit(row, request.user, "detected")
            created_count += 1
    return {"created": created_count, "observed": counts}


class IncidentScan(IncidentBase):
    def post(self, request):
        return Response(scan_payment_exceptions(request.user))
