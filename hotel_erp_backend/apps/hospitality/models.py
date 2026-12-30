"""Shared PMS and POS document foundations.

Branch is the property boundary. Room and reservation workflows use Customer
rather than a second, inconsistent guest master. Operational posting endpoints
are intentionally deferred until per-property permission and locking controls
have been implemented.
"""
import uuid
from django.core.exceptions import ValidationError
from django.db import models
from core.mixins.models import BaseModel


class RoomType(BaseModel):
    branch = models.ForeignKey("departments.Branch", on_delete=models.PROTECT, related_name="room_types")
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=100)
    capacity = models.PositiveSmallIntegerField(default=2)
    is_active = models.BooleanField(default=True)

    class Meta(BaseModel.Meta):
        ordering = ("branch__name", "name")
        constraints = [
            models.UniqueConstraint(fields=("branch", "code"), name="unique_room_type_per_property"),
        ]

    def __str__(self):
        return f"{self.branch}: {self.name}"


class Room(BaseModel):
    STATUS_VACANT = "vacant"
    STATUS_OCCUPIED = "occupied"
    STATUS_OUT_OF_ORDER = "out_of_order"
    STATUS_CHOICES = [
        (STATUS_VACANT, "Vacant"), (STATUS_OCCUPIED, "Occupied"),
        (STATUS_OUT_OF_ORDER, "Out of order"),
    ]
    branch = models.ForeignKey("departments.Branch", on_delete=models.PROTECT, related_name="hotel_rooms")
    room_type = models.ForeignKey(RoomType, on_delete=models.PROTECT, related_name="rooms")
    number = models.CharField(max_length=20)
    floor = models.CharField(max_length=20, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_VACANT)
    housekeeping_status = models.CharField(max_length=20, choices=[
        ("clean", "Clean"), ("dirty", "Dirty"), ("inspected", "Inspected"),
    ], default="dirty")
    is_active = models.BooleanField(default=True)

    class Meta(BaseModel.Meta):
        ordering = ("branch__name", "number")
        constraints = [
            models.UniqueConstraint(fields=("branch", "number"), name="unique_room_number_per_property"),
        ]

    def clean(self):
        super().clean()
        if self.room_type_id and self.branch_id and self.room_type.branch_id != self.branch_id:
            raise ValidationError({"room_type": "Room type must belong to the room's property."})

    def __str__(self):
        return f"{self.branch}: Room {self.number}"


class Reservation(BaseModel):
    STATUS_RESERVED = "reserved"
    STATUS_CHECKED_IN = "checked_in"
    STATUS_CHECKED_OUT = "checked_out"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_RESERVED, "Reserved"), (STATUS_CHECKED_IN, "Checked in"),
        (STATUS_CHECKED_OUT, "Checked out"), (STATUS_CANCELLED, "Cancelled"),
    ]
    branch = models.ForeignKey("departments.Branch", on_delete=models.PROTECT, related_name="hotel_reservations")
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="hotel_reservations")
    room = models.ForeignKey(Room, on_delete=models.PROTECT, related_name="reservations", null=True, blank=True)
    reference = models.CharField(max_length=60, unique=True)
    arrival_date = models.DateField()
    departure_date = models.DateField()
    adults = models.PositiveSmallIntegerField(default=1)
    children = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_RESERVED)
    checked_in_at = models.DateTimeField(null=True, blank=True)
    checked_in_by = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="hotel_checkins", null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta(BaseModel.Meta):
        ordering = ("-arrival_date", "reference")

    def clean(self):
        super().clean()
        if self.arrival_date and self.departure_date and self.departure_date <= self.arrival_date:
            raise ValidationError({"departure_date": "Departure must be after arrival."})
        if self.room_id and self.branch_id and self.room.branch_id != self.branch_id:
            raise ValidationError({"room": "Reservation room belongs to a different property."})
        if self.status == self.STATUS_CHECKED_IN and not self.room_id:
            raise ValidationError({"room": "A checked-in reservation must have a room."})
        # Overlap checks are advisory at model-validation time; the booking
        # service must take property/room locks before writing reservations.
        if self.room_id and self.arrival_date and self.departure_date and self.status in (
            self.STATUS_RESERVED, self.STATUS_CHECKED_IN,
        ):
            conflicts = Reservation.objects.filter(
                room_id=self.room_id,
                status__in=(self.STATUS_RESERVED, self.STATUS_CHECKED_IN),
                arrival_date__lt=self.departure_date,
                departure_date__gt=self.arrival_date,
            )
            if self.pk:
                conflicts = conflicts.exclude(pk=self.pk)
            if conflicts.exists():
                raise ValidationError({"room": "The room has another reservation during these dates."})


class POSCheck(BaseModel):
    STATUS_OPEN = "open"
    STATUS_SETTLED = "settled"
    STATUS_VOID = "void"
    STATUS_CHOICES = [
        (STATUS_OPEN, "Open"), (STATUS_SETTLED, "Settled"), (STATUS_VOID, "Voided"),
    ]
    branch = models.ForeignKey("departments.Branch", on_delete=models.PROTECT, related_name="pos_checks")
    outlet = models.ForeignKey(
        "inventory.StoreLocation", on_delete=models.PROTECT, related_name="hospitality_pos_checks"
    )
    table = models.ForeignKey(
        "POSTable", on_delete=models.PROTECT, related_name="pos_checks", null=True, blank=True,
    )
    membership = models.ForeignKey(
        "POSMembership", on_delete=models.PROTECT, related_name="pos_checks", null=True, blank=True,
    )
    pos_reservation = models.ForeignKey(
        "POSReservation", on_delete=models.PROTECT, related_name="pos_checks", null=True, blank=True,
    )
    reference = models.CharField(max_length=60, unique=True)
    reservation = models.ForeignKey(
        Reservation, on_delete=models.PROTECT, related_name="pos_checks", null=True, blank=True,
    )
    table_reference = models.CharField(max_length=30, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_OPEN)
    opened_by = models.ForeignKey(
        "employees.Employee", on_delete=models.PROTECT, related_name="opened_pos_checks",
    )
    assigned_waiter = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, null=True, blank=True, related_name="assigned_pos_checks")
    extra_charge = models.JSONField(default=dict, blank=True)
    pax = models.PositiveSmallIntegerField(null=True, blank=True)
    footer_snapshot = models.CharField(max_length=500, blank=True)
    room_service_delivered_at = models.DateTimeField(null=True, blank=True)
    room_service_delivered_by = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, null=True, blank=True, related_name="delivered_room_service_checks")
    room_service_delivery_note = models.CharField(max_length=250, blank=True)
    # Optional restaurant-service signals; no financial or occupancy posting.
    bill_requested_at = models.DateTimeField(null=True, blank=True)
    table_cleared_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta(BaseModel.Meta):
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=("table",), condition=models.Q(status="open", table__isnull=False),
                name="unique_open_pos_check_per_table",
            ),
            models.CheckConstraint(condition=models.Q(pax__isnull=True)|models.Q(pax__gte=1,pax__lte=255),name="pos_check_pax_range"),
            models.UniqueConstraint(fields=("reservation","outlet"), condition=models.Q(status="open",reservation__isnull=False), name="unique_open_room_service_per_outlet"),
            models.CheckConstraint(condition=models.Q(room_service_delivered_at__isnull=True,room_service_delivered_by__isnull=True)|models.Q(reservation__isnull=False,room_service_delivered_at__isnull=False,room_service_delivered_by__isnull=False),name="room_service_delivery_evidence"),
        ]

    def clean(self):
        super().clean()
        if self.outlet_id and self.branch_id and self.outlet.branch_id != self.branch_id:
            raise ValidationError({"outlet": "POS outlet must belong to the selected property."})
        if self.table_id and self.branch_id and self.table.branch_id != self.branch_id:
            raise ValidationError({"table": "POS table belongs to a different property."})
        if self.table_id and self.outlet_id and self.table.outlet_id != self.outlet_id:
            raise ValidationError({"table": "POS table belongs to a different outlet."})
        if self.membership_id and self.branch_id and self.membership.branch_id != self.branch_id:
            raise ValidationError({"membership": "POS member belongs to a different property."})
        if self.pos_reservation_id and self.branch_id and self.pos_reservation.branch_id != self.branch_id:
            raise ValidationError({"pos_reservation": "POS reservation belongs to a different property."})
        if self.pos_reservation_id and self.outlet_id and self.pos_reservation.outlet_id != self.outlet_id:
            raise ValidationError({"pos_reservation": "POS reservation belongs to a different outlet."})
        if self.pos_reservation_id and self.table_id and self.pos_reservation.table_id and self.pos_reservation.table_id != self.table_id:
            raise ValidationError({"table": "Use the table allocated to the POS reservation."})
        if self.reservation_id and self.branch_id and self.reservation.branch_id != self.branch_id:
            raise ValidationError({"reservation": "Room charge may not cross property boundaries."})
        if self.opened_by_id and self.branch_id and self.opened_by.branch_id != self.branch_id:
            raise ValidationError({"opened_by": "POS operator must belong to the selected property."})


