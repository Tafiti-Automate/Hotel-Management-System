import uuid
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion as deletion


class Migration(migrations.Migration):
    dependencies = [("accounts", "0007_system_incident")]
    operations = [
        migrations.CreateModel(
            name="SystemJobRun",
            fields=[
                ("id", models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
                ("job", models.CharField(max_length=48)),
                ("slot", models.DateTimeField()),
                ("actor", models.ForeignKey(to=settings.AUTH_USER_MODEL, on_delete=deletion.PROTECT, related_name="+")),
                ("status", models.CharField(max_length=12, default="running", choices=[(x, x.title()) for x in ("running", "succeeded", "failed")])),
                ("started_at", models.DateTimeField(auto_now_add=True)),
                ("finished_at", models.DateTimeField(null=True, blank=True)),
                ("result", models.JSONField(default=dict, blank=True)),
                ("error_code", models.CharField(max_length=48, blank=True)),
            ],
            options={"ordering": ("-started_at", "-pk"), "constraints": [
                models.UniqueConstraint(fields=("job", "slot"), name="unique_system_job_slot"),
            ]},
        ),
    ]
