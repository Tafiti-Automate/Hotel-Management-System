import uuid
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion as deletion


class Migration(migrations.Migration):
    dependencies = [("hospitality", "0008_pos_account_charge"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name="POSSettlementAuthorization", fields=[
            ("id", models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
            ("method", models.CharField(max_length=20, choices=[("event_charge", "Charge to event"), ("house_use", "House use"), ("meal_plan", "Meal plan"), ("complimentary", "Complimentary")])),
            ("label", models.CharField(max_length=150)),
            ("limit", models.DecimalField(max_digits=15, decimal_places=2)),
            ("starts_on", models.DateField()), ("ends_on", models.DateField()),
            ("evidence", models.CharField(max_length=500)),
            ("status", models.CharField(max_length=16, choices=[("draft","Draft"),("approved","Approved"),("closed","Closed")], default="draft")),
            ("approved_at", models.DateTimeField(null=True, blank=True)),
            ("created_at", models.DateTimeField(auto_now_add=True)),
            ("branch", models.ForeignKey(to="departments.branch", on_delete=deletion.PROTECT)),
            ("outlet", models.ForeignKey(to="inventory.storelocation", on_delete=deletion.PROTECT)),
            ("customer", models.ForeignKey(to="customers.customer", on_delete=deletion.PROTECT, null=True, blank=True)),
            ("account", models.ForeignKey(to="finance.ledgeraccount", on_delete=deletion.PROTECT)),
            ("funding_journal", models.OneToOneField(to="finance.ledgerjournal", on_delete=deletion.PROTECT, null=True, blank=True)),
            ("prepared_by", models.ForeignKey(to=settings.AUTH_USER_MODEL, on_delete=deletion.PROTECT, related_name="+")),
            ("approved_by", models.ForeignKey(to=settings.AUTH_USER_MODEL, on_delete=deletion.PROTECT, related_name="+", null=True, blank=True)),
        ], options={"constraints": [
            models.CheckConstraint(condition=models.Q(limit__gt=0, ends_on__gte=models.F("starts_on")), name="pos_auth_limit_dates"),
            models.CheckConstraint(condition=models.Q(method="meal_plan", funding_journal__isnull=False, customer__isnull=False)|models.Q(method="event_charge", funding_journal__isnull=True, customer__isnull=False)|models.Q(method__in=("house_use","complimentary"), funding_journal__isnull=True), name="pos_auth_target_kind"),
        ]}),
        migrations.RemoveConstraint(model_name="posaccountcharge", name="pos_account_charge_target"),
        migrations.AlterField(model_name="posaccountcharge", name="method", field=models.CharField(max_length=20, choices=[("credit_sale", "Credit sale"), ("room_charge", "Charge to room"), ("event_charge", "Charge to event"), ("house_use", "House use"), ("meal_plan", "Meal plan"), ("complimentary", "Complimentary")])),
        migrations.AlterField(model_name="posaccountcharge", name="customer", field=models.ForeignKey(to="customers.customer", on_delete=deletion.PROTECT, null=True, blank=True)),
        migrations.AddField(model_name="posaccountcharge", name="authorization", field=models.ForeignKey(to="hospitality.possettlementauthorization", on_delete=deletion.PROTECT, null=True, blank=True, related_name="charges")),
        migrations.AddField(model_name="posaccountcharge", name="reason", field=models.CharField(max_length=250, blank=True, default=""), preserve_default=False),
        migrations.AddConstraint(model_name="posaccountcharge", constraint=models.CheckConstraint(condition=(models.Q(method="credit_sale", folio__isnull=True, authorization__isnull=True, customer__isnull=False) | models.Q(method="room_charge", folio__isnull=False, authorization__isnull=True, customer__isnull=False) | models.Q(method__in=("event_charge","meal_plan"), folio__isnull=True, authorization__isnull=False, customer__isnull=False) | models.Q(method__in=("house_use","complimentary"), folio__isnull=True, authorization__isnull=False)), name="pos_account_charge_target")),
    ]
