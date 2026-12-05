from rest_framework.response import Response
from .financial_reports import FinancialBase, DateInput
from .hotel_profitability import profitability

class HotelProfitability(FinancialBase):
    def get(self,request):
        scope=self.scope(request)
        dates=DateInput(data=request.query_params)
        dates.is_valid(raise_exception=True)
        response=Response(profitability(**scope,**dates.validated_data))
        response["Cache-Control"]="no-store"
        return response
