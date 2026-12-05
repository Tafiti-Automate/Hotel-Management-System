import uuid
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion as deletion

class Migration(migrations.Migration):
    dependencies=[("finance","0012_account_reconciliation"),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations=[migrations.CreateModel(name="ProfitabilityBudget",fields=[
        ("id",models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
        ("month",models.DateField()),("amounts",models.JSONField()),("mapping_snapshot",models.JSONField()),
        ("evidence",models.CharField(max_length=500)),
        ("status",models.CharField(max_length=10,choices=[("pending","Pending"),("approved","Approved"),("rejected","Rejected")],default="pending")),
        ("created_at",models.DateTimeField(auto_now_add=True)),("reviewed_at",models.DateTimeField(null=True,blank=True)),
        ("review_note",models.CharField(max_length=500,blank=True)),
        ("branch",models.ForeignKey(to="departments.branch",on_delete=deletion.PROTECT)),
        ("prepared_by",models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT,related_name="+")),
        ("reviewed_by",models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT,related_name="+",null=True,blank=True)),
    ],options={"constraints":[
        models.CheckConstraint(condition=models.Q(month__day=1),name="profit_budget_month_start"),
        models.UniqueConstraint(fields=("branch","month"),condition=models.Q(status__in=("pending","approved")),name="profit_budget_one_active_month"),
    ]})]