class PropertyGuest(BaseModel):
    """Property-specific visibility for a shared Customer/guest record."""
    nationality = models.CharField(max_length=100, blank=True)
    vip = models.BooleanField(default=False)
    preferences = models.CharField(max_length=500, blank=True)
    branch = models.ForeignKey("departments.Branch", on_delete=models.PROTECT, related_name="registered_guests")
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="property_registrations")
    registered_by = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="registered_hotel_guests")

    class Meta(BaseModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=("branch", "customer"), name="unique_guest_property_registration"),
        ]
        ordering = ("-created_at",)


class GuestRegistrationCard(models.Model):
    """Append-only staff-attested stay registration, without ID numbers or scans."""
    IDENTITY_TYPES = [
        ("passport", "Passport"), ("national_id", "National identity card"),
        ("other_photo_id", "Other acceptable photo identification"),
    ]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reservation = models.ForeignKey(Reservation, on_delete=models.PROTECT, related_name="registration_cards")
    property_guest = models.ForeignKey(PropertyGuest, on_delete=models.PROTECT, related_name="registration_cards")
    revision = models.PositiveIntegerField()
    request_id = models.UUIDField()
    identity_type = models.CharField(max_length=20, choices=IDENTITY_TYPES)
    special_requests = models.CharField(max_length=500, blank=True)
    correction_reason = models.CharField(max_length=250, blank=True)
    snapshot = models.JSONField()
    verified_by = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="verified_guest_registrations")
    verified_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-revision",)
        constraints = [
            models.UniqueConstraint(fields=("reservation", "revision"), name="unique_guest_card_revision"),
            models.UniqueConstraint(fields=("reservation", "request_id"), name="unique_guest_card_request"),
            models.CheckConstraint(condition=models.Q(revision__gte=1), name="guest_card_revision_positive"),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Registration cards are immutable. Create an authorized correction.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Registration cards cannot be deleted through the guest workflow.")


class POSTable(BaseModel):
    """A physical restaurant or bar table assigned to one POS outlet."""

    branch = models.ForeignKey("departments.Branch", on_delete=models.PROTECT, related_name="pos_tables")
    outlet = models.ForeignKey("inventory.StoreLocation", on_delete=models.PROTECT, related_name="pos_tables")
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=100, blank=True)
    seats = models.PositiveSmallIntegerField(default=2)
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta(BaseModel.Meta):
        ordering = ("outlet__name", "sort_order", "code")
        constraints = [
            models.UniqueConstraint(fields=("outlet", "code"), name="unique_pos_table_code_per_outlet"),
        ]

    def clean(self):
        super().clean()
        if not 1 <= self.seats <= 255:
            raise ValidationError({"seats": "Table seats must be between 1 and 255."})
        if self.outlet_id and self.branch_id and self.outlet.branch_id != self.branch_id:
            raise ValidationError({"outlet": "POS table outlet must belong to the selected property."})
        self.code = self.code.strip().upper()
        self.name = self.name.strip()


class POSMembership(BaseModel):
    """Property-scoped membership for a shared customer record."""

    branch = models.ForeignKey("departments.Branch", on_delete=models.PROTECT, related_name="pos_memberships")
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="pos_memberships")
    membership_number = models.CharField(max_length=40, unique=True)
    is_active = models.BooleanField(default=True)
    notes = models.CharField(max_length=250, blank=True)

    class Meta(BaseModel.Meta):
        ordering = ("customer__name", "membership_number")
        constraints = [
            models.UniqueConstraint(fields=("branch", "customer"), name="unique_pos_membership_per_customer_property"),
        ]

    def clean(self):
        super().clean()
        self.membership_number = self.membership_number.strip().upper()
        self.notes = self.notes.strip()


class POSReservation(BaseModel):
    """Restaurant table booking; deliberately separate from room reservations."""

    STATUS_RESERVED = "reserved"
    STATUS_SEATED = "seated"
    STATUS_CANCELLED = "cancelled"
    STATUS_NO_SHOW = "no_show"
    STATUS_CHOICES = [
        (STATUS_RESERVED, "Reserved"), (STATUS_SEATED, "Seated"),
        (STATUS_CANCELLED, "Cancelled"), (STATUS_NO_SHOW, "No show"),
    ]
    branch = models.ForeignKey("departments.Branch", on_delete=models.PROTECT, related_name="pos_reservations")
    outlet = models.ForeignKey("inventory.StoreLocation", on_delete=models.PROTECT, related_name="pos_reservations")
    table = models.ForeignKey(POSTable, on_delete=models.PROTECT, related_name="reservations", null=True, blank=True)
    membership = models.ForeignKey(POSMembership, on_delete=models.PROTECT, related_name="reservations", null=True, blank=True)
    reference = models.CharField(max_length=60, unique=True)
    guest_name = models.CharField(max_length=180)
    guest_phone = models.CharField(max_length=30, blank=True)
    booked_for = models.DateTimeField()
    party_size = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_RESERVED)
    notes = models.TextField(blank=True)
    created_by_employee = models.ForeignKey(
        "employees.Employee", on_delete=models.PROTECT, related_name="created_pos_reservations",
    )

    class Meta(BaseModel.Meta):
        ordering = ("booked_for", "reference")

    def clean(self):
        super().clean()
        if not 1 <= self.party_size <= 255:
            raise ValidationError({"party_size": "Party size must be between 1 and 255."})
        if self.outlet_id and self.branch_id and self.outlet.branch_id != self.branch_id:
            raise ValidationError({"outlet": "POS reservation outlet must belong to the selected property."})
        if self.table_id and self.outlet_id and self.table.outlet_id != self.outlet_id:
            raise ValidationError({"table": "Table belongs to a different outlet."})
        if self.membership_id and self.branch_id and self.membership.branch_id != self.branch_id:
            raise ValidationError({"membership": "Member belongs to a different property."})
        if self.created_by_employee_id and self.branch_id and self.created_by_employee.branch_id != self.branch_id:
            raise ValidationError({"created_by_employee": "Reservation creator belongs to a different property."})


class POSOrderLine(BaseModel):
    """Draft POS sales line. No financial, folio or stock posting occurs here."""
    pos_check = models.ForeignKey(POSCheck, on_delete=models.PROTECT, related_name="order_lines")
    recipe = models.ForeignKey("materials_control.Recipe", on_delete=models.PROTECT, related_name="pos_draft_lines")
    client_reference = models.CharField(max_length=80)
    item_name_snapshot = models.CharField(max_length=180)
    quantity = models.DecimalField(max_digits=14, decimal_places=4)
    unit_price_snapshot = models.DecimalField(max_digits=15, decimal_places=2)
    line_total = models.DecimalField(max_digits=17, decimal_places=2)
    discount_amount = models.DecimalField(max_digits=17, decimal_places=2, default=0)
    order_note = models.CharField(max_length=250, blank=True)
    kitchen_ticket = models.ForeignKey(
        "KitchenOrderTicket", on_delete=models.PROTECT, related_name="source_lines", null=True, blank=True,
    )
    entered_by = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="entered_pos_lines")
    voided_at = models.DateTimeField(null=True, blank=True)
    voided_by = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="voided_pos_lines", null=True, blank=True)
    void_reason = models.CharField(max_length=250, blank=True)

    class Meta(BaseModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=("pos_check", "client_reference"), name="unique_pos_line_client_reference"),
            models.CheckConstraint(condition=models.Q(discount_amount__gte=0), name="pos_line_discount_nonnegative"),
        ]
        ordering = ("created_at",)

    def clean(self):
        super().clean()
        if self.quantity is not None and self.quantity <= 0:
            raise ValidationError({"quantity": "Order quantity must be positive."})
        if self.pos_check_id and self.recipe_id and self.recipe.outlet_id != self.pos_check.outlet_id:
            raise ValidationError({"recipe": "Menu item belongs to a different outlet."})
        if self.kitchen_ticket_id and self.kitchen_ticket.pos_check_id != self.pos_check_id:
            raise ValidationError({"kitchen_ticket": "Kitchen ticket must belong to this POS check."})


