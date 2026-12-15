import uuid
from django.conf import settings
from django.db import migrations,models
import django.db.models.deletion as deletion


class Migration(migrations.Migration):
    dependencies=[('finance','0022_event_advances')]
    operations=[
        migrations.CreateModel(name='ReportingDepartment',fields=[
            ('id',models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ('branch',models.ForeignKey(to='departments.branch',on_delete=deletion.PROTECT)),
            ('code',models.CharField(max_length=30)),
            ('name',models.CharField(max_length=100)),
            ('evidence',models.CharField(max_length=500)),
            ('created_by',models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT,related_name='+')),
            ('created_at',models.DateTimeField(auto_now_add=True)),
        ],options={'ordering':('code',),'constraints':[models.UniqueConstraint(fields=('branch','code'),name='fin_reporting_department_code')]}),
        migrations.CreateModel(name='LedgerDepartmentAttribution',fields=[
            ('id',models.BigAutoField(primary_key=True,serialize=False,auto_created=True,verbose_name='ID')),
            ('line',models.OneToOneField(to='finance.ledgerline',on_delete=deletion.PROTECT,related_name='department_attribution')),
            ('department',models.ForeignKey(to='finance.reportingdepartment',on_delete=deletion.PROTECT)),
            ('code_snapshot',models.CharField(max_length=30)),
            ('name_snapshot',models.CharField(max_length=100)),
            ('evidence',models.CharField(max_length=500)),
            ('reviewed_by',models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT,related_name='+')),
            ('reviewed_at',models.DateTimeField(auto_now_add=True)),
        ]),
    ]
