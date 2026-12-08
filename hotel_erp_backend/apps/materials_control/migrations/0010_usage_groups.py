import uuid

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("departments", "0001_initial"),
        ("materials_control", "0009_department_gl_mapping"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="UsageGroup",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("name", models.CharField(max_length=100)),
                ("description", models.TextField(blank=True)),
                ("is_active", models.BooleanField(default=True)),
                ("branch", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="usage_groups", to="departments.branch")),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="created_usagegroups", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ("name",)},
        ),
        migrations.AddConstraint(
            model_name="usagegroup",
            constraint=models.UniqueConstraint(fields=("branch", "name"), name="unique_usage_group_name_per_branch"),
        ),
        migrations.AddField(
            model_name="wasterecord",
            name="usage_group",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="waste_records", to="materials_control.usagegroup"),
        ),
        migrations.AlterField(
            model_name="wasterecord",
            name="reason_code",
            field=models.CharField(choices=[("broken_service", "Broken in service"), ("expired", "Expired"), ("prep_spoilage", "Kitchen prep spoilage"), ("vip_complimentary", "VIP complimentary"), ("staff_meal", "Staff meal"), ("quality_rejection", "Quality rejection"), ("usage_group", "Configured usage group"), ("other", "Other")], max_length=40),
        ),
    ]
