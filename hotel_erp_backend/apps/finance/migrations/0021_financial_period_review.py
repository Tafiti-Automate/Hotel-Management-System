import uuid
from django.conf import settings
from django.db import migrations,models


class Migration(migrations.Migration):
    dependencies=[('finance','0020_payroll_accrual'),('materials_control','0011_alter_usagegroup_created_by'),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations=[migrations.CreateModel(name='FinancialPeriodReview',fields=[
        ('id',models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
        ('period',models.ForeignKey('materials_control.FiscalPeriod',on_delete=models.PROTECT,related_name='financial_reviews')),
        ('status',models.CharField(max_length=12,default='submitted',choices=[(s,s.title()) for s in ('submitted','approved','rejected')])),
        ('evidence',models.JSONField(default=dict)),('snapshot',models.JSONField(default=dict)),('digest',models.CharField(max_length=64)),
        ('prepared_by',models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')),
        ('prepared_at',models.DateTimeField(auto_now_add=True)),
        ('reviewed_by',models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+',null=True,blank=True)),
        ('reviewed_at',models.DateTimeField(null=True,blank=True)),('review_note',models.CharField(max_length=500,blank=True)),
    ],options={'constraints':[models.UniqueConstraint(fields=('period',),condition=models.Q(status__in=('submitted','approved')),name='fin_period_one_active_review')]})]
