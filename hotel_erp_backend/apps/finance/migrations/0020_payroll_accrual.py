import uuid
from django.db import migrations,models


class Migration(migrations.Migration):
    dependencies=[('finance','0019_asset_disposal'),('employees','0013_employee_registration_receipt')]
    operations=[migrations.CreateModel(name='PayrollAccrual',fields=[
        ('id',models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
        ('period',models.OneToOneField('employees.PayrollPeriod',on_delete=models.PROTECT,related_name='gl_accrual')),
        ('journal',models.OneToOneField('finance.LedgerJournal',on_delete=models.PROTECT)),
        ('mapping',models.JSONField(default=dict)),('source_digest',models.CharField(max_length=64)),
        ('totals',models.JSONField(default=dict)),('evidence',models.CharField(max_length=500)),
        ('created_at',models.DateTimeField(auto_now_add=True)),
    ])]
