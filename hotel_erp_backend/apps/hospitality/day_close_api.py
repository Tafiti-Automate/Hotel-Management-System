from django.utils import timezone
from rest_framework.response import Response
from apps.finance.financial_reports import FinancialBase
from apps.inventory.models import StoreLocation
from apps.hospitality.day_close import report,close_day

class DayCloseRegister(FinancialBase):
    def get(self,request):
        scope=self.scope(request)
        rows=StoreLocation.objects.filter(branch_id=scope["branch_id"],is_active=True).order_by("name")
        response=Response([report(row,timezone.localdate()) for row in rows])
        response["Cache-Control"]="no-store"
        return response

class DayCloseAction(FinancialBase):
    def post(self,request,outlet_id):
        scope=self.scope(request)
        row,created=close_day(request.user,scope["branch_id"],outlet_id,request.data.get("fingerprint"),request.data.get("note"))
        return Response(row,status=201 if created else 200)
