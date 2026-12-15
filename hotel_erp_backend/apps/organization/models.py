from django.db import models

from core.mixins.models import BaseModel


class Hotel(BaseModel):
    

    BUSINESS_TYPE_SINGLE = "single"
    BUSINESS_TYPE_GROUP = "group"
    BUSINESS_TYPE_CHOICES = [
        (BUSINESS_TYPE_SINGLE, "Single Hotel"),
        (BUSINESS_TYPE_GROUP, "Hotel Group / Multiple Branches"),
    ]

    name = models.CharField(max_length=150, unique=True)
    legal_name = models.CharField(max_length=200, blank=True)
    business_type = models.CharField(
        max_length=20,
        choices=BUSINESS_TYPE_CHOICES,
        default=BUSINESS_TYPE_SINGLE,
        help_text="Use Single Hotel for one property, or Hotel Group for many branches.",
    )
    registration_number = models.CharField(max_length=100, blank=True)
    tax_identification_number = models.CharField(
        "TIN", max_length=100, blank=True
    )
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    alternate_phone = models.CharField(max_length=30, blank=True)
    website = models.URLField(blank=True)
    logo = models.ImageField(upload_to="hotel_logos/", blank=True, null=True, max_length=500)
    address = models.TextField(blank=True)
    city = models.CharField(max_length=100, blank=True)
    country = models.CharField(max_length=100, default="Uganda")
    currency = models.CharField(max_length=10, default="UGX")
    timezone = models.CharField(max_length=50, default="Africa/Kampala")
    brand_primary_color = models.CharField(max_length=7, blank=True, default="#1D4ED8")
    brand_secondary_color = models.CharField(max_length=7, blank=True, default="#0F766E")
    brand_accent_color = models.CharField(max_length=7, blank=True, default="#D97706")
    use_logo_theme = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)

    class Meta(BaseModel.Meta):
        ordering = ("name",)

    def __str__(self):
        return self.name


class TenantInstallation(models.Model):
    """Binding of a newly provisioned operational database to one tenant UUID."""
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    tenant_id = models.UUIDField(unique=True, editable=False)
    hostname = models.CharField(max_length=253, editable=False)
    profile = models.CharField(max_length=32, editable=False)
    initial_company_id = models.UUIDField(editable=False)
    initial_admin_username = models.CharField(max_length=150, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name="tenant_installation_singleton")]
