import uuid
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("hospitality", "0038_fb_presentation"),
        ("employees", "0014_merge_payroll_nin"),
    ]
    operations = [
        migrations.AddField(model_name="propertyguest", name="vip", field=models.BooleanField(default=False)),
        migrations.AddField(model_name="propertyguest", name="preferences", field=models.CharField(blank=True, max_length=500)),
        migrations.CreateModel(
            name="GuestRegistrationCard",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("revision", models.PositiveIntegerField()),
                ("request_id", models.UUIDField()),
                ("identity_type", models.CharField(choices=[("passport", "Passport"), ("national_id", "National identity card"), ("other_photo_id", "Other acceptable photo identification")], max_length=20)),
                ("special_requests", models.CharField(blank=True, max_length=500)),
                ("correction_reason", models.CharField(blank=True, max_length=250)),
                ("snapshot", models.JSONField()),
                ("verified_at", models.DateTimeField(auto_now_add=True)),
                ("property_guest", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="registration_cards", to="hospitality.propertyguest")),
                ("reservation", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="registration_cards", to="hospitality.reservation")),
                ("verified_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="verified_guest_registrations", to="employees.employee")),
            ],
            options={"ordering": ("-revision",), "constraints": [
                models.UniqueConstraint(fields=("reservation", "revision"), name="unique_guest_card_revision"),
                models.UniqueConstraint(fields=("reservation", "request_id"), name="unique_guest_card_request"),
                models.CheckConstraint(condition=models.Q(revision__gte=1), name="guest_card_revision_positive"),
            ]},
        ),
    ]
