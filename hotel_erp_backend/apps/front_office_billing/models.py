"""Financial routing records only. Existing PMS ledger remains authoritative."""
import uuid

from django.core.exceptions import ValidationError
from django.db import models


class ImmutableRecord(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Billing routing evidence is immutable.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Billing routing evidence cannot be deleted.")


class BillingWindow(ImmutableRecord):
    GUEST = "guest"
    COMPANY = "company"
    folio = models.ForeignKey("hospitality.GuestFolio", on_delete=models.PROTECT, related_name="billing_windows")
    kind = models.CharField(max_length=12, choices=[(GUEST, "Guest"), (COMPANY, "Company")])
    name = models.CharField(max_length=200)
    reference = models.CharField(max_length=100, blank=True)
    evidence = models.CharField(max_length=250, blank=True)
    request_id = models.UUIDField(unique=True)
    created_by = models.ForeignKey("employees.Employee", on_delete=models.PROTECT)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("folio", "kind", "name"), name="fo_window_unique_name"),
            models.UniqueConstraint(fields=("folio",), condition=models.Q(kind="guest"), name="fo_window_one_guest"),
            models.CheckConstraint(condition=models.Q(kind="guest", reference="") | (models.Q(kind="company") & ~models.Q(reference="") & ~models.Q(evidence="")), name="fo_window_payer_evidence"),
        ]


class ChargeRouting(ImmutableRecord):
    folio = models.ForeignKey("hospitality.GuestFolio", on_delete=models.PROTECT, related_name="charge_routings")
    night = models.OneToOneField("hospitality.AccommodationNight", on_delete=models.PROTECT, null=True, blank=True, related_name="billing_routing")
    charge = models.OneToOneField("hospitality.POSAccountCharge", on_delete=models.PROTECT, null=True, blank=True, related_name="billing_routing")
    gross = models.DecimalField(max_digits=15, decimal_places=2)
    evidence = models.CharField(max_length=250)
    request_id = models.UUIDField(unique=True)
    created_by = models.ForeignKey("employees.Employee", on_delete=models.PROTECT)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(night__isnull=False, charge__isnull=True) | models.Q(night__isnull=True, charge__isnull=False), name="fo_routing_one_source"),
            models.CheckConstraint(condition=models.Q(gross__gt=0), name="fo_routing_gross_positive"),
        ]


class BillingAllocation(ImmutableRecord):
    routing = models.ForeignKey(ChargeRouting, on_delete=models.PROTECT, related_name="allocations")
    window = models.ForeignKey(BillingWindow, on_delete=models.PROTECT, related_name="allocations")
    amount = models.DecimalField(max_digits=15, decimal_places=2)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("routing", "window"), name="fo_one_allocation_per_window"),
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="fo_allocation_positive"),
        ]


class WindowSettlement(ImmutableRecord):
    allocation = models.ForeignKey(BillingAllocation, on_delete=models.PROTECT, related_name="settlements")
    settlement = models.OneToOneField("hospitality.FolioSettlement", on_delete=models.PROTECT, related_name="billing_window_link")
    request_id = models.UUIDField(unique=True)
