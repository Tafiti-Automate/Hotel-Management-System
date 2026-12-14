import uuid
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion as deletion


class Migration(migrations.Migration):
    dependencies = [("accounts", "0006_employee_access_request")]
    operations = [
        migrations.CreateModel(
            name="SystemIncident",
            fields=[
                ("id", models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
                ("title", models.CharField(max_length=120)),
                ("category", models.CharField(max_length=24, choices=[(x, x.title()) for x in ("application", "payment", "backup", "scheduled_job", "deployment", "security", "maintenance")])),
                ("severity", models.CharField(max_length=12, choices=[(x, x.title()) for x in ("critical", "high", "medium", "low")])),
                ("status", models.CharField(max_length=16, default="open", choices=[(x, x.title()) for x in ("open", "acknowledged", "resolved")])),
                ("source_key", models.CharField(max_length=64, blank=True, default="")),
                ("description", models.CharField(max_length=500)),
                ("created_by", models.ForeignKey(to=settings.AUTH_USER_MODEL, on_delete=deletion.PROTECT, related_name="+")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("acknowledged_by", models.ForeignKey(to=settings.AUTH_USER_MODEL, on_delete=deletion.PROTECT, null=True, blank=True, related_name="+")),
                ("acknowledged_at", models.DateTimeField(null=True, blank=True)),
                ("acknowledgement_note", models.CharField(max_length=500, blank=True)),
                ("resolved_by", models.ForeignKey(to=settings.AUTH_USER_MODEL, on_delete=deletion.PROTECT, null=True, blank=True, related_name="+")),
                ("resolved_at", models.DateTimeField(null=True, blank=True)),
                ("resolution_note", models.CharField(max_length=500, blank=True)),
            ],
            options={"ordering": ("-created_at", "-pk"), "constraints": [
                models.UniqueConstraint(fields=("source_key",), condition=models.Q(status__in=("open", "acknowledged")) & ~models.Q(source_key=""), name="unique_active_system_incident_source"),
            ]},
        ),
    ]
