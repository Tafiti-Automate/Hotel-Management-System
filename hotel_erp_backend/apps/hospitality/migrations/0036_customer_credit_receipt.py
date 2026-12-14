import uuid
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies=[('hospitality','0035_lost_property_disposal'),('finance','0017_operational_account_mapping')]
    operations=[migrations.CreateModel(
        name='CustomerCreditReceipt',
        fields=[
            ('id',models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ('branch',models.ForeignKey('departments.Branch',on_delete=models.PROTECT)),
            ('charge',models.ForeignKey('hospitality.POSAccountCharge',on_delete=models.PROTECT,related_name='credit_receipts')),
            ('journal',models.OneToOneField('finance.LedgerJournal',on_delete=models.PROTECT)),
            ('bank_account',models.ForeignKey('finance.LedgerAccount',on_delete=models.PROTECT,related_name='+')),
            ('receivable',models.ForeignKey('finance.LedgerAccount',on_delete=models.PROTECT,related_name='+')),
            ('reference',models.CharField(max_length=100)),
            ('amount',models.DecimalField(max_digits=15,decimal_places=2)),
            ('created_at',models.DateTimeField(auto_now_add=True)),
        ],
        options={'constraints':[
            models.UniqueConstraint(fields=['branch','reference'],name='customer_credit_receipt_ref_unique'),
            models.CheckConstraint(condition=models.Q(amount__gt=0),name='customer_credit_receipt_positive'),
        ]},
    )]