class KitchenOrderTicket(BaseModel):
    """Immutable KOT dispatch snapshot with chef-owned preparation status."""

    STATUS_NEW = "new"
    STATUS_SEEN = "seen"
    STATUS_PROCESSING = "processing"
    STATUS_READY = "ready"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_NEW, "New"), (STATUS_SEEN, "Seen"),
        (STATUS_PROCESSING, "Processing"), (STATUS_READY, "Ready"),
        (STATUS_CANCELLED, "Cancelled"),
    ]
    branch = models.ForeignKey("departments.Branch", on_delete=models.PROTECT, related_name="kitchen_order_tickets")
    outlet = models.ForeignKey("inventory.StoreLocation", on_delete=models.PROTECT, related_name="kitchen_order_tickets")
    pos_check = models.ForeignKey(POSCheck, on_delete=models.PROTECT, related_name="kitchen_tickets")
    ticket_number = models.CharField(max_length=90, unique=True)
    sequence = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_NEW)
    sent_by = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="sent_kitchen_tickets")
    status_changed_by = models.ForeignKey(
        "employees.Employee", on_delete=models.PROTECT, related_name="updated_kitchen_tickets", null=True, blank=True,
    )
    seen_at = models.DateTimeField(null=True, blank=True)
    processing_at = models.DateTimeField(null=True, blank=True)
    ready_at = models.DateTimeField(null=True, blank=True)

    class Meta(BaseModel.Meta):
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(fields=("pos_check", "sequence"), name="unique_kot_sequence_per_check"),
        ]

    def clean(self):
        super().clean()
        if self.outlet_id and self.branch_id and self.outlet.branch_id != self.branch_id:
            raise ValidationError({"outlet": "Kitchen ticket outlet belongs to a different property."})
        if self.pos_check_id and self.branch_id and self.pos_check.branch_id != self.branch_id:
            raise ValidationError({"pos_check": "Kitchen ticket check belongs to a different property."})
        if self.pos_check_id and self.outlet_id and self.pos_check.outlet_id != self.outlet_id:
            raise ValidationError({"pos_check": "Kitchen ticket check belongs to a different outlet."})
        if self.sent_by_id and self.branch_id and self.sent_by.branch_id != self.branch_id:
            raise ValidationError({"sent_by": "KOT sender belongs to a different property."})


class KitchenOrderTicketLine(BaseModel):
    """Ticket-line snapshot: later menu or draft-line changes cannot rewrite a KOT."""

    ticket = models.ForeignKey(KitchenOrderTicket, on_delete=models.PROTECT, related_name="lines")
    pos_order_line = models.OneToOneField(POSOrderLine, on_delete=models.PROTECT, related_name="kitchen_ticket_line")
    item_name_snapshot = models.CharField(max_length=180)
    quantity = models.DecimalField(max_digits=14, decimal_places=4)
    order_note = models.CharField(max_length=250, blank=True)

    class Meta(BaseModel.Meta):
        ordering = ("created_at",)

    def clean(self):
        super().clean()
        if self.quantity is not None and self.quantity <= 0:
            raise ValidationError({"quantity": "KOT quantity must be positive."})
        if self.ticket_id and self.pos_order_line_id and self.ticket.pos_check_id != self.pos_order_line.pos_check_id:
            raise ValidationError({"pos_order_line": "KOT line must belong to the ticket's POS check."})


class GuestFolio(BaseModel):
    """Unique accommodation folio for guest room and POS charges."""
    branch = models.ForeignKey("departments.Branch", on_delete=models.PROTECT, related_name="guest_folios")
    reservation = models.OneToOneField(Reservation, on_delete=models.PROTECT, related_name="folio")
    opened_by = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="opened_guest_folios")
    status = models.CharField(max_length=16, choices=[("open", "Open"), ("closed", "Closed")], default="open")

    class Meta(BaseModel.Meta):
        ordering = ("-created_at",)

    def clean(self):
        super().clean()
        if self.reservation_id and self.branch_id and self.reservation.branch_id != self.branch_id:
            raise ValidationError({"reservation": "Guest folio belongs to another hotel property."})
        if self.reservation_id and self.status == 'open' and self.reservation.status != Reservation.STATUS_CHECKED_IN:
            raise ValidationError({"reservation": "An open guest folio requires an active checked-in reservation."})
        if self.reservation_id and self.status == 'closed' and self.reservation.status != Reservation.STATUS_CHECKED_OUT:
            raise ValidationError({"reservation": "A closed guest folio requires a checked-out reservation."})


class CashierSession(BaseModel):
    """Till custody record, not a financial receipt or settlement."""
    STATUS_OPEN = "open"
    STATUS_CLOSED = "closed"
    branch = models.ForeignKey("departments.Branch", on_delete=models.PROTECT, related_name="cashier_sessions")
    outlet = models.ForeignKey("inventory.StoreLocation", on_delete=models.PROTECT, related_name="cashier_sessions")
    cashier = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="cashier_sessions")
    opened_at = models.DateTimeField()
    opening_float = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    status = models.CharField(max_length=16, choices=[(STATUS_OPEN, "Open"), (STATUS_CLOSED, "Closed")], default=STATUS_OPEN)
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="closed_cashier_sessions", null=True, blank=True)
    closing_count = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    note = models.CharField(max_length=250, blank=True)

    class Meta(BaseModel.Meta):
        ordering = ("-opened_at",)
        constraints = [
            models.UniqueConstraint(
                fields=("cashier",), condition=models.Q(status="open"),
                name="unique_open_cashier_session_per_employee",
            ),
        ]

    def clean(self):
        super().clean()
        if self.opening_float is not None and self.opening_float < 0:
            raise ValidationError({"opening_float": "Opening float cannot be negative."})
        if self.outlet_id and self.branch_id and self.outlet.branch_id != self.branch_id:
            raise ValidationError({"outlet": "Till outlet belongs to another property."})
        if self.cashier_id and self.branch_id and self.cashier.branch_id != self.branch_id:
            raise ValidationError({"cashier": "Cashier must work at the same property."})


class POSCashReceipt(models.Model):
    """Immutable native POS cash receipt; accounting approval is separate."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    pos_check = models.OneToOneField(POSCheck, on_delete=models.PROTECT, related_name="cash_receipt")
    session = models.ForeignKey(CashierSession, on_delete=models.PROTECT, related_name="cash_receipts")
    journal = models.OneToOneField("finance.LedgerJournal", on_delete=models.PROTECT)
    cashflow = models.OneToOneField("finance.CashFlow", on_delete=models.PROTECT)
    receipt_number = models.CharField(max_length=50, unique=True)
    fingerprint = models.CharField(max_length=64)
    business_date = models.DateField()
    gross = models.DecimalField(max_digits=15, decimal_places=2)
    net = models.DecimalField(max_digits=15, decimal_places=2)
    tax = models.DecimalField(max_digits=15, decimal_places=2)
    tendered = models.DecimalField(max_digits=15, decimal_places=2)
    change = models.DecimalField(max_digits=15, decimal_places=2)
    cogs = models.DecimalField(max_digits=18, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(gross__gt=0, net__gte=0, tax__gte=0, cogs__gte=0), name="pos_cash_receipt_positive"),
            models.CheckConstraint(condition=models.Q(gross=models.F("net") + models.F("tax")), name="pos_cash_receipt_tax_balance"),
            models.CheckConstraint(condition=models.Q(tendered=models.F("gross") + models.F("change"), change__gte=0), name="pos_cash_receipt_tender_balance"),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Posted cash receipts are immutable.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Posted cash receipts cannot be deleted; use an approved reversal.")


class POSElectronicEvidence(models.Model):
    """Externally reported payment evidence; never a receipt or posted payment."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    pos_check = models.ForeignKey(POSCheck, on_delete=models.PROTECT, related_name="electronic_evidence")
    session = models.ForeignKey(CashierSession, on_delete=models.PROTECT)
    channel = models.CharField(max_length=20, choices=[("mobile_money", "Mobile money"), ("card", "Card"), ("bank_transfer", "Bank transfer")])
    reference = models.CharField(max_length=100)
    fingerprint = models.CharField(max_length=64)
    amount = models.DecimalField(max_digits=15, decimal_places=2)
    planned_cash_amount = models.DecimalField(max_digits=15,decimal_places=2,default=0)
    business_date = models.DateField()
    status = models.CharField(max_length=16, choices=[("pending", "Pending review"), ("matched", "Statement matched"), ("rejected", "Rejected"), ("settled", "Settlement recorded")], default="pending")
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=500, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("channel", "reference"), name="pos_evidence_unique_reference"),
            models.UniqueConstraint(fields=("pos_check",), condition=models.Q(status__in=("pending", "matched")), name="pos_evidence_active_check"),
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="pos_evidence_amount_positive"),
            models.CheckConstraint(condition=models.Q(planned_cash_amount__gte=0),name="pos_evidence_cash_nonnegative"),
        ]


