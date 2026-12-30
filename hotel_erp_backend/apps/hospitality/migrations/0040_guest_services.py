import uuid

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("hospitality", "0039_guest_lifecycle"),
        ("employees", "0014_merge_payroll_nin"),
    ]
    operations = [
        migrations.CreateModel(
            name="GuestServiceRequest",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("category", models.CharField(choices=[("complaint", "Complaint"), ("concierge", "Concierge"), ("wake_up", "Wake-up call"), ("luggage", "Luggage assistance"), ("housekeeping", "Housekeeping"), ("engineering", "Engineering"), ("laundry", "Laundry"), ("food_beverage", "Food & beverage"), ("other", "Other guest request")], max_length=20)),
                ("department", models.CharField(choices=[("front_office", "Front Office"), ("housekeeping", "Housekeeping"), ("engineering", "Engineering"), ("laundry", "Laundry"), ("food_beverage", "Food & beverage")], max_length=20)),
                ("priority", models.CharField(choices=[("normal", "Normal"), ("urgent", "Urgent")], default="normal", max_length=10)),
                ("status", models.CharField(choices=[("open", "Open"), ("in_progress", "In progress"), ("resolved", "Resolved"), ("cancelled", "Cancelled")], default="open", max_length=20)),
                ("subject", models.CharField(max_length=120)),
                ("instructions", models.CharField(blank=True, max_length=500)),
                ("luggage_pieces", models.PositiveSmallIntegerField(blank=True, null=True)),
                ("due_at", models.DateTimeField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("started_at", models.DateTimeField(blank=True, null=True)),
                ("closed_at", models.DateTimeField(blank=True, null=True)),
                ("resolution", models.CharField(blank=True, max_length=500)),
                ("revision", models.PositiveIntegerField(default=1)),
                ("reservation", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="guest_service_requests", to="hospitality.reservation")),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="created_guest_service_requests", to="employees.employee")),
                ("assigned_to", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="assigned_guest_service_requests", to="employees.employee")),
            ],
            options={"ordering": ("due_at", "id"), "indexes": [models.Index(fields=["department", "status", "due_at"], name="guest_service_queue_idx")]},
        ),
        migrations.CreateModel(
            name="GuestServiceEvent",
            fields=[
                ("id", models.UUIDField(editable=False, primary_key=True, serialize=False)),
                ("action", models.CharField(max_length=20)),
                ("revision", models.PositiveIntegerField()),
                ("department", models.CharField(max_length=20)),
                ("status", models.CharField(max_length=20)),
                ("note", models.CharField(blank=True, max_length=500)),
                ("fingerprint", models.CharField(max_length=64)),
                ("occurred_at", models.DateTimeField(auto_now_add=True)),
                ("actor", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="guest_service_events", to="employees.employee")),
                ("request", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="events", to="hospitality.guestservicerequest")),
            ],
            options={"ordering": ("revision",), "constraints": [models.UniqueConstraint(fields=("request", "revision"), name="unique_guest_service_revision")]},
        ),
        migrations.CreateModel(
            name="GuestServiceHandover",
            fields=[
                ("id", models.UUIDField(editable=False, primary_key=True, serialize=False)),
                ("prepared_at", models.DateTimeField(auto_now_add=True)),
                ("note", models.CharField(blank=True, max_length=500)),
                ("outstanding", models.JSONField(default=list)),
                ("acknowledged_at", models.DateTimeField(blank=True, null=True)),
                ("branch", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="guest_service_handovers", to="departments.branch")),
                ("prepared_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="prepared_guest_service_handovers", to="employees.employee")),
                ("acknowledged_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="acknowledged_guest_service_handovers", to="employees.employee")),
            ],
            options={"ordering": ("-prepared_at",), "constraints": [
                models.UniqueConstraint(fields=("branch",), condition=models.Q(acknowledged_at__isnull=True), name="one_pending_guest_handover"),
                models.CheckConstraint(condition=models.Q(acknowledged_at__isnull=True, acknowledged_by__isnull=True) | models.Q(acknowledged_at__isnull=False, acknowledged_by__isnull=False), name="guest_handover_ack_pair"),
            ]},
        ),
    ]
