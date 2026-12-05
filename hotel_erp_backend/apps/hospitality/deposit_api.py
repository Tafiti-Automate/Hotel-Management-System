from rest_framework.response import Response
from rest_framework.exceptions import NotFound
from apps.finance.financial_reports import FinancialBase
from apps.hospitality.models import ReservationDeposit
from apps.hospitality.deposits import deposit_payload,allocation_options,allocate,allocation_payload

class DepositRegister(FinancialBase):
    def get(self,request):
        scope=self.scope(request)
        rows=ReservationDeposit.objects.filter(session__branch_id=scope["branch_id"]).select_related("reservation","pos_reservation","journal").order_by("-created_at")[:500]
        response=Response([deposit_payload(row) for row in rows])
        response["Cache-Control"]="no-store"
        return response

class DepositOptions(FinancialBase):
    def get(self,request,row_id):
        scope=self.scope(request)
        row=ReservationDeposit.objects.filter(pk=row_id,session__branch_id=scope["branch_id"]).first()
        if not row:
            raise NotFound("Deposit not found.")
        return Response(allocation_options(row))

class DepositAllocation(FinancialBase):
    def post(self,request,row_id):
        scope=self.scope(request)
        row,created=allocate(request.user,scope["branch_id"],row_id,charge_id=request.data.get("charge"),
            request_id=request.data.get("request_id"),amount=request.data.get("amount"),note=request.data.get("note"))
        return Response(allocation_payload(row),status=201 if created else 200)
