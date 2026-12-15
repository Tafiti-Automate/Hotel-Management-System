import uuid
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion as deletion


class Migration(migrations.Migration):
    dependencies=[('finance','0023_department_reporting')]
    operations=[
        migrations.CreateModel(name='DepartmentSourceMapping',fields=[
            ('id',models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ('branch',models.ForeignKey(to='departments.branch',on_delete=deletion.PROTECT)),
            ('scope_key',models.CharField(max_length=48)),
            ('department',models.ForeignKey(to='finance.reportingdepartment',on_delete=deletion.PROTECT)),
            ('effective_date',models.DateField()),
            ('evidence',models.CharField(max_length=500)),
            ('status',models.CharField(max_length=12,default='draft',choices=[(s,s.title()) for s in ('draft','approved','rejected')])),
            ('prepared_by',models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT,related_name='+')),
            ('reviewed_by',models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT,related_name='+',null=True,blank=True)),
            ('review_note',models.CharField(max_length=500,blank=True)),
            ('reviewed_at',models.DateTimeField(null=True,blank=True)),
            ('created_at',models.DateTimeField(auto_now_add=True)),
        ],options={'constraints':[models.UniqueConstraint(fields=('branch','scope_key'),condition=models.Q(status__in=('draft','approved')),name='fin_department_active_source')]}),
    ]
