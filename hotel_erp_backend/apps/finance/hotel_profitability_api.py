from rest_framework.response import Response
from .financial_reports import FinancialBase, DateInput
from .hotel_profitability import profitability
from django.http import FileResponse
from apps.departments.models import Branch
from .profitability_export import workbook_bytes

class HotelProfitability(FinancialBase):
    def get(self,request):
        scope=self.scope(request)
        dates=DateInput(data=request.query_params)
        dates.is_valid(raise_exception=True)
        response=Response(profitability(**scope,**dates.validated_data))
        response["Cache-Control"]="no-store"
        return response


class HotelProfitabilityExport(FinancialBase):
    def get(self,request):
        scope=self.scope(request)
        dates=DateInput(data=request.query_params);dates.is_valid(raise_exception=True)
        period=dates.validated_data
        report=profitability(**scope,**period)
        property_name=Branch.objects.get(pk=scope['branch_id']).name
        output=workbook_bytes(report,property_name,period['start'],period['end'])
        response=FileResponse(output,as_attachment=True,filename=f"hotel-profitability-{period['end'].isoformat()}.xlsx",content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        response['Cache-Control']='no-store'
        return response


from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from .profitability_budget_models import ProfitabilityBudget
from .profitability_budgets import template,submit_budget,review_budget,budget_payload

class BudgetInput(serializers.Serializer):
    month=serializers.DateField()
    amounts=serializers.DictField()
    evidence=serializers.CharField(max_length=500)

class HotelBudgets(FinancialBase):
    def get(self,request):
        scope=self.scope(request)
        month=serializers.DateField().run_validation(request.query_params.get("month",timezone.localdate().replace(day=1).isoformat()))
        if month.day!=1:
            raise ValidationError("Choose the first day of the month.")
        rows=ProfitabilityBudget.objects.filter(branch_id=scope["branch_id"],month=month).select_related("prepared_by","reviewed_by").order_by("-created_at")
        notes=[]
        try:
            _,accounts=template(scope["branch_id"])
        except ValidationError as exc:
            accounts=[];notes.append({"label":str(exc.detail)})
        response=Response({"hotel_budgets":[budget_payload(row) for row in rows],"budget_accounts":accounts,"notices":notes})
        response["Cache-Control"]="no-store"
        return response

    def post(self,request):
        scope=self.scope(request)
        data=BudgetInput(data=request.data);data.is_valid(raise_exception=True)
        row,created=submit_budget(**scope,**data.validated_data)
        return Response(budget_payload(row),status=201 if created else 200)

class HotelBudgetReview(FinancialBase):
    def post(self,request,budget_id):
        row=review_budget(**self.scope(request),budget_id=budget_id,decision=request.data.get("decision"),note=request.data.get("note"))
        return Response(budget_payload(row))
