"""Property booking contracts; native reservations and billing remain the source of truth."""
import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class ImmutableBookingQuerySet(models.QuerySet):
    def update(self, *args, **kwargs):
        raise ValidationError("Confirmed booking evidence cannot be edited.")

    def delete(self, *args, **kwargs):
        raise ValidationError("Confirmed booking evidence cannot be deleted.")

    def bulk_update(self, *args, **kwargs):
        raise ValidationError("Confirmed booking evidence cannot be edited.")


class ImmutableBookingRecord(models.Model):
    objects = ImmutableBookingQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Confirmed booking evidence cannot be edited.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Confirmed booking evidence cannot be deleted.")


class CorporateProfile(models.Model):
    """Booking contact only, not a customer ledger or credit account."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey("departments.Branch", on_delete=models.PROTECT)
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=160)
    contact_name = models.CharField(max_length=100, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    active = models.BooleanField(default=True)
    created_by = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("name", "code")
        constraints = [models.UniqueConstraint(fields=["branch", "code"], name="booking_corporate_code_property")]


class BookingRate(models.Model):
    """Named flexible rate/room package approved by Finance; only retirement is editable."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey("departments.Branch", on_delete=models.PROTECT)
    room_type = models.ForeignKey("hospitality.RoomType", on_delete=models.PROTECT)
    corporate = models.ForeignKey(CorporateProfile, on_delete=models.PROTECT, null=True, blank=True)
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=100)
    inclusions = models.CharField(max_length=250, blank=True)
    active = models.BooleanField(default=True)
    created_by = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("name", "code")
        constraints = [models.UniqueConstraint(fields=["branch", "code"], name="booking_rate_code_property")]


class BookingRateSegment(ImmutableBookingRecord):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    rate = models.ForeignKey(BookingRate, on_delete=models.PROTECT, related_name="segments")
    # Native plan controls pricing and tax validity; do not create parallel monetary ledgers.
    native_plan = models.OneToOneField("hospitality.RoomRatePlan", on_delete=models.PROTECT, related_name="booking_segment")


class BookingGroup(ImmutableBookingRecord):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey("departments.Branch", on_delete=models.PROTECT)
    corporate = models.ForeignKey(CorporateProfile, on_delete=models.PROTECT, null=True, blank=True)
    corporate_name = models.CharField(max_length=160, blank=True)
    reference = models.CharField(max_length=60, unique=True)
    name = models.CharField(max_length=150)
    arrival = models.DateField()
    departure = models.DateField()
    total = models.DecimalField(max_digits=20, decimal_places=2)
    evidence = models.CharField(max_length=250)
    request_id = models.UUIDField()
    request_digest = models.CharField(max_length=64)
    quote_fingerprint = models.CharField(max_length=64)
    created_by = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-id")
        constraints = [
            models.UniqueConstraint(fields=["branch", "request_id"], name="booking_group_request_once"),
            models.CheckConstraint(condition=Q(departure__gt=models.F("arrival"), total__gt=0), name="booking_group_positive_contract"),
        ]


class BookingMember(ImmutableBookingRecord):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    group = models.ForeignKey(BookingGroup, on_delete=models.PROTECT, related_name="members")
    reservation = models.OneToOneField("hospitality.Reservation", on_delete=models.PROTECT, related_name="booking_member")
    rate = models.ForeignKey(BookingRate, on_delete=models.PROTECT)
    # Booked values remain available if permitted room moves occur.
    room_number = models.CharField(max_length=20)
    plan_name = models.CharField(max_length=100)
    inclusions = models.CharField(max_length=250, blank=True)
    quote_total = models.DecimalField(max_digits=20, decimal_places=2)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(quote_total__gt=0), name="booking_member_positive_total")]


class StayNightRate(ImmutableBookingRecord):
    """Agreed daily rate snapshot; it is not an accommodation charge or GL posting."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    agreement = models.ForeignKey("hospitality.StayRateAgreement", on_delete=models.PROTECT, related_name="booking_nights")
    source_plan = models.ForeignKey("hospitality.RoomRatePlan", on_delete=models.PROTECT)
    night = models.DateField()
    gross = models.DecimalField(max_digits=15, decimal_places=2)
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2)
    net = models.DecimalField(max_digits=15, decimal_places=2)
    tax = models.DecimalField(max_digits=15, decimal_places=2)

    class Meta:
        ordering = ("night",)
        constraints = [
            models.UniqueConstraint(fields=["agreement", "night"], name="booking_one_contract_per_night"),
            models.CheckConstraint(condition=Q(gross__gt=0, tax_rate__gte=0, tax_rate__lte=100, net__gte=0, tax__gte=0, gross=models.F("net") + models.F("tax")), name="booking_nightly_rate_balanced"),
        ]
