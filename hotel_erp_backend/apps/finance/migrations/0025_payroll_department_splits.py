import uuid
from django.db import migrations, models
import django.db.models.deletion as deletion


class Migration(migrations.Migration):
    dependencies=[('finance','0024_department_source_mapping')]
    operations=[
        migrations.CreateModel(name='LedgerDepartmentSplit',fields=[
            ('id',models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ('line',models.ForeignKey(to='finance.ledgerline',on_delete=deletion.PROTECT,related_name='department_splits')),
            ('department',models.ForeignKey(to='finance.reportingdepartment',on_delete=deletion.PROTECT)),
            ('code_snapshot',models.CharField(max_length=30)),
            ('name_snapshot',models.CharField(max_length=100)),
            ('debit',models.DecimalField(max_digits=18,decimal_places=2,default=0)),
            ('credit',models.DecimalField(max_digits=18,decimal_places=2,default=0)),
            ('evidence',models.CharField(max_length=500)),
            ('created_at',models.DateTimeField(auto_now_add=True)),
        ],options={'constraints':[
            models.UniqueConstraint(fields=('line','department'),name='fin_department_split_unique'),
            models.CheckConstraint(condition=models.Q(debit__gt=0,credit=0)|models.Q(credit__gt=0,debit=0),name='fin_department_split_one_side'),
        ]}),
    ]
