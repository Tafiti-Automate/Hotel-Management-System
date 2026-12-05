import uuid
from django.db import migrations, models
import django.db.models.deletion as deletion


class Migration(migrations.Migration):
    dependencies = [("hospitality", "0007_pos_electronic_evidence"), ("customers", "0003_initial")]
    operations = [
        migrations.CreateModel(name="POSAccountCharge", fields=[
            ("id", models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
            ("method", models.CharField(max_length=20, choices=[("credit_sale", "Credit sale"), ("room_charge", "Charge to room")])),
            ("reference", models.CharField(max_length=50, unique=True)),
            ("fingerprint", models.CharField(max_length=64)),
            ("business_date", models.DateField()),
            ("gross", models.DecimalField(max_digits=15, decimal_places=2)),
            ("net", models.DecimalField(max_digits=15, decimal_places=2)),
            ("tax", models.DecimalField(max_digits=15, decimal_places=2)),
            ("cogs", models.DecimalField(max_digits=18, decimal_places=2)),
            ("created_at", models.DateTimeField(auto_now_add=True)),
            ("pos_check", models.OneToOneField(to="hospitality.poscheck", on_delete=deletion.PROTECT, related_name="account_charge")),
            ("session", models.ForeignKey(to="hospitality.cashiersession", on_delete=deletion.PROTECT)),
            ("journal", models.OneToOneField(to="finance.ledgerjournal", on_delete=deletion.PROTECT)),
            ("customer", models.ForeignKey(to="customers.customer", on_delete=deletion.PROTECT)),
            ("folio", models.ForeignKey(to="hospitality.guestfolio", on_delete=deletion.PROTECT, null=True, blank=True, related_name="pos_charges")),
        ], options={"constraints": [
            models.CheckConstraint(condition=models.Q(gross__gt=0, net__gte=0, tax__gte=0, cogs__gte=0), name="pos_account_charge_positive"),
            models.CheckConstraint(condition=models.Q(gross=models.F("net")+models.F("tax")), name="pos_account_charge_tax_balance"),
            models.CheckConstraint(condition=models.Q(method="credit_sale", folio__isnull=True)|models.Q(method="room_charge", folio__isnull=False), name="pos_account_charge_target"),
        ]}),
    ]
