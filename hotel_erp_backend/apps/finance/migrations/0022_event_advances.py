import uuid
from django.db import migrations,models


class Migration(migrations.Migration):
    dependencies=[('finance','0021_financial_period_review'),('hospitality','0036_customer_credit_receipt')]
    operations=[
        migrations.CreateModel(name='EventAdvance',fields=[
            ('id',models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ('booking',models.ForeignKey('hospitality.FacilityBooking',on_delete=models.PROTECT,related_name='financial_advances')),
            ('journal',models.OneToOneField('finance.LedgerJournal',on_delete=models.PROTECT)),
            ('bank_account',models.ForeignKey('finance.LedgerAccount',on_delete=models.PROTECT,related_name='+')),
            ('liability',models.ForeignKey('finance.LedgerAccount',on_delete=models.PROTECT,related_name='+')),
            ('reference',models.CharField(max_length=100)),('amount',models.DecimalField(max_digits=15,decimal_places=2)),
            ('created_at',models.DateTimeField(auto_now_add=True)),
        ],options={'constraints':[
            models.UniqueConstraint(fields=('booking','reference'),name='fin_event_advance_reference'),
            models.CheckConstraint(condition=models.Q(amount__gt=0),name='fin_event_advance_positive'),
        ]}),
        migrations.CreateModel(name='EventAdvanceAllocation',fields=[
            ('id',models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ('advance',models.ForeignKey('finance.EventAdvance',on_delete=models.PROTECT,related_name='applications')),
            ('charge',models.ForeignKey('hospitality.POSAccountCharge',on_delete=models.PROTECT,related_name='event_advance_allocations')),
            ('journal',models.OneToOneField('finance.LedgerJournal',on_delete=models.PROTECT)),
            ('receivable',models.ForeignKey('finance.LedgerAccount',on_delete=models.PROTECT)),
            ('amount',models.DecimalField(max_digits=15,decimal_places=2)),('created_at',models.DateTimeField(auto_now_add=True)),
        ],options={'constraints':[models.CheckConstraint(condition=models.Q(amount__gt=0),name='fin_event_application_positive')]}),
    ]
