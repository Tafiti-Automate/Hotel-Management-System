import uuid
from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    ACCOUNT_EMPLOYEE = "employee"
    ACCOUNT_SYSTEM = "system"
    ACCOUNT_TYPE_CHOICES = (
        (ACCOUNT_EMPLOYEE, "Employee account"),
        (ACCOUNT_SYSTEM, "System account"),
    )

    employee_code = models.CharField(max_length=50, unique=True)
    account_type = models.CharField(max_length=20, choices=ACCOUNT_TYPE_CHOICES, default=ACCOUNT_EMPLOYEE)
    phone = models.CharField(max_length=20, blank=True)
    must_change_password = models.BooleanField(default=False)
    temporary_password_expires_at = models.DateTimeField(null=True, blank=True)

    REQUIRED_FIELDS = ["employee_code"]

    def __str__(self):
        display_name = self.get_full_name() or self.username
        return f"{display_name} ({self.employee_code})"


class EmployeeAccessRequest(models.Model):
    """Independent approval evidence; no credentials are stored in requests."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="access_requests")
    property = models.ForeignKey("departments.Branch", on_delete=models.PROTECT)
    department = models.ForeignKey("departments.Department", on_delete=models.PROTECT)
    requested_role = models.CharField(max_length=150)
    reason = models.CharField(max_length=500)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="submitted_access_requests")
    requested_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=16, default="pending", choices=[(x,x.title()) for x in ("pending","approved","rejected","cancelled","fulfilled")])
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="reviewed_access_requests")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=500, blank=True)
    fulfilled_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="fulfilled_access_requests")
    fulfilled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="cancelled_access_requests")
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancellation_note = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ("-requested_at",)
        constraints = [models.UniqueConstraint(fields=("employee",), condition=models.Q(status__in=("pending","approved")), name="unique_open_employee_access_request")]



class SystemIncident(models.Model):
    """Installation-wide IT incident; not a financial transaction."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=120)
    category = models.CharField(max_length=24, choices=[(x, x.title()) for x in ("application", "payment", "backup", "scheduled_job", "deployment", "security", "maintenance")])
    severity = models.CharField(max_length=12, choices=[(x, x.title()) for x in ("critical", "high", "medium", "low")])
    status = models.CharField(max_length=16, default="open", choices=[(x, x.title()) for x in ("open", "acknowledged", "resolved")])
    source_key = models.CharField(max_length=64, blank=True, default="")
    description = models.CharField(max_length=500)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    acknowledged_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    acknowledgement_note = models.CharField(max_length=500, blank=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_note = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        constraints = [
            models.UniqueConstraint(fields=("source_key",), condition=models.Q(status__in=("open", "acknowledged")) & ~models.Q(source_key=""), name="unique_active_system_incident_source"),
        ]


class SystemJobRun(models.Model):
    """Durable evidence of a scheduler invocation, not proof of infrastructure uptime."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    job = models.CharField(max_length=48)
    slot = models.DateTimeField()
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=12, default="running", choices=[(x, x.title()) for x in ("running", "succeeded", "failed")])
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    result = models.JSONField(default=dict, blank=True)
    error_code = models.CharField(max_length=48, blank=True)

    class Meta:
        ordering = ("-started_at", "-pk")
        constraints = [models.UniqueConstraint(fields=("job", "slot"), name="unique_system_job_slot")]


class WorkspaceManagerLink(models.Model):
    """Explicit same-person link between two pre-provisioned operating identities."""
    hotel_account = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="hotel_workspace_link")
    retail_account = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="retail_workspace_link")
    hotel_branch = models.ForeignKey("departments.Branch", on_delete=models.PROTECT, related_name="+")
    retail_branch = models.ForeignKey("departments.Branch", on_delete=models.PROTECT, related_name="+")
    role = models.CharField(max_length=80)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)


class WorkspaceSwitchSession(models.Model):
    """Provenance for a rotated token, invalidated by either account or its grant."""
    token = models.OneToOneField("authtoken.Token", on_delete=models.CASCADE, related_name="workspace_switch_session", primary_key=True)
    link = models.ForeignKey(WorkspaceManagerLink, on_delete=models.CASCADE)
    authority = models.CharField(max_length=64)
