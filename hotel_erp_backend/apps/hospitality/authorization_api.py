from rest_framework import serializers
from rest_framework.response import Response
from apps.finance.financial_reports import FinancialBase
from apps.hospitality.models import POSSettlementAuthorization
from apps.hospitality.settlement_authorizations import SPECIAL_METHODS, prepare_authorization, review_authorization, authorization_payload


class AuthorizationInput(serializers.Serializer):
    outlet=serializers.UUIDField()
    method=serializers.ChoiceField(choices=SPECIAL_METHODS)
    label=serializers.CharField(max_length=150)
    customer_id=serializers.UUIDField(required=False,allow_null=True,default=None)
    account_code=serializers.CharField(max_length=50)
    funding_journal_id=serializers.UUIDField(required=False,allow_null=True,default=None)
    limit=serializers.DecimalField(max_digits=15,decimal_places=2,min_value=0.01)
    starts_on=serializers.DateField()
    ends_on=serializers.DateField()
    evidence=serializers.CharField(min_length=12,max_length=500)


class SettlementAuthorizationRegister(FinancialBase):
    def get(self,request):
        scope=self.scope(request)
        rows=POSSettlementAuthorization.objects.filter(branch_id=scope["branch_id"]).select_related("outlet","account").order_by("-created_at")[:500]
        response=Response([authorization_payload(row) for row in rows])
        response["Cache-Control"]="no-store"
        return response

    def post(self,request):
        scope=self.scope(request)
        data=AuthorizationInput(data=request.data)
        data.is_valid(raise_exception=True)
        row=prepare_authorization(request.user,scope["branch_id"],**data.validated_data)
        return Response(authorization_payload(row),status=201)


class SettlementAuthorizationAction(FinancialBase):
    def post(self,request,row_id,action):
        scope=self.scope(request)
        row=review_authorization(request.user,scope["branch_id"],row_id,action)
        return Response(authorization_payload(row))
