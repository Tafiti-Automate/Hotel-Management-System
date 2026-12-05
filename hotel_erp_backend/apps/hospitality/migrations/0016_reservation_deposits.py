import uuid
from django.db import migrations, models
import django.db.models.deletion as deletion

class Migration(migrations.Migration):
    dependencies=[("hospitality","0015_pos_cash_reversal")]
    operations=[
        migrations.CreateModel(name="ReservationDeposit",fields=[
            ("id",models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ("request_id",models.UUIDField(unique=True)),("reference",models.CharField(max_length=50,unique=True)),
            ("amount",models.DecimalField(max_digits=15,decimal_places=2)),("note",models.CharField(max_length=250)),
            ("business_date",models.DateField()),("created_at",models.DateTimeField(auto_now_add=True)),
            ("session",models.ForeignKey(to="hospitality.cashiersession",on_delete=deletion.PROTECT,related_name="reservation_deposits")),
            ("pos_reservation",models.ForeignKey(to="hospitality.posreservation",on_delete=deletion.PROTECT,null=True,blank=True,related_name="cash_deposits")),
            ("reservation",models.ForeignKey(to="hospitality.reservation",on_delete=deletion.PROTECT,null=True,blank=True,related_name="cash_deposits")),
            ("journal",models.OneToOneField(to="finance.ledgerjournal",on_delete=deletion.PROTECT)),
            ("cashflow",models.OneToOneField(to="finance.cashflow",on_delete=deletion.PROTECT)),
            ("liability_account",models.ForeignKey(to="finance.ledgeraccount",on_delete=deletion.PROTECT)),
        ],options={"constraints":[
            models.CheckConstraint(condition=models.Q(amount__gt=0),name="reservation_deposit_positive"),
            models.CheckConstraint(condition=models.Q(reservation__isnull=False,pos_reservation__isnull=True)|models.Q(reservation__isnull=True,pos_reservation__isnull=False),name="reservation_deposit_one_booking"),
        ]}),
        migrations.CreateModel(name="ReservationDepositAllocation",fields=[
            ("id",models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ("request_id",models.UUIDField(unique=True)),("amount",models.DecimalField(max_digits=15,decimal_places=2)),
            ("note",models.CharField(max_length=250)),("created_at",models.DateTimeField(auto_now_add=True)),
            ("deposit",models.ForeignKey(to="hospitality.reservationdeposit",on_delete=deletion.PROTECT,related_name="allocations")),
            ("charge",models.ForeignKey(to="hospitality.posaccountcharge",on_delete=deletion.PROTECT,related_name="deposit_allocations")),
            ("journal",models.OneToOneField(to="finance.ledgerjournal",on_delete=deletion.PROTECT)),
        ],options={"constraints":[models.CheckConstraint(condition=models.Q(amount__gt=0),name="reservation_deposit_allocation_positive")]}),
    ]
