import uuid
from django.db import models


class EventAdvance(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    booking=models.ForeignKey('hospitality.FacilityBooking',on_delete=models.PROTECT,related_name='financial_advances')
    journal=models.OneToOneField('finance.LedgerJournal',on_delete=models.PROTECT)
    bank_account=models.ForeignKey('finance.LedgerAccount',on_delete=models.PROTECT,related_name='+')
    liability=models.ForeignKey('finance.LedgerAccount',on_delete=models.PROTECT,related_name='+')
    reference=models.CharField(max_length=100)
    amount=models.DecimalField(max_digits=15,decimal_places=2)
    created_at=models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[
            models.UniqueConstraint(fields=('booking','reference'),name='fin_event_advance_reference'),
            models.CheckConstraint(condition=models.Q(amount__gt=0),name='fin_event_advance_positive'),
        ]


class EventAdvanceAllocation(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    advance=models.ForeignKey(EventAdvance,on_delete=models.PROTECT,related_name='applications')
    charge=models.ForeignKey('hospitality.POSAccountCharge',on_delete=models.PROTECT,related_name='event_advance_allocations')
    journal=models.OneToOneField('finance.LedgerJournal',on_delete=models.PROTECT)
    receivable=models.ForeignKey('finance.LedgerAccount',on_delete=models.PROTECT)
    amount=models.DecimalField(max_digits=15,decimal_places=2)
    created_at=models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(amount__gt=0),name='fin_event_application_positive')]
