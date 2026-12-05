"""Property-scoped full cash refund register and independent approval."""
from rest_framework.response import Response
from apps.finance.financial_reports import FinancialBase
from apps.hospitality.models import POSCashReversal
from apps.hospitality.cash_reversal import payload, decide_reversal

class CashReversalRegister(FinancialBase):
    def get(self,request):
        scope=self.scope(request)
        rows=POSCashReversal.objects.filter(receipt__pos_check__branch_id=scope["branch_id"]).select_related("receipt__pos_check__outlet","journal").order_by("-requested_at")[:500]
        response=Response([payload(row) for row in rows])
        response["Cache-Control"]="no-store"
        return response

class CashReversalDecision(FinancialBase):
    def post(self,request,row_id):
        scope=self.scope(request)
        row=decide_reversal(request.user,scope["branch_id"],row_id,request.data.get("decision"),request.data.get("note"))
        return Response(payload(row))
