"""Read-only, installation-wide reliability snapshot, not a historical monitor."""
from datetime import timedelta

from django.db import DatabaseError
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.views import IsHotelSystemAdministrator
from apps.hospitality.models import POSElectronicEvidence, POSProviderAttempt
from core.views import database_probe


class SystemHealthView(APIView):
    permission_classes = [IsHotelSystemAdministrator]
    http_method_names = ["get", "head", "options"]

    def get(self, request):
        now = timezone.now()
        db = database_probe()
        payments = None
        if db["status"] == "available":
            try:
                counts = POSProviderAttempt.objects.aggregate(
                    unknown=Count("pk", filter=Q(status="unknown")),
                    mismatch=Count("pk", filter=Q(status="mismatch")),
                    pending_over_15m=Count("pk", filter=Q(status="pending", created_at__lt=now-timedelta(minutes=15))),
                )
                counts["evidence_pending"] = POSElectronicEvidence.objects.filter(status="pending").count()
                payments = counts
            except DatabaseError:
                # Missing or unavailable data is not evidence of zero exceptions.
                pass
        response = Response({
            "as_of": now, "scope": "Installation-wide",
            "application": {"status": "responding"},
            "database": db, "payment_attention": payments,
            "external_monitoring": {"uptime": "Unverified", "api_history": "Unverified",
                "database_resources": "Unverified", "scheduled_jobs": "Unverified",
                "deployment": "Unverified", "backup_restore": "Unverified"},
        })
        response["Cache-Control"] = "no-store"
        return response