class POSAccountCharge(models.Model):
    """Property-scoped noncash receivable, not a payment or a tax invoice."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    pos_check = models.OneToOneField(POSCheck, on_delete=models.PROTECT, related_name="account_charge")
    session = models.ForeignKey(CashierSession, on_delete=models.PROTECT)
    journal = models.OneToOneField("finance.LedgerJournal", on_delete=models.PROTECT)
    method = models.CharField(max_length=20, choices=[("credit_sale", "Credit sale"), ("room_charge", "Charge to room"), ("event_charge", "Charge to event"), ("house_use", "House use"), ("meal_plan", "Meal plan"), ("complimentary", "Complimentary")])
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, null=True, blank=True)
    authorization = models.ForeignKey("POSSettlementAuthorization", on_delete=models.PROTECT, null=True, blank=True, related_name="charges")
    reason = models.CharField(max_length=250, blank=True)
    folio = models.ForeignKey(GuestFolio, on_delete=models.PROTECT, null=True, blank=True, related_name="pos_charges")
    reference = models.CharField(max_length=50, unique=True)
    fingerprint = models.CharField(max_length=64)
    business_date = models.DateField()
    gross = models.DecimalField(max_digits=15, decimal_places=2)
    net = models.DecimalField(max_digits=15, decimal_places=2)
    tax = models.DecimalField(max_digits=15, decimal_places=2)
    cogs = models.DecimalField(max_digits=18, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(gross__gt=0, net__gte=0, tax__gte=0, cogs__gte=0), name="pos_account_charge_positive"),
            models.CheckConstraint(condition=models.Q(gross=models.F("net")+models.F("tax")), name="pos_account_charge_tax_balance"),
            models.CheckConstraint(condition=(models.Q(method="credit_sale", folio__isnull=True, authorization__isnull=True, customer__isnull=False) | models.Q(method="room_charge", folio__isnull=False, authorization__isnull=True, customer__isnull=False) | models.Q(method__in=("event_charge","meal_plan"), folio__isnull=True, authorization__isnull=False, customer__isnull=False) | models.Q(method__in=("house_use","complimentary"), folio__isnull=True, authorization__isnull=False)), name="pos_account_charge_target"),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Posted account charges are immutable.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Use an approved reversal rather than deleting a charge.")


class POSSettlementAuthorization(models.Model):
    """Independently approved property/outlet settlement entitlement."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey("departments.Branch", on_delete=models.PROTECT)
    outlet = models.ForeignKey("inventory.StoreLocation", on_delete=models.PROTECT)
    method = models.CharField(max_length=20, choices=[("event_charge", "Charge to event"), ("house_use", "House use"), ("meal_plan", "Meal plan"), ("complimentary", "Complimentary")])
    label = models.CharField(max_length=150)
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, null=True, blank=True)
    account = models.ForeignKey("finance.LedgerAccount", on_delete=models.PROTECT)
    funding_journal = models.OneToOneField("finance.LedgerJournal", on_delete=models.PROTECT, null=True, blank=True)
    limit = models.DecimalField(max_digits=15, decimal_places=2)
    starts_on = models.DateField()
    ends_on = models.DateField()
    evidence = models.CharField(max_length=500)
    status = models.CharField(max_length=16, choices=[("draft","Draft"),("approved","Approved"),("closed","Closed")], default="draft")
    prepared_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, related_name="+")
    approved_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, related_name="+", null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(limit__gt=0, ends_on__gte=models.F("starts_on")), name="pos_auth_limit_dates"),
            models.CheckConstraint(condition=models.Q(method="meal_plan", funding_journal__isnull=False, customer__isnull=False)|models.Q(method="event_charge", funding_journal__isnull=True, customer__isnull=False)|models.Q(method__in=("house_use","complimentary"), funding_journal__isnull=True), name="pos_auth_target_kind"),
        ]


class POSBillOperation(models.Model):
    """Append-only evidence for supervisor-controlled draft adjustments."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source = models.ForeignKey(POSCheck, on_delete=models.PROTECT, related_name="bill_operations")
    destination = models.ForeignKey(POSCheck, on_delete=models.PROTECT, null=True, blank=True, related_name="received_bill_operations")
    action = models.CharField(max_length=20, choices=[("split","Split"),("merge","Merge"),("transfer_table","Transfer table"),("transfer_waiter","Transfer waiter"),("cancel","Cancel draft"),("discount","Discount"),("extra_charge","Extra charge"),("remove_charge","Remove extra charge"),("set_pax","Number of Pax")])
    request_id = models.UUIDField()
    request_hash = models.CharField(max_length=64)
    reason = models.CharField(max_length=250)
    actor = models.ForeignKey("employees.Employee", on_delete=models.PROTECT)
    evidence = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [models.UniqueConstraint(fields=("source","request_id"),name="pos_bill_operation_request")]

    def save(self,*args,**kwargs):
        if not self._state.adding:
            raise ValidationError("Bill operation evidence cannot be edited.")
        return super().save(*args,**kwargs)

    def delete(self,*args,**kwargs):
        raise ValidationError("Bill operation evidence cannot be deleted.")


class KOTCancellation(models.Model):
    """Supervisor request and independent chef decision before preparation."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    line = models.ForeignKey(POSOrderLine, on_delete=models.PROTECT, related_name="kitchen_cancellations")
    request_id = models.UUIDField(unique=True)
    reason = models.CharField(max_length=250)
    requested_by = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=16, choices=[("pending","Pending"),("approved","Approved"),("rejected","Rejected")], default="pending")
    reviewed_by = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="+", null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=250, blank=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [models.UniqueConstraint(fields=("line",), condition=models.Q(status__in=("pending","approved")), name="kot_cancel_active_line")]


class POSCashReversal(models.Model):
    """One full cash refund per original receipt; preserve sale and stock evidence."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    receipt = models.OneToOneField(POSCashReceipt, on_delete=models.PROTECT, related_name="reversal")
    reference = models.CharField(max_length=50, unique=True)
    amount = models.DecimalField(max_digits=15, decimal_places=2)
    reason = models.CharField(max_length=250)
    requested_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, related_name="+")
    requested_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=16, choices=[("pending","Pending"),("approved","Approved"),("rejected","Rejected"),("paid","Paid")], default="pending")
    decision_history = models.JSONField(default=list, blank=True)
    approved_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, related_name="+", null=True, blank=True)
    journal = models.OneToOneField("finance.LedgerJournal", on_delete=models.PROTECT, null=True, blank=True)
    cashflow = models.OneToOneField("finance.CashFlow", on_delete=models.PROTECT, null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    paid_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, related_name="+", null=True, blank=True)
    payout_note = models.CharField(max_length=250, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="pos_cash_reversal_positive"),
            models.CheckConstraint(condition=models.Q(status="paid", journal__isnull=False, cashflow__isnull=False, paid_at__isnull=False, paid_by__isnull=False, approved_by__isnull=False)|(~models.Q(status="paid")&models.Q(journal__isnull=True,cashflow__isnull=True,paid_at__isnull=True,paid_by__isnull=True)),name="pos_cash_reversal_payout"),
        ]


class ReservationDeposit(models.Model):
    """Cash advance tied to exactly one reservation; never sales revenue."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(CashierSession, on_delete=models.PROTECT, related_name="reservation_deposits")
    pos_reservation = models.ForeignKey(POSReservation, on_delete=models.PROTECT, null=True, blank=True, related_name="cash_deposits")
    reservation = models.ForeignKey(Reservation, on_delete=models.PROTECT, null=True, blank=True, related_name="cash_deposits")
    journal = models.OneToOneField("finance.LedgerJournal", on_delete=models.PROTECT)
    cashflow = models.OneToOneField("finance.CashFlow", on_delete=models.PROTECT)
    liability_account = models.ForeignKey("finance.LedgerAccount", on_delete=models.PROTECT)
    request_id = models.UUIDField(unique=True)
    reference = models.CharField(max_length=50, unique=True)
    amount = models.DecimalField(max_digits=15, decimal_places=2)
    note = models.CharField(max_length=250)
    business_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gt=0),name="reservation_deposit_positive"),
            models.CheckConstraint(condition=models.Q(reservation__isnull=False,pos_reservation__isnull=True)|models.Q(reservation__isnull=True,pos_reservation__isnull=False),name="reservation_deposit_one_booking"),
        ]

    def save(self,*args,**kwargs):
        if not self._state.adding:
            raise ValidationError("Deposit receipts are immutable.")
        return super().save(*args,**kwargs)

    def delete(self,*args,**kwargs):
        raise ValidationError("Deposit receipts cannot be deleted.")


class ReservationDepositAllocation(models.Model):
    """Noncash application to a matching posted POS receivable."""
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    deposit = models.ForeignKey(ReservationDeposit,on_delete=models.PROTECT,related_name="allocations")
    charge = models.ForeignKey(POSAccountCharge,on_delete=models.PROTECT,related_name="deposit_allocations")
    journal = models.OneToOneField("finance.LedgerJournal",on_delete=models.PROTECT)
    request_id = models.UUIDField(unique=True)
    amount = models.DecimalField(max_digits=15,decimal_places=2)
    note = models.CharField(max_length=250)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(amount__gt=0),name="reservation_deposit_allocation_positive")]

    def save(self,*args,**kwargs):
        if not self._state.adding:
            raise ValidationError("Deposit allocations are immutable.")
        return super().save(*args,**kwargs)

    def delete(self,*args,**kwargs):
        raise ValidationError("Deposit allocations cannot be deleted.")


