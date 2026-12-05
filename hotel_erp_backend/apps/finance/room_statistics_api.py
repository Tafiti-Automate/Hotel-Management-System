from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from .financial_reports import FinancialBase,DateInput
from .room_statistics_models import RoomStatistics
from .room_statistics import submit,review,payload

class RoomStatisticsInput(serializers.Serializer):
    business_date=serializers.DateField()
    available=serializers.IntegerField(min_value=0,max_value=100000)
    occupied=serializers.IntegerField(min_value=0,max_value=100000)
    paid=serializers.IntegerField(min_value=0,max_value=100000)
    room_revenue=serializers.DecimalField(max_digits=18,decimal_places=2,min_value=0)
    exchange_rate=serializers.DecimalField(max_digits=15,decimal_places=6)
    evidence=serializers.CharField(max_length=500)

class RoomStatisticsRegister(FinancialBase):
    def get(self,request):
        scope=self.scope(request)
        dates=DateInput(data=request.query_params);dates.is_valid(raise_exception=True)
        start,end=dates.validated_data["start"],dates.validated_data["end"]
        if not 0<=(end-start).days<=366:
            raise ValidationError("Select at most 367 dates.")
        rows=RoomStatistics.objects.filter(branch_id=scope["branch_id"],business_date__range=(start,end)).select_related("prepared_by","reviewed_by").order_by("-business_date","-created_at")[:1000]
        response=Response({"room_statistics":[payload(row) for row in rows]});response["Cache-Control"]="no-store";return response
    def post(self,request):
        data=RoomStatisticsInput(data=request.data);data.is_valid(raise_exception=True)
        row,created=submit(**self.scope(request),**data.validated_data)
        return Response(payload(row),status=201 if created else 200)

class RoomStatisticsReview(FinancialBase):
    def post(self,request,row_id):
        row=review(**self.scope(request),row_id=row_id,decision=request.data.get("decision"),note=request.data.get("note"))
        return Response(payload(row))
