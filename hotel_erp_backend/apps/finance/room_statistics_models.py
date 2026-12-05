"""Independently reviewed daily room-night evidence, not reservation estimates."""
import uuid
from django.conf import settings
from django.db import models

class RoomStatistics(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    branch=models.ForeignKey("departments.Branch",on_delete=models.PROTECT)
    business_date=models.DateField()
    available=models.PositiveIntegerField()
    occupied=models.PositiveIntegerField()
    paid=models.PositiveIntegerField()
    room_revenue=models.DecimalField(max_digits=18,decimal_places=2)
    exchange_rate=models.DecimalField(max_digits=15,decimal_places=6)
    evidence=models.CharField(max_length=500)
    status=models.CharField(max_length=10,choices=[("pending","Pending"),("approved","Approved"),("rejected","Rejected")],default="pending")
    prepared_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name="+")
    created_at=models.DateTimeField(auto_now_add=True)
    reviewed_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name="+",null=True,blank=True)
    reviewed_at=models.DateTimeField(null=True,blank=True)
    review_note=models.CharField(max_length=500,blank=True)

    class Meta:
        constraints=[
            models.UniqueConstraint(fields=("branch","business_date"),condition=models.Q(status__in=("pending","approved")),name="room_stats_one_active_day"),
            models.CheckConstraint(condition=models.Q(occupied__lte=models.F("available"),paid__lte=models.F("occupied"),room_revenue__gte=0,exchange_rate__gt=0),name="room_stats_valid_counts"),
        ]