class POSDayClosure(models.Model):
    """Immutable native outlet reconciliation snapshot."""
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    outlet = models.ForeignKey("inventory.StoreLocation",on_delete=models.PROTECT,related_name="pos_day_closures")
    business_date = models.DateField()
    closed_by = models.ForeignKey("accounts.User",on_delete=models.PROTECT)
    closed_at = models.DateTimeField(auto_now_add=True)
    note = models.CharField(max_length=500)
    snapshot = models.JSONField()

    class Meta:
        constraints=[models.UniqueConstraint(fields=("outlet","business_date"),name="unique_pos_outlet_day_closure")]

    def save(self,*args,**kwargs):
        if not self._state.adding:
            raise ValidationError("Business day closure is immutable.")
        return super().save(*args,**kwargs)

    def delete(self,*args,**kwargs):
        raise ValidationError("Business day closure cannot be deleted.")


class POSMenuProfile(models.Model):
    """Selling presentation only; never changes recipe ingredients or depletion."""
    recipe = models.OneToOneField("materials_control.Recipe", on_delete=models.PROTECT, related_name="pos_menu_profile", primary_key=True)
    category = models.CharField(max_length=80, blank=True)
    description = models.CharField(max_length=250, blank=True)
    hidden = models.BooleanField(default=False)
    subcategory = models.CharField(max_length=80, blank=True)
    photo_thumbnail = models.TextField(blank=True, editable=False)
    photo_revision = models.CharField(max_length=64, blank=True, editable=False)


