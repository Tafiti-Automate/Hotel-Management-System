"""Property-scoped independent electronic evidence review."""
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from apps.finance.financial_reports import FinancialBase, DateInput
from apps.hospitality.models import POSElectronicEvidence
from apps.hospitality.electronic_evidence import evidence_payload, review_evidence


class ElectronicEvidenceRegister(FinancialBase):
    def get(self, request):
        scope = self.scope(request)
        dates = DateInput(data=request.query_params)
        dates.is_valid(raise_exception=True)
        start, end = dates.validated_data["start"], dates.validated_data["end"]
        if start > end or (end-start).days > 366:
            raise ValidationError("Choose a valid period of at most 367 days.")
        rows = POSElectronicEvidence.objects.filter(pos_check__branch_id=scope["branch_id"],
            business_date__range=(start, end)).select_related("pos_check__outlet").order_by("-created_at")
        if rows.count() > 500:
            raise ValidationError("Narrow the date range to at most 500 records.")
        response = Response([evidence_payload(row) for row in rows])
        response["Cache-Control"] = "no-store"
        return response


class ElectronicEvidenceReview(FinancialBase):
    def post(self, request, evidence_id):
        scope = self.scope(request)
        row = review_evidence(request.user, scope["branch_id"], evidence_id,
            decision=request.data.get("decision"), note=request.data.get("note"))
        response = Response(evidence_payload(row))
        response["Cache-Control"] = "no-store"
        return response


class ProviderEvidenceRefresh(FinancialBase):
    def post(self,request,evidence_id):
        from .provider_payments import refresh
        from .models import POSProviderAttempt
        from rest_framework.exceptions import NotFound
        branch=self.scope(request)['branch_id']
        a=POSProviderAttempt.objects.filter(evidence_id=evidence_id,evidence__pos_check__branch_id=branch).select_related('evidence__pos_check').first()
        if not a:raise NotFound('Provider evidence not found.')
        a=refresh(request.user,a.evidence.pos_check,a.pk,finance=True)
        return Response(evidence_payload(a.evidence),headers={'Cache-Control':'no-store'})
