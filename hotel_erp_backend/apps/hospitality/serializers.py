"""Narrow operational serializers: no guest PII beyond the customer identifier."""
from rest_framework import serializers
from core.phone_validation import normalize_contact_phone

from apps.hospitality.models import (
    CashierSession, GuestFolio, KitchenOrderTicket, KitchenOrderTicketLine,
    POSCheck, POSMembership, POSOrderLine, POSReservation, POSTable,
    PropertyGuest, Reservation, Room, RoomType,
)


class RoomTypeSerializer(serializers.ModelSerializer):
    code = serializers.CharField(max_length=20, required=False, allow_blank=True, default="")
    class Meta:
        model = RoomType
        fields = ("id", "branch", "code", "name", "capacity", "is_active")
        validators = []  # Property-locked master save checks uniqueness.

    def validate_capacity(self, value):
        if not 1 <= value <= 255:
            raise serializers.ValidationError("Guest capacity must be between 1 and 255.")
        return value

    def validate_code(self, value):
        code = value.strip().upper()
        if self.instance and not code:
            raise serializers.ValidationError("An existing room type code cannot be cleared.")
        return code

    def validate_name(self, value):
        return value.strip()


class RoomSerializer(serializers.ModelSerializer):
    class Meta:
        model = Room
        fields = ("id", "branch", "room_type", "number", "floor", "status", "housekeeping_status", "is_active")


class ReservationSerializer(serializers.ModelSerializer):
    rate_plan = serializers.UUIDField(write_only=True, required=False)
    rate_evidence = serializers.CharField(write_only=True, required=False, min_length=12, max_length=250)
    expected_gross = serializers.DecimalField(write_only=True, required=False, max_digits=15, decimal_places=2)
    expected_tax_rate = serializers.DecimalField(write_only=True, required=False, max_digits=5, decimal_places=2)
    has_agreement = serializers.SerializerMethodField()
    agreed_rate = serializers.SerializerMethodField()
    folio_id = serializers.SerializerMethodField()
    guest_registered = serializers.SerializerMethodField()
    guest_name = serializers.SerializerMethodField()

    def get_guest_registered(self, instance):
        if not hasattr(instance, 'guest_registration_exists'):
            instance.guest_registration_exists = PropertyGuest.objects.filter(
                branch_id=instance.branch_id, customer_id=instance.customer_id,
            ).exists()
        return instance.guest_registration_exists

    def get_guest_name(self, instance):
        request = self.context.get('request')
        if request and not request.user.has_perm('hospitality.view_propertyguest'):
            return None
        return instance.customer.name if self.get_guest_registered(instance) else None

    def get_has_agreement(self, instance):
        return hasattr(instance, "rate_agreement")

    def get_agreed_rate(self, instance):
        agreement = getattr(instance, "rate_agreement", None)
        if agreement is None:
            return None
        # Managed seasonal contracts may have varying nightly amounts.
        # The detailed billing endpoint supplies the complete schedule.
        return None if hasattr(agreement.plan, "booking_segment") else str(agreement.gross)

    def get_folio_id(self, instance):
        request = self.context.get("request")
        if request and not request.user.has_perm("hospitality.view_guestfolio"):
            return None
        folio = getattr(instance, "folio", None)
        return str(folio.pk) if folio else None

    class Meta:
        model = Reservation
        fields = (
            "id", "reference", "branch", "customer", "room",
            "arrival_date", "departure_date", "adults", "children", "status", "checked_in_at", "notes",
            "created_at", "rate_plan", "rate_evidence", "expected_gross", "expected_tax_rate",
            "has_agreement", "agreed_rate", "folio_id", "guest_registered", "guest_name",
        )
        read_only_fields = ("id", "status", "checked_in_at", "created_at")

    def validate(self, attrs):
        rate_fields = {"rate_plan", "rate_evidence", "expected_gross", "expected_tax_rate"}
        if rate_fields.intersection(attrs):
            if self.instance is not None or not rate_fields.issubset(attrs):
                raise serializers.ValidationError("Select a complete approved rate and agreement evidence when creating a reservation.")
        branch = attrs.get("branch", getattr(self.instance, "branch", None))
        room = attrs.get("room", getattr(self.instance, "room", None))
        if room and branch and room.branch_id != branch.pk:
            raise serializers.ValidationError({"room": "Room belongs to another property."})
        if room and not room.is_active:
            raise serializers.ValidationError({"room": "Room is inactive."})
        if room and room.status == Room.STATUS_OUT_OF_ORDER:
            raise serializers.ValidationError({"room": "Out-of-order rooms cannot be reserved."})
        return attrs


class POSCheckSerializer(serializers.ModelSerializer):
    pax = serializers.IntegerField(min_value=1,max_value=255,allow_null=True,required=False)

    class Meta:
        model = POSCheck
        fields = (
            "id", "reference", "branch", "outlet", "table", "membership", "pos_reservation", "reservation",
            "table_reference", "status", "opened_by", "assigned_waiter", "notes", "created_at", "extra_charge",
            "room_service_delivered_at", "room_service_delivered_by", "room_service_delivery_note", "pax", "footer_snapshot", "bill_requested_at", "table_cleared_at",
        )
        read_only_fields = ("id", "status", "opened_by", "assigned_waiter", "created_at", "extra_charge", "room_service_delivered_at", "room_service_delivered_by", "room_service_delivery_note", "footer_snapshot", "bill_requested_at", "table_cleared_at")


class PropertyGuestSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="customer_id", read_only=True)
    name = serializers.CharField(source="customer.name", read_only=True)
    phone = serializers.CharField(source="customer.phone", read_only=True)
    email = serializers.EmailField(source="customer.email", read_only=True)

    class Meta:
        model = PropertyGuest
        fields = ("id", "name", "phone", "email", "nationality")


class POSOrderLineSerializer(serializers.ModelSerializer):
    cancellation=serializers.SerializerMethodField()

    def get_cancellation(self,obj):
        from apps.hospitality.kot_cancellation import latest_cancellation
        return latest_cancellation(obj)

    class Meta:
        model = POSOrderLine
        fields = (
            "id", "pos_check", "recipe", "client_reference", "item_name_snapshot", "quantity", "unit_price_snapshot", "line_total", "discount_amount",
            "order_note", "kitchen_ticket", "voided_at", "void_reason", "created_at", "cancellation",
        )
        read_only_fields = fields


class POSTableSerializer(serializers.ModelSerializer):
    code = serializers.CharField(max_length=30, required=False, allow_blank=True, default="")

    def validate_code(self, value):
        code = value.strip().upper()
        if self.instance and not code:
            raise serializers.ValidationError("An existing table code cannot be cleared.")
        return code
    class Meta:
        model = POSTable
        validators = []  # Property-locked master save checks uniqueness.
        fields = ("id", "branch", "outlet", "code", "name", "seats", "is_active", "sort_order", "created_at")
        read_only_fields = ("id", "created_at")


class POSMembershipSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="customer.name", read_only=True)
    phone = serializers.CharField(source="customer.phone", read_only=True)
    email = serializers.EmailField(source="customer.email", read_only=True)

    class Meta:
        model = POSMembership
        fields = (
            "id", "branch", "customer", "name", "phone", "email", "membership_number",
            "is_active", "notes", "created_at",
        )
        read_only_fields = fields


class POSReservationSerializer(serializers.ModelSerializer):
    def validate_guest_phone(self, value):
        return normalize_contact_phone(value)

    table_code = serializers.CharField(source="table.code", read_only=True)
    membership_number = serializers.CharField(source="membership.membership_number", read_only=True)

    class Meta:
        model = POSReservation
        fields = (
            "id", "branch", "outlet", "table", "table_code", "membership", "membership_number",
            "reference", "guest_name", "guest_phone", "booked_for", "party_size", "status", "notes",
            "created_by_employee", "created_at",
        )
        read_only_fields = ("id", "created_by_employee", "created_at")


class KitchenOrderTicketLineSerializer(serializers.ModelSerializer):
    voided_at = serializers.DateTimeField(source="pos_order_line.voided_at", read_only=True)
    cancellation=serializers.SerializerMethodField()

    def get_cancellation(self,obj):
        from apps.hospitality.kot_cancellation import latest_cancellation
        return latest_cancellation(obj.pos_order_line)

    class Meta:
        model = KitchenOrderTicketLine
        fields = ("id", "pos_order_line", "item_name_snapshot", "quantity", "order_note", "voided_at", "cancellation")
        read_only_fields = fields


class KitchenOrderTicketSerializer(serializers.ModelSerializer):
    outlet_name = serializers.CharField(source="outlet.name", read_only=True)
    lines = KitchenOrderTicketLineSerializer(many=True, read_only=True)
    check_reference = serializers.CharField(source="pos_check.reference", read_only=True)
    table_reference = serializers.SerializerMethodField()
    sent_by_name = serializers.SerializerMethodField()

    class Meta:
        model = KitchenOrderTicket
        fields = (
            "id", "ticket_number", "sequence", "branch", "outlet", "outlet_name", "pos_check", "check_reference",
            "table_reference", "status", "sent_by", "sent_by_name", "status_changed_by",
            "seen_at", "processing_at", "ready_at", "created_at", "lines",
        )
        read_only_fields = fields

    def get_table_reference(self, obj):
        return obj.pos_check.table.code if obj.pos_check.table_id else obj.pos_check.table_reference

    def get_sent_by_name(self, obj):
        user = getattr(obj.sent_by, "user", None)
        return user.get_full_name().strip() or user.username if user else ""


class GuestFolioSerializer(serializers.ModelSerializer):
    balance = serializers.SerializerMethodField()
    native_pos_charges = serializers.SerializerMethodField()

    class Meta:
        model = GuestFolio
        fields = ("id", "branch", "reservation", "status", "opened_by", "created_at", "balance", "native_pos_charges")
        read_only_fields = fields

    def get_balance(self, obj):
        # Posting journal is not yet available. Zero must not be presented
        # as a settled guest balance: it is an uninitialized ledger.
        return None

    def get_native_pos_charges(self, obj):
        from django.db.models import Sum
        from decimal import Decimal
        return format(obj.pos_charges.aggregate(total=Sum("gross"))["total"] or Decimal("0.00"), ".2f")


class CashierSessionSerializer(serializers.ModelSerializer):
    class Meta:
        model = CashierSession
        fields = (
            "id", "branch", "outlet", "cashier", "opened_at", "opening_float",
            "status", "closed_at", "closing_count", "note",
        )
        read_only_fields = fields
