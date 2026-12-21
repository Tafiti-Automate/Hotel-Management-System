from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion as deletion


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0008_system_job_run"),
        ("authtoken", "0002_auto_20160226_1747"),
        ("departments", "0003_branch_hotel_profile_fields"),
    ]
    operations = [
        migrations.CreateModel(
            name="WorkspaceManagerLink",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("hotel_account", models.OneToOneField(on_delete=deletion.PROTECT, related_name="hotel_workspace_link", to=settings.AUTH_USER_MODEL)),
                ("retail_account", models.OneToOneField(on_delete=deletion.PROTECT, related_name="retail_workspace_link", to=settings.AUTH_USER_MODEL)),
                ("hotel_branch", models.ForeignKey(on_delete=deletion.PROTECT, related_name="+", to="departments.branch")),
                ("retail_branch", models.ForeignKey(on_delete=deletion.PROTECT, related_name="+", to="departments.branch")),
                ("role", models.CharField(max_length=80)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
        ),
        migrations.CreateModel(
            name="WorkspaceSwitchSession",
            fields=[
                ("token", models.OneToOneField(on_delete=deletion.CASCADE, primary_key=True, related_name="workspace_switch_session", serialize=False, to="authtoken.token")),
                ("authority", models.CharField(max_length=64)),
                ("link", models.ForeignKey(on_delete=deletion.CASCADE, to="accounts.workspacemanagerlink")),
            ],
        ),
    ]
