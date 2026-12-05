import uuid
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion as deletion

class Migration(migrations.Migration):
    dependencies=[("hospitality","0014_room_service"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations=[
        migrations.CreateModel(name="POSCashReversal",fields=[
            ("id",models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ("reference",models.CharField(max_length=50,unique=True)),
            ("amount",models.DecimalField(max_digits=15,decimal_places=2)),
            ("reason",models.CharField(max_length=250)),
            ("requested_at",models.DateTimeField(auto_now_add=True)),
            ("status",models.CharField(max_length=16,choices=[("pending","Pending"),("approved","Approved"),("rejected","Rejected"),("paid","Paid")],default="pending")),
            ("decision_history",models.JSONField(default=list,blank=True)),
            ("paid_at",models.DateTimeField(null=True,blank=True)),
            ("payout_note",models.CharField(max_length=250,blank=True)),
            ("receipt",models.OneToOneField(to="hospitality.poscashreceipt",on_delete=deletion.PROTECT,related_name="reversal")),
            ("requested_by",models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT,related_name="+")),
            ("approved_by",models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT,related_name="+",null=True,blank=True)),
            ("paid_by",models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT,related_name="+",null=True,blank=True)),
            ("journal",models.OneToOneField(to="finance.ledgerjournal",on_delete=deletion.PROTECT,null=True,blank=True)),
            ("cashflow",models.OneToOneField(to="finance.cashflow",on_delete=deletion.PROTECT,null=True,blank=True)),
        ],options={"constraints":[
            models.CheckConstraint(condition=models.Q(amount__gt=0),name="pos_cash_reversal_positive"),
            models.CheckConstraint(condition=models.Q(status="paid",journal__isnull=False,cashflow__isnull=False,paid_at__isnull=False,paid_by__isnull=False,approved_by__isnull=False)|(~models.Q(status="paid")&models.Q(journal__isnull=True,cashflow__isnull=True,paid_at__isnull=True,paid_by__isnull=True)),name="pos_cash_reversal_payout"),
        ]}),
    ]
