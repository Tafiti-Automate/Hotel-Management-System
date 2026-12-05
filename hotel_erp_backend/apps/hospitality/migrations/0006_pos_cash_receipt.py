import uuid
from django.db import migrations, models
import django.db.models.deletion as deletion


class Migration(migrations.Migration):
    dependencies = [
        ("hospitality", "0005_posorderline_order_note_kitchenorderticket_and_more"),
        ("finance", "0012_account_reconciliation"),
    ]
    operations = [
        migrations.CreateModel(
            name="POSCashReceipt",
            fields=[
                ("id", models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
                ("receipt_number", models.CharField(max_length=50, unique=True)),
                ("fingerprint", models.CharField(max_length=64)),
                ("business_date", models.DateField()),
                ("gross", models.DecimalField(max_digits=15, decimal_places=2)),
                ("net", models.DecimalField(max_digits=15, decimal_places=2)),
                ("tax", models.DecimalField(max_digits=15, decimal_places=2)),
                ("tendered", models.DecimalField(max_digits=15, decimal_places=2)),
                ("change", models.DecimalField(max_digits=15, decimal_places=2)),
                ("cogs", models.DecimalField(max_digits=18, decimal_places=2)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("pos_check", models.OneToOneField(to="hospitality.poscheck", on_delete=deletion.PROTECT, related_name="cash_receipt")),
                ("session", models.ForeignKey(to="hospitality.cashiersession", on_delete=deletion.PROTECT, related_name="cash_receipts")),
                ("journal", models.OneToOneField(to="finance.ledgerjournal", on_delete=deletion.PROTECT)),
                ("cashflow", models.OneToOneField(to="finance.cashflow", on_delete=deletion.PROTECT)),
            ],
            options={"constraints": [
                models.CheckConstraint(condition=models.Q(gross__gt=0, net__gte=0, tax__gte=0, cogs__gte=0), name="pos_cash_receipt_positive"),
                models.CheckConstraint(condition=models.Q(gross=models.F("net") + models.F("tax")), name="pos_cash_receipt_tax_balance"),
                models.CheckConstraint(condition=models.Q(tendered=models.F("gross") + models.F("change"), change__gte=0), name="pos_cash_receipt_tender_balance"),
            ]},
        ),
    ]
