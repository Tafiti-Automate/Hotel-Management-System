import uuid
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion as deletion


class Migration(migrations.Migration):
    dependencies=[('finance','0025_payroll_department_splits')]
    operations=[
        migrations.CreateModel(name='SharedCostAllocation',fields=[
            ('id',models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ('line',models.ForeignKey(to='finance.ledgerline',on_delete=deletion.PROTECT,related_name='shared_cost_proposals')),
            ('basis',models.CharField(max_length=16,choices=[('percentage','Percentage'),('consumption','Actual consumption')])),
            ('unit',models.CharField(max_length=40,blank=True)),
            ('shares',models.JSONField(default=list)),
            ('evidence',models.CharField(max_length=500)),
            ('status',models.CharField(max_length=12,default='draft',choices=[(s,s.title()) for s in ('draft','approved','rejected')])),
            ('prepared_by',models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT,related_name='+')),
            ('reviewed_by',models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT,related_name='+',null=True,blank=True)),
            ('review_note',models.CharField(max_length=500,blank=True)),
            ('reviewed_at',models.DateTimeField(null=True,blank=True)),
            ('created_at',models.DateTimeField(auto_now_add=True)),
        ],options={'constraints':[models.UniqueConstraint(fields=('line',),condition=models.Q(status__in=('draft','approved')),name='fin_shared_cost_active')]}),
    ]
