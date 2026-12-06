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

    login_failure_count = models.PositiveSmallIntegerField(default=0, editable=False)
    login_failure_since = models.DateTimeField(null=True, blank=True, editable=False)
    login_locked_until = models.DateTimeField(null=True, blank=True, editable=False)
    mfa_secret_encrypted = models.TextField(blank=True, default="", editable=False)
    mfa_last_step = models.BigIntegerField(default=-1, editable=False)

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
