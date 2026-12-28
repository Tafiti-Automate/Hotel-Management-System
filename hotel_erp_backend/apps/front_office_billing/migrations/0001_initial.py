# Initial split folio billing attribution schema.
import uuid
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    # Keep this dependency at the hospitality leaf present when this migration
    # was introduced. A moving leaf invalidates already-applied history.
    dependencies = [("hospitality", "0037_propertyguest_nationality")]

    operations = [
        migrations.CreateModel(
            name="BillingWindow",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("kind", models.CharField(choices=[("guest", "Guest"), ("company", "Company")], max_length=12)),
                ("name", models.CharField(max_length=200)),
                ("reference", models.CharField(blank=True, max_length=100)),
                ("evidence", models.CharField(blank=True, max_length=250)),
                ("request_id", models.UUIDField(unique=True)),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="employees.employee")),
                ("folio", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="billing_windows", to="hospitality.guestfolio")),
            ],
            options={"constraints": [
                models.UniqueConstraint(fields=("folio", "kind", "name"), name="fo_window_unique_name"),
                models.UniqueConstraint(condition=models.Q(kind="guest"), fields=("folio",), name="fo_window_one_guest"),
                models.CheckConstraint(condition=models.Q(kind="guest", reference="") | (models.Q(kind="company") & ~models.Q(reference="") & ~models.Q(evidence="")), name="fo_window_payer_evidence"),
            ]},
        ),
        migrations.CreateModel(
            name="ChargeRouting",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("gross", models.DecimalField(decimal_places=2, max_digits=15)),
                ("evidence", models.CharField(max_length=250)),
                ("request_id", models.UUIDField(unique=True)),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="employees.employee")),
                ("folio", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="charge_routings", to="hospitality.guestfolio")),
                ("night", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="billing_routing", to="hospitality.accommodationnight")),
                ("charge", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="billing_routing", to="hospitality.posaccountcharge")),
            ],
            options={"constraints": [
                models.CheckConstraint(condition=models.Q(night__isnull=False, charge__isnull=True) | models.Q(night__isnull=True, charge__isnull=False), name="fo_routing_one_source"),
                models.CheckConstraint(condition=models.Q(gross__gt=0), name="fo_routing_gross_positive"),
            ]},
        ),
        migrations.CreateModel(
            name="BillingAllocation",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=15)),
                ("routing", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="allocations", to="front_office_billing.chargerouting")),
                ("window", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="allocations", to="front_office_billing.billingwindow")),
            ],
            options={"constraints": [
                models.UniqueConstraint(fields=("routing", "window"), name="fo_one_allocation_per_window"),
                models.CheckConstraint(condition=models.Q(amount__gt=0), name="fo_allocation_positive"),
            ]},
        ),
        migrations.CreateModel(
            name="WindowSettlement",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("request_id", models.UUIDField(unique=True)),
                ("allocation", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="settlements", to="front_office_billing.billingallocation")),
                ("settlement", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="billing_window_link", to="hospitality.foliosettlement")),
            ],
        ),
    ]
