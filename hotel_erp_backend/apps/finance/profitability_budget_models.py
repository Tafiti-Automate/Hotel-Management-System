"""Approved planning snapshots, separate from procurement limits and the GL."""
import uuid
from django.conf import settings
from django.db import models

class ProfitabilityBudget(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    branch=models.ForeignKey("departments.Branch",on_delete=models.PROTECT)
    month=models.DateField()
    amounts=models.JSONField()
    mapping_snapshot=models.JSONField()
    evidence=models.CharField(max_length=500)
    status=models.CharField(max_length=10,choices=[("pending","Pending"),("approved","Approved"),("rejected","Rejected")],default="pending")
    prepared_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name="+")
    created_at=models.DateTimeField(auto_now_add=True)
    reviewed_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name="+",null=True,blank=True)
    reviewed_at=models.DateTimeField(null=True,blank=True)
    review_note=models.CharField(max_length=500,blank=True)

    class Meta:
        constraints=[
            models.CheckConstraint(condition=models.Q(month__day=1),name="profit_budget_month_start"),
            models.UniqueConstraint(fields=("branch","month"),condition=models.Q(status__in=("pending","approved")),name="profit_budget_one_active_month"),
        ]
