import uuid
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion as deletion


class Migration(migrations.Migration):
    dependencies = [
        ("hospitality", "0006_pos_cash_receipt"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(name="POSElectronicEvidence", fields=[
            ("id", models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
            ("channel", models.CharField(max_length=20, choices=[("mobile_money", "Mobile money"), ("card", "Card"), ("bank_transfer", "Bank transfer")])),
            ("reference", models.CharField(max_length=100)),
            ("fingerprint", models.CharField(max_length=64)),
            ("amount", models.DecimalField(max_digits=15, decimal_places=2)),
            ("business_date", models.DateField()),
            ("status", models.CharField(max_length=16, choices=[("pending", "Pending review"), ("matched", "Statement matched"), ("rejected", "Rejected")], default="pending")),
            ("created_at", models.DateTimeField(auto_now_add=True)),
            ("reviewed_at", models.DateTimeField(null=True, blank=True)),
            ("review_note", models.CharField(max_length=500, blank=True)),
            ("pos_check", models.ForeignKey(to="hospitality.poscheck", on_delete=deletion.PROTECT, related_name="electronic_evidence")),
            ("session", models.ForeignKey(to="hospitality.cashiersession", on_delete=deletion.PROTECT)),
            ("reviewed_by", models.ForeignKey(to=settings.AUTH_USER_MODEL, on_delete=deletion.PROTECT, null=True, blank=True, related_name="+")),
        ], options={"constraints": [
            models.UniqueConstraint(fields=("channel", "reference"), name="pos_evidence_unique_reference"),
            models.UniqueConstraint(fields=("pos_check",), condition=models.Q(status__in=("pending", "matched")), name="pos_evidence_active_check"),
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="pos_evidence_amount_positive"),
        ]}),
    ]
