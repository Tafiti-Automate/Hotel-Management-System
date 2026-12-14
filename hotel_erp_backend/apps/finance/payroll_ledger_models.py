import uuid
from django.db import models


class PayrollAccrual(models.Model):
    """One immutable source link from finalized HR payroll to an independently posted GL journal."""
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    period=models.OneToOneField('employees.PayrollPeriod',on_delete=models.PROTECT,related_name='gl_accrual')
    journal=models.OneToOneField('finance.LedgerJournal',on_delete=models.PROTECT)
    mapping=models.JSONField(default=dict)
    source_digest=models.CharField(max_length=64)
    totals=models.JSONField(default=dict)
    evidence=models.CharField(max_length=500)
    created_at=models.DateTimeField(auto_now_add=True)
