from rest_framework.response import Response
from apps.finance.financial_reports import FinancialBase
from .models import POSItemReturn
from .item_returns import payload,decide
class ItemReturnRegister(FinancialBase):
    def get(self,request):
        branch=self.scope(request)['branch_id']
        rows=POSItemReturn.objects.filter(snapshot__receipt__pos_check__branch_id=branch).select_related('snapshot__receipt__pos_check__outlet','journal').order_by('-requested_at')[:500]
        response=Response([payload(r) for r in rows]);response['Cache-Control']='no-store';return response
class ItemReturnDecision(FinancialBase):
    def post(self,request,row_id):
        return Response(payload(decide(request.user,self.scope(request)['branch_id'],row_id,request.data.get('decision'),request.data.get('note'))))