class POSMenuChange(models.Model):
    """Retain previous/new catalogue values for each explicit operator change."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    recipe = models.ForeignKey("materials_control.Recipe", on_delete=models.PROTECT, related_name="pos_menu_changes")
    actor = models.ForeignKey("accounts.User", on_delete=models.PROTECT)
    previous = models.JSONField()
    current = models.JSONField()
    reason = models.CharField(max_length=250)
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Menu change history is immutable.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Menu change history cannot be deleted.")


# Membership and delivery operational records. Accounting is journal-backed.

class MemberVisit(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    member = models.ForeignKey('hospitality.POSMembership', on_delete=models.PROTECT, related_name='visits')
    outlet = models.ForeignKey('inventory.StoreLocation', on_delete=models.PROTECT)
    checked_in = models.DateTimeField(auto_now_add=True)
    checked_out = models.DateTimeField(null=True, blank=True)
    entered_by = models.ForeignKey('employees.Employee', on_delete=models.PROTECT, related_name='member_visits_entered')
    exited_by = models.ForeignKey('employees.Employee', on_delete=models.PROTECT, related_name='member_visits_exited', null=True, blank=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['member'], condition=models.Q(checked_out__isnull=True), name='member_one_open_visit')]


class MembershipPlan(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey('departments.Branch', on_delete=models.PROTECT)
    name = models.CharField(max_length=100)
    fee = models.DecimalField(max_digits=15, decimal_places=2)
    duration_days = models.PositiveIntegerField()
    active = models.BooleanField(default=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['branch','name'], name='member_plan_branch_name'), models.CheckConstraint(condition=models.Q(fee__gt=0,duration_days__gt=0),name='member_plan_positive')]


class MembershipInvoice(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    member = models.ForeignKey('hospitality.POSMembership', on_delete=models.PROTECT, related_name='subscription_invoices')
    plan = models.ForeignKey('hospitality.MembershipPlan', on_delete=models.PROTECT)
    plan_name = models.CharField(max_length=100)
    amount = models.DecimalField(max_digits=15, decimal_places=2)
    start = models.DateField()
    end = models.DateField()
    due = models.DateField()
    receivable = models.ForeignKey('finance.LedgerAccount', on_delete=models.PROTECT, related_name='member_receivables')
    deferred = models.ForeignKey('finance.LedgerAccount', on_delete=models.PROTECT, related_name='member_deferred_fees')
    journal = models.OneToOneField('finance.LedgerJournal', on_delete=models.PROTECT, related_name='membership_invoice')
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0,end__gte=models.F('start')),name='member_invoice_valid'), models.UniqueConstraint(fields=['member','start'],name='member_invoice_start_unique')]


class MembershipReceipt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice = models.ForeignKey('hospitality.MembershipInvoice', on_delete=models.PROTECT, related_name='receipts')
    branch = models.ForeignKey('departments.Branch', on_delete=models.PROTECT)
    reference = models.CharField(max_length=100)
    amount = models.DecimalField(max_digits=15, decimal_places=2)
    method = models.CharField(max_length=20)
    journal = models.OneToOneField('finance.LedgerJournal', on_delete=models.PROTECT, related_name='membership_receipt')
    class Meta:
        constraints = [models.UniqueConstraint(fields=['branch','reference'],name='member_receipt_ref_unique'), models.CheckConstraint(condition=models.Q(amount__gt=0),name='member_receipt_positive')]


class DeliveryClient(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey('departments.Branch', on_delete=models.PROTECT)
    name = models.CharField(max_length=180)
    phone = models.CharField(max_length=30)
    address = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['branch','phone'],name='delivery_client_branch_phone')]


class DeliveryOrder(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    pos_check = models.OneToOneField('hospitality.POSCheck', on_delete=models.PROTECT, related_name='delivery_order')
    client = models.ForeignKey('hospitality.DeliveryClient', on_delete=models.PROTECT)
    address = models.CharField(max_length=500)
    status = models.CharField(max_length=20, default='pending')
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey('employees.Employee', on_delete=models.PROTECT, related_name='delivery_orders_created')
    driver = models.CharField(max_length=100, blank=True)
    dispatched_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    updated_by = models.ForeignKey('employees.Employee', on_delete=models.PROTECT, related_name='delivery_orders_updated')
    dispatched_by = models.ForeignKey('employees.Employee', on_delete=models.PROTECT, related_name='delivery_orders_dispatched', null=True, blank=True)
    delivered_by = models.ForeignKey('employees.Employee', on_delete=models.PROTECT, related_name='delivery_orders_delivered', null=True, blank=True)
    cancelled_by = models.ForeignKey('employees.Employee', on_delete=models.PROTECT, related_name='delivery_orders_cancelled', null=True, blank=True)
    note = models.CharField(max_length=250, blank=True)
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(status__in=['pending','dispatched','delivered','cancelled']),name='delivery_order_valid_status')]



class RoomRatePlan(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    room_type = models.ForeignKey('hospitality.RoomType', on_delete=models.PROTECT)
    name = models.CharField(max_length=100)
    gross = models.DecimalField(max_digits=15, decimal_places=2)
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2)
    valid_from = models.DateField()
    valid_to = models.DateField()
    active = models.BooleanField(default=True)
    created_by = models.ForeignKey('employees.Employee', on_delete=models.PROTECT, related_name='room_rates_created')
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(gross__gt=0,tax_rate__gte=0,tax_rate__lte=100,valid_to__gte=models.F('valid_from')),name='pms_rate_valid')]


class StayRateAgreement(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reservation = models.OneToOneField('hospitality.Reservation', on_delete=models.PROTECT, related_name='rate_agreement')
    plan = models.ForeignKey('hospitality.RoomRatePlan', on_delete=models.PROTECT)
    plan_name = models.CharField(max_length=100)
    gross = models.DecimalField(max_digits=15, decimal_places=2)
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2)
    evidence = models.CharField(max_length=250)
    agreed_by = models.ForeignKey('employees.Employee', on_delete=models.PROTECT, related_name='stay_rates_agreed')
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(gross__gt=0,tax_rate__gte=0,tax_rate__lte=100),name='pms_agreement_valid')]


class AccommodationNight(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    folio = models.ForeignKey('hospitality.GuestFolio', on_delete=models.PROTECT, related_name='accommodation_nights')
    agreement = models.ForeignKey('hospitality.StayRateAgreement', on_delete=models.PROTECT)
    night = models.DateField()
    gross = models.DecimalField(max_digits=15, decimal_places=2)
    net = models.DecimalField(max_digits=15, decimal_places=2)
    tax = models.DecimalField(max_digits=15, decimal_places=2)
    journal = models.OneToOneField('finance.LedgerJournal', on_delete=models.PROTECT, related_name='accommodation_night')
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['folio','night'],name='pms_one_charge_per_night'), models.CheckConstraint(condition=models.Q(gross__gt=0,net__gte=0,tax__gte=0,gross=models.F('net')+models.F('tax')),name='pms_night_balanced')]


class FolioSettlement(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    folio = models.ForeignKey('hospitality.GuestFolio', on_delete=models.PROTECT, related_name='settlements')
    night = models.ForeignKey('hospitality.AccommodationNight', on_delete=models.PROTECT, related_name='settlements', null=True, blank=True)
    charge = models.ForeignKey('hospitality.POSAccountCharge', on_delete=models.PROTECT, related_name='folio_settlements', null=True, blank=True)
    deposit = models.ForeignKey('hospitality.ReservationDeposit', on_delete=models.PROTECT, related_name='folio_settlements', null=True, blank=True)
    journal = models.OneToOneField('finance.LedgerJournal', on_delete=models.PROTECT)
    receivable = models.ForeignKey('finance.LedgerAccount', on_delete=models.PROTECT, related_name='folio_settlement_receivables')
    debit_account = models.ForeignKey('finance.LedgerAccount', on_delete=models.PROTECT, related_name='folio_settlement_debits')
    amount = models.DecimalField(max_digits=15, decimal_places=2)
    reference = models.CharField(max_length=100)
    branch = models.ForeignKey('departments.Branch', on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0),name='pms_settlement_positive'), models.CheckConstraint(condition=models.Q(night__isnull=False,charge__isnull=True)|models.Q(night__isnull=True,charge__isnull=False),name='pms_settlement_one_charge'), models.UniqueConstraint(fields=['branch','reference'],condition=models.Q(deposit__isnull=True),name='pms_unique_external_payment')]

    def save(self,*args,**kwargs):
        if not self._state.adding:raise ValidationError('Finalized source records are immutable.')
        return super().save(*args,**kwargs)

    def delete(self,*args,**kwargs):
        raise ValidationError('Use a controlled correction workflow; deletion is prohibited.')


class GuestCheckout(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    folio = models.OneToOneField('hospitality.GuestFolio', on_delete=models.PROTECT, related_name='checkout_record')
    closed_by = models.ForeignKey('employees.Employee', on_delete=models.PROTECT, related_name='guest_checkouts')
    closed_at = models.DateTimeField(auto_now_add=True)
    room_number = models.CharField(max_length=20)
    note = models.CharField(max_length=250)
    snapshot = models.JSONField(default=dict)

    def save(self,*args,**kwargs):
        if not self._state.adding:raise ValidationError('Finalized source records are immutable.')
        return super().save(*args,**kwargs)

    def delete(self,*args,**kwargs):
        raise ValidationError('Use a controlled correction workflow; deletion is prohibited.')


class HotelNightAudit(models.Model):
    """Immutable reviewed cutoff for native hotel operations and internal GL."""
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    branch = models.ForeignKey('departments.Branch',on_delete=models.PROTECT)
    business_date = models.DateField()
    prepared_by = models.ForeignKey('accounts.User',on_delete=models.PROTECT,related_name='+')
    closed_by = models.ForeignKey('accounts.User',on_delete=models.PROTECT,related_name='+',null=True,blank=True)
    prepared_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True,blank=True)
    evidence = models.CharField(max_length=500)
    review_note = models.CharField(max_length=500,blank=True)
    fingerprint = models.CharField(max_length=64)
    snapshot = models.JSONField()
    status = models.CharField(max_length=12,default='submitted',choices=[('submitted','Submitted'),('closed','Closed'),('rejected','Rejected')])

    class Meta:
        constraints=[models.UniqueConstraint(fields=['branch','business_date'],condition=models.Q(status__in=('submitted','closed')),name='hotel_one_active_night_audit')]


class POSElectronicReceipt(models.Model):
    """Immutable statement-matched sale; provider clearing is not till cash."""
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    pos_check = models.OneToOneField('hospitality.POSCheck',on_delete=models.PROTECT,related_name='electronic_receipt')
    evidence = models.OneToOneField('hospitality.POSElectronicEvidence',on_delete=models.PROTECT,related_name='receipt')
    session = models.ForeignKey('hospitality.CashierSession',on_delete=models.PROTECT,related_name='electronic_receipts')
    journal = models.OneToOneField('finance.LedgerJournal',on_delete=models.PROTECT)
    clearing_account = models.ForeignKey('finance.LedgerAccount',on_delete=models.PROTECT)
    cash_amount = models.DecimalField(max_digits=15,decimal_places=2,default=0)
    cash_account = models.ForeignKey('finance.LedgerAccount',on_delete=models.PROTECT,null=True,blank=True,related_name='mixed_pos_cash_receipts')
    cashflow = models.OneToOneField('finance.CashFlow',on_delete=models.PROTECT,null=True,blank=True,related_name='mixed_pos_receipt')
    receipt_number = models.CharField(max_length=50,unique=True)
    business_date = models.DateField()
    gross = models.DecimalField(max_digits=15,decimal_places=2)
    net = models.DecimalField(max_digits=15,decimal_places=2)
    tax = models.DecimalField(max_digits=15,decimal_places=2)
    cogs = models.DecimalField(max_digits=18,decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(gross__gt=0,net__gte=0,tax__gte=0,cogs__gte=0),name='pos_electronic_receipt_positive'), models.CheckConstraint(condition=models.Q(gross=models.F('net')+models.F('tax')),name='pos_electronic_tax_balance'), models.CheckConstraint(condition=models.Q(cash_amount__gte=0,cash_amount__lt=models.F('gross')),name='pos_electronic_cash_range'), models.CheckConstraint(condition=models.Q(cash_amount=0,cash_account__isnull=True,cashflow__isnull=True)|models.Q(cash_amount__gt=0,cash_account__isnull=False,cashflow__isnull=False),name='pos_electronic_cash_links')]

    def save(self,*args,**kwargs):
        if not self._state.adding:raise ValidationError('Electronic receipt is immutable.')
        return super().save(*args,**kwargs)

    def delete(self,*args,**kwargs):
        raise ValidationError('Electronic receipt cannot be deleted.')


class POSCashLineSnapshot(models.Model):
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    receipt = models.ForeignKey('hospitality.POSCashReceipt',on_delete=models.PROTECT,related_name='line_snapshots')
    line = models.OneToOneField('hospitality.POSOrderLine',on_delete=models.PROTECT)
    name = models.CharField(max_length=180)
    quantity = models.DecimalField(max_digits=14,decimal_places=4)
    gross = models.DecimalField(max_digits=17,decimal_places=2)
    tax = models.DecimalField(max_digits=17,decimal_places=2)
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(quantity__gt=0,gross__gt=0,tax__gte=0,tax__lte=models.F('gross')),name='pos_cash_line_snapshot_valid')]
    def save(self,*args,**kwargs):
        if not self._state.adding:raise ValidationError('Original sale line evidence is immutable.')
        return super().save(*args,**kwargs)
    def delete(self,*args,**kwargs):
        raise ValidationError('Original sale line evidence cannot be deleted.')


class POSItemReturn(models.Model):
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    snapshot = models.ForeignKey('hospitality.POSCashLineSnapshot',on_delete=models.PROTECT,related_name='returns')
    reference = models.CharField(max_length=50,unique=True)
    disposition = models.CharField(max_length=20,choices=[('consumed','Consumed'),('damaged','Damaged / discarded'),('not_recovered','Not recovered')])
    reason = models.CharField(max_length=250)
    status = models.CharField(max_length=16,default='pending',choices=[('pending','Pending'),('approved','Approved'),('rejected','Rejected'),('paid','Paid')])
    requested_by = models.ForeignKey('accounts.User',on_delete=models.PROTECT,related_name='+')
    requested_at = models.DateTimeField(auto_now_add=True)
    approved_by = models.ForeignKey('accounts.User',on_delete=models.PROTECT,related_name='+',null=True,blank=True)
    decision_history = models.JSONField(default=list,blank=True)
    journal = models.OneToOneField('finance.LedgerJournal',on_delete=models.PROTECT,null=True,blank=True)
    cashflow = models.OneToOneField('finance.CashFlow',on_delete=models.PROTECT,null=True,blank=True)
    paid_by = models.ForeignKey('accounts.User',on_delete=models.PROTECT,related_name='+',null=True,blank=True)
    paid_at = models.DateTimeField(null=True,blank=True)
    payout_note = models.CharField(max_length=250,blank=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['snapshot'],condition=models.Q(status__in=('pending','approved','paid')),name='pos_one_active_item_return'), models.CheckConstraint(condition=models.Q(status='paid',journal__isnull=False,cashflow__isnull=False,paid_by__isnull=False,paid_at__isnull=False,approved_by__isnull=False)|(~models.Q(status='paid')&models.Q(journal__isnull=True,cashflow__isnull=True,paid_by__isnull=True,paid_at__isnull=True)),name='pos_item_return_payout_valid')]


class ElectronicClearingPayout(models.Model):
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    branch = models.ForeignKey('departments.Branch',on_delete=models.PROTECT)
    channel = models.CharField(max_length=20,choices=[('mobile_money','Mobile money'),('card','Card'),('bank_transfer','Bank transfer')])
    reference = models.CharField(max_length=100)
    business_date = models.DateField()
    clearing_account = models.ForeignKey('finance.LedgerAccount',on_delete=models.PROTECT,related_name='electronic_payout_clearing')
    bank_account = models.ForeignKey('finance.LedgerAccount',on_delete=models.PROTECT,related_name='electronic_payout_bank')
    fee_account = models.ForeignKey('finance.LedgerAccount',on_delete=models.PROTECT,related_name='electronic_payout_fees',null=True,blank=True)
    gross = models.DecimalField(max_digits=18,decimal_places=2)
    bank_amount = models.DecimalField(max_digits=18,decimal_places=2)
    fee = models.DecimalField(max_digits=18,decimal_places=2)
    evidence = models.CharField(max_length=500)
    journal = models.OneToOneField('finance.LedgerJournal',on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['branch','reference'],name='pos_payout_unique_reference'), models.CheckConstraint(condition=models.Q(gross__gt=0,bank_amount__gt=0,fee__gte=0,gross=models.F('bank_amount')+models.F('fee')),name='pos_payout_amount_balance'), models.CheckConstraint(condition=models.Q(fee=0,fee_account__isnull=True)|models.Q(fee__gt=0,fee_account__isnull=False),name='pos_payout_fee_account')]
    def save(self,*args,**kwargs):
        if not self._state.adding:raise ValidationError('Clearing evidence is immutable.')
        return super().save(*args,**kwargs)
    def delete(self,*args,**kwargs):
        raise ValidationError('Clearing evidence cannot be deleted.')


class ElectronicClearingAllocation(models.Model):
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    payout = models.ForeignKey('hospitality.ElectronicClearingPayout',on_delete=models.PROTECT,related_name='allocations')
    receipt = models.OneToOneField('hospitality.POSElectronicReceipt',on_delete=models.PROTECT,related_name='clearing_allocation')
    amount = models.DecimalField(max_digits=18,decimal_places=2)
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0),name='pos_payout_allocation_positive')]
    def save(self,*args,**kwargs):
        if not self._state.adding:raise ValidationError('Clearing evidence is immutable.')
        return super().save(*args,**kwargs)
    def delete(self,*args,**kwargs):
        raise ValidationError('Clearing evidence cannot be deleted.')


class POSProviderAttempt(models.Model):
    """Persisted before outbound collection."""
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    evidence = models.OneToOneField('hospitality.POSElectronicEvidence',on_delete=models.PROTECT,related_name='provider_attempt')
    provider = models.CharField(max_length=20,default='mtn_momo')
    merchant_fingerprint = models.CharField(max_length=64)
    payer_digest = models.CharField(max_length=64)
    payer_hint = models.CharField(max_length=4)
    status = models.CharField(max_length=16,default='unknown',choices=[('unknown','Unknown'),('pending','Pending'),('successful','Successful'),('failed','Failed'),('mismatch','Mismatch')])
    financial_reference = models.CharField(max_length=100,null=True,blank=True,unique=True)
    last_checked_at = models.DateTimeField(null=True,blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class HousekeepingTask(models.Model):
    """Property-scoped cleaning task; occupancy remains owned by Front Office."""
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    room = models.ForeignKey('hospitality.Room',on_delete=models.PROTECT,related_name='cleaning_tasks')
    kind = models.CharField(max_length=16,choices=[('turnover','Turnover'),('stayover','Stayover')])
    priority = models.CharField(max_length=12,default='normal',choices=[('normal','Normal'),('urgent','Urgent')])
    status = models.CharField(max_length=24,default='unassigned',choices=[('unassigned','Unassigned'),('assigned','Assigned'),('in_progress','In progress'),('awaiting_inspection','Awaiting inspection'),('inspected','Inspected'),('cancelled','Cancelled')])
    assigned_to = models.ForeignKey('employees.Employee',on_delete=models.PROTECT,null=True,blank=True,related_name='cleaning_tasks')
    created_by = models.ForeignKey('accounts.User',on_delete=models.PROTECT,related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    started_at = models.DateTimeField(null=True,blank=True)
    completed_at = models.DateTimeField(null=True,blank=True)
    inspected_at = models.DateTimeField(null=True,blank=True)
    inspected_by = models.ForeignKey('accounts.User',on_delete=models.PROTECT,null=True,blank=True,related_name='+')
    history = models.JSONField(default=list)
    rework_count = models.PositiveIntegerField(default=0)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['room'],condition=models.Q(status__in=('unassigned','assigned','in_progress','awaiting_inspection')),name='housekeeping_one_active_room_task'), models.CheckConstraint(condition=models.Q(status__in=('unassigned','cancelled'))|models.Q(assigned_to__isnull=False),name='housekeeping_assignment_required')]


class MaintenanceWorkOrder(models.Model):
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    branch = models.ForeignKey('departments.Branch',on_delete=models.PROTECT)
    created_by = models.ForeignKey('accounts.User',on_delete=models.PROTECT,related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    history = models.JSONField(default=list)
    status = models.CharField(max_length=24)
    room = models.ForeignKey('hospitality.Room',on_delete=models.PROTECT,null=True,blank=True)
    asset = models.ForeignKey('finance.FixedAsset',on_delete=models.PROTECT,null=True,blank=True)
    location = models.CharField(max_length=150)
    category = models.CharField(max_length=30)
    description = models.CharField(max_length=500)
    priority = models.CharField(max_length=12)
    due_date = models.DateField()
    preventive = models.BooleanField(default=False)
    recurrence_days = models.PositiveSmallIntegerField(default=0)
    previous_order = models.OneToOneField('self', on_delete=models.PROTECT, null=True, blank=True, related_name='next_order')
    technician = models.CharField(max_length=120,blank=True)
    repair_cost = models.DecimalField(max_digits=18,decimal_places=2,default=0)
    cost_reference = models.CharField(max_length=120,blank=True)
    completed_by = models.ForeignKey('accounts.User',on_delete=models.PROTECT,related_name='+',null=True,blank=True)
    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(repair_cost__gte=0),name='hotel_maintenance_cost_nonnegative'), models.CheckConstraint(condition=models.Q(recurrence_days=0)|models.Q(preventive=True,priority__in=('normal','urgent'),recurrence_days__gte=1,recurrence_days__lte=365),name='hotel_maintenance_recurrence_valid')]


class LaundryBatch(models.Model):
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    branch = models.ForeignKey('departments.Branch',on_delete=models.PROTECT)
    created_by = models.ForeignKey('accounts.User',on_delete=models.PROTECT,related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    history = models.JSONField(default=list)
    status = models.CharField(max_length=24)
    linen_type = models.CharField(max_length=100)
    source = models.CharField(max_length=150)
    quantity = models.PositiveIntegerField()
    clean_quantity = models.PositiveIntegerField(default=0)
    damaged_quantity = models.PositiveIntegerField(default=0)
    missing_quantity = models.PositiveIntegerField(default=0)
    released_quantity = models.PositiveIntegerField(default=0)
    destination = models.CharField(max_length=150,blank=True)
    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(quantity__gt=0,quantity__gte=models.F('clean_quantity')+models.F('damaged_quantity')+models.F('missing_quantity'),released_quantity__lte=models.F('clean_quantity')),name='hotel_laundry_quantities_valid')]


class MinibarObservation(models.Model):
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    branch = models.ForeignKey('departments.Branch',on_delete=models.PROTECT)
    created_by = models.ForeignKey('accounts.User',on_delete=models.PROTECT,related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    history = models.JSONField(default=list)
    status = models.CharField(max_length=24)
    folio = models.ForeignKey('hospitality.GuestFolio',on_delete=models.PROTECT)
    room = models.ForeignKey('hospitality.Room',on_delete=models.PROTECT)
    recipe = models.ForeignKey('materials_control.Recipe',on_delete=models.PROTECT)
    quantity = models.DecimalField(max_digits=14,decimal_places=4)
    charge = models.ForeignKey('hospitality.POSAccountCharge',on_delete=models.PROTECT,null=True,blank=True)
    line = models.OneToOneField('hospitality.POSOrderLine',on_delete=models.PROTECT,null=True,blank=True)
    reason = models.CharField(max_length=250)
    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(quantity__gt=0),name='hotel_minibar_positive_quantity'),models.CheckConstraint(condition=models.Q(status='charged',charge__isnull=False,line__isnull=False)|(~models.Q(status='charged')&models.Q(charge__isnull=True,line__isnull=True)),name='hotel_minibar_charge_links'),models.UniqueConstraint(fields=['folio','recipe'],condition=models.Q(status='observed'),name='hotel_minibar_one_pending_item')]


class HotelFacility(models.Model):
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    branch = models.ForeignKey('departments.Branch',on_delete=models.PROTECT)
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=20)
    capacity = models.PositiveIntegerField()
    created_by = models.ForeignKey('accounts.User',on_delete=models.PROTECT,related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['branch','name'],name='hotel_facility_name_unique'),models.CheckConstraint(condition=models.Q(capacity__gt=0),name='hotel_facility_capacity_positive')]


class FacilityBooking(models.Model):
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    branch = models.ForeignKey('departments.Branch',on_delete=models.PROTECT)
    created_by = models.ForeignKey('accounts.User',on_delete=models.PROTECT,related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    history = models.JSONField(default=list)
    status = models.CharField(max_length=24)
    facility = models.ForeignKey('hospitality.HotelFacility',on_delete=models.PROTECT,related_name='bookings')
    title = models.CharField(max_length=150)
    contact_reference = models.CharField(max_length=100)
    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
    attendees = models.PositiveIntegerField()
    actual_attendees = models.PositiveIntegerField(default=0)
    quote = models.DecimalField(max_digits=18,decimal_places=2,default=0)
    service_note = models.CharField(max_length=500,blank=True)
    billing_reference = models.CharField(max_length=120,blank=True)
    customer = models.ForeignKey('customers.Customer', on_delete=models.PROTECT, null=True, blank=True)
    event_authorization = models.OneToOneField('hospitality.POSSettlementAuthorization', on_delete=models.PROTECT, null=True, blank=True)
    membership_invoice = models.ForeignKey('hospitality.MembershipInvoice', on_delete=models.PROTECT, null=True, blank=True)
    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(end_at__gt=models.F('start_at'),attendees__gt=0,quote__gte=0),name='hotel_facility_booking_valid'), models.CheckConstraint(condition=(models.Q(event_authorization__isnull=True,membership_invoice__isnull=True)|models.Q(customer__isnull=False,event_authorization__isnull=False,membership_invoice__isnull=True)|models.Q(customer__isnull=False,event_authorization__isnull=True,membership_invoice__isnull=False)),name='hotel_facility_one_billing_link')]


class LostProperty(models.Model):
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    branch = models.ForeignKey('departments.Branch',on_delete=models.PROTECT)
    created_by = models.ForeignKey('accounts.User',on_delete=models.PROTECT,related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    history = models.JSONField(default=list)
    status = models.CharField(max_length=24)
    room = models.ForeignKey('hospitality.Room',on_delete=models.PROTECT,null=True,blank=True)
    description = models.CharField(max_length=300)
    location = models.CharField(max_length=150)
    custody_location = models.CharField(max_length=150)
    found_at = models.DateTimeField()
    verified_by = models.ForeignKey('accounts.User',on_delete=models.PROTECT,related_name='+',null=True,blank=True)
    claim_reference = models.CharField(max_length=150,blank=True)
    retain_until = models.DateField(null=True, blank=True)
    retention_policy = models.CharField(max_length=150, blank=True)
    disposal_requested_by = models.ForeignKey('accounts.User', on_delete=models.PROTECT, null=True, blank=True, related_name='+')
    disposal_approved_by = models.ForeignKey('accounts.User', on_delete=models.PROTECT, null=True, blank=True, related_name='+')
    disposal_method = models.CharField(max_length=30, blank=True)
    disposal_reference = models.CharField(max_length=150, blank=True)


class HotelSupplyEvidence(models.Model):
    """An immutable reference to an existing issue/transfer, not a stock movement."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey('departments.Branch', on_delete=models.PROTECT)
    created_by = models.ForeignKey('accounts.User', on_delete=models.PROTECT, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    consumption = models.OneToOneField('inventory.DepartmentConsumption', on_delete=models.PROTECT, null=True, blank=True)
    transfer_line = models.OneToOneField('inventory.StockTransferItem', on_delete=models.PROTECT, null=True, blank=True)
    recipe = models.ForeignKey('materials_control.Recipe', on_delete=models.PROTECT, null=True, blank=True)
    note = models.CharField(max_length=250)

    class Meta:
        constraints = [models.CheckConstraint(
            condition=(models.Q(consumption__isnull=False, transfer_line__isnull=True, recipe__isnull=True)
                       | models.Q(consumption__isnull=True, transfer_line__isnull=False, recipe__isnull=False)),
            name='hotel_supply_evidence_one_source',
        )]


class CustomerCreditReceipt(models.Model):
    """Verified bank receipt allocated to one existing customer or event POS charge."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey('departments.Branch', on_delete=models.PROTECT)
    charge = models.ForeignKey('hospitality.POSAccountCharge', on_delete=models.PROTECT, related_name='credit_receipts')
    journal = models.OneToOneField('finance.LedgerJournal', on_delete=models.PROTECT)
    bank_account = models.ForeignKey('finance.LedgerAccount', on_delete=models.PROTECT, related_name='+')
    receivable = models.ForeignKey('finance.LedgerAccount', on_delete=models.PROTECT, related_name='+')
    reference = models.CharField(max_length=100)
    amount = models.DecimalField(max_digits=15, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['branch','reference'], name='customer_credit_receipt_ref_unique'),
            models.CheckConstraint(condition=models.Q(amount__gt=0), name='customer_credit_receipt_positive'),
        ]

    def save(self,*args,**kwargs):
        if not self._state.adding:
            raise ValidationError('Receipt allocation is immutable.')
        return super().save(*args,**kwargs)

    def delete(self,*args,**kwargs):
        raise ValidationError('Use a controlled correction workflow.')


class GuestServiceRequest(models.Model):
    """Operational guest-service task, separate from folios and room condition."""
    CATEGORIES = [
        ("complaint", "Complaint"), ("concierge", "Concierge"),
        ("wake_up", "Wake-up call"), ("luggage", "Luggage assistance"),
        ("housekeeping", "Housekeeping"), ("engineering", "Engineering"),
        ("laundry", "Laundry"), ("food_beverage", "Food & beverage"),
        ("other", "Other guest request"),
    ]
    DEPARTMENTS = [
        ("front_office", "Front Office"), ("housekeeping", "Housekeeping"),
        ("engineering", "Engineering"), ("laundry", "Laundry"),
        ("food_beverage", "Food & beverage"),
    ]
    PRIORITIES = [("normal", "Normal"), ("urgent", "Urgent")]
    STATUSES = [
        ("open", "Open"), ("in_progress", "In progress"),
        ("resolved", "Resolved"), ("cancelled", "Cancelled"),
    ]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reservation = models.ForeignKey(Reservation, on_delete=models.PROTECT, related_name="guest_service_requests")
    category = models.CharField(max_length=20, choices=CATEGORIES)
    department = models.CharField(max_length=20, choices=DEPARTMENTS)
    priority = models.CharField(max_length=10, choices=PRIORITIES, default="normal")
    status = models.CharField(max_length=20, choices=STATUSES, default="open")
    subject = models.CharField(max_length=120)
    instructions = models.CharField(max_length=500, blank=True)
    luggage_pieces = models.PositiveSmallIntegerField(null=True, blank=True)
    due_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="created_guest_service_requests")
    assigned_to = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="assigned_guest_service_requests", null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    resolution = models.CharField(max_length=500, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ("due_at", "id")
        indexes = [models.Index(fields=("department", "status", "due_at"), name="guest_service_queue_idx")]


class GuestServiceEvent(models.Model):
    """Append-only evidence and duplicate-operation detection for service requests."""
    id = models.UUIDField(primary_key=True, editable=False)
    request = models.ForeignKey(GuestServiceRequest, on_delete=models.PROTECT, related_name="events")
    actor = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="guest_service_events")
    action = models.CharField(max_length=20)
    revision = models.PositiveIntegerField()
    department = models.CharField(max_length=20)
    status = models.CharField(max_length=20)
    note = models.CharField(max_length=500, blank=True)
    fingerprint = models.CharField(max_length=64)
    occurred_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("revision",)
        constraints = [models.UniqueConstraint(fields=("request", "revision"), name="unique_guest_service_revision")]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Guest service history cannot be edited.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Guest service history cannot be deleted.")


class GuestServiceHandover(models.Model):
    """Point-in-time outstanding service list acknowledged by another staff member."""
    id = models.UUIDField(primary_key=True, editable=False)
    branch = models.ForeignKey("departments.Branch", on_delete=models.PROTECT, related_name="guest_service_handovers")
    prepared_by = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="prepared_guest_service_handovers")
    prepared_at = models.DateTimeField(auto_now_add=True)
    note = models.CharField(max_length=500, blank=True)
    outstanding = models.JSONField(default=list)
    acknowledged_by = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="acknowledged_guest_service_handovers", null=True, blank=True)
    acknowledged_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-prepared_at",)
        constraints = [
            models.UniqueConstraint(fields=("branch",), condition=models.Q(acknowledged_at__isnull=True), name="one_pending_guest_handover"),
            models.CheckConstraint(condition=models.Q(acknowledged_at__isnull=True, acknowledged_by__isnull=True) | models.Q(acknowledged_at__isnull=False, acknowledged_by__isnull=False), name="guest_handover_ack_pair"),
        ]
