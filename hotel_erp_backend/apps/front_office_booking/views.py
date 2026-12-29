"""Property-scoped group bookings and finance-approved date-sensitive tariffs."""
from collections.abc import Mapping
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256
import json
from uuid import uuid4

from django.db import IntegrityError, transaction
from django.db.models import Q, Prefetch
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit_logs.models import AuditLog
from apps.departments.models import Branch
from apps.hospitality.models import PropertyGuest, Reservation, Room, RoomType, RoomRatePlan, StayRateAgreement
from apps.hospitality.services import assigned_employee, require_property, save_reservation, transition_reservation, open_guest_folio

from .models import CorporateProfile, BookingRate, BookingRateSegment, BookingGroup, BookingMember, StayNightRate
from .pricing import split_tax
from core.phone_validation import normalize_contact_phone
from core.master_codes import allocate_master_code

BOOKERS = {"Receptionist", "Reservations Agent", "Front Office Manager"}
CHECKIN_ROLES = {"Receptionist", "Front Office Manager"}
READ_ROLES = BOOKERS | {"Financial Manager", "General Manager"}
CORPORATE_ROLES = {"Front Office Manager", "Financial Manager"}
ZERO = Decimal("0.00")


class CorporateInput(serializers.Serializer):
    code = serializers.RegexField(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,29}$", required=False, allow_blank=True, default="")
    name = serializers.CharField(max_length=160)
    contact_name = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    email = serializers.EmailField(required=False, allow_blank=True, default="")
    phone = serializers.CharField(max_length=30, required=False, allow_blank=True, default="")

    def validate_phone(self, value):
        return normalize_contact_phone(value)


class SegmentInput(serializers.Serializer):
    valid_from = serializers.DateField()
    valid_to = serializers.DateField()
    gross = serializers.DecimalField(max_digits=15, decimal_places=2, min_value=Decimal(".01"))
    tax_rate = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=ZERO, max_value=Decimal("100"))

    def validate(self, attrs):
        if attrs["valid_to"] < attrs["valid_from"]:
            raise ValidationError("Rate segment validity dates are reversed.")
        if (attrs["valid_to"] - attrs["valid_from"]).days > 730:
            raise ValidationError("One rate segment can cover at most 731 calendar nights.")
        return attrs


class RateInput(serializers.Serializer):
    code = serializers.RegexField(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,29}$", required=False, allow_blank=True, default="")
    name = serializers.CharField(max_length=100)
    room_type = serializers.UUIDField()
    corporate_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    inclusions = serializers.CharField(max_length=250, required=False, allow_blank=True, default="")
    segments = SegmentInput(many=True, allow_empty=False, max_length=24)

    def validate_segments(self, values):
        sorted_rows = sorted(values, key=lambda row: row["valid_from"])
        for left, right in zip(sorted_rows, sorted_rows[1:]):
            if left["valid_to"] >= right["valid_from"]:
                raise ValidationError("Date segments must not overlap. Both segment bounds are inclusive.")
        return sorted_rows


class PlanKey(serializers.Serializer):
    plan_id = serializers.UUIDField()


class CorporateKey(serializers.Serializer):
    corporate_id = serializers.UUIDField()


class RoomInput(serializers.Serializer):
    room_id = serializers.UUIDField()
    customer_id = serializers.UUIDField()
    rate_plan_id = serializers.UUIDField()
    adults = serializers.IntegerField(min_value=1, max_value=255)
    children = serializers.IntegerField(min_value=0, max_value=255, default=0)


class QuoteInput(serializers.Serializer):
    arrival = serializers.DateField()
    departure = serializers.DateField()
    corporate_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    rooms = RoomInput(many=True, allow_empty=False, max_length=20)

    def validate(self, attrs):
        nights = (attrs["departure"] - attrs["arrival"]).days
        if not 1 <= nights <= 90:
            raise ValidationError({"departure": "Choose a stay of between one and 90 nights."})
        room_ids = [row["room_id"] for row in attrs["rooms"]]
        if len(room_ids) != len(set(room_ids)):
            raise ValidationError({"rooms": "A room may appear only once in a group."})
        guest_ids = [row["customer_id"] for row in attrs["rooms"]]
        if len(guest_ids) != len(set(guest_ids)):
            raise ValidationError({"rooms": "Each room needs its own registered lead guest."})
        return attrs


class GroupInput(QuoteInput):
    request_id = serializers.UUIDField()
    name = serializers.CharField(max_length=150)
    evidence = serializers.CharField(min_length=12, max_length=250)
    quote_fingerprint = serializers.RegexField(r"^[a-f0-9]{64}$")


class MemberKey(serializers.Serializer):
    reservation_id = serializers.UUIDField()


class GroupKey(serializers.Serializer):
    group_id = serializers.UUIDField()


def fields(form, request):
    serializer = form(data=request.data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def scope(request):
    user = request.user
    roles = set(user.groups.values_list("name", flat=True))
    if user.is_superuser or not roles.intersection(READ_ROLES):
        raise PermissionDenied("Assigned hotel front office or finance role required.")
    employee = assigned_employee(user)
    require_property(user, employee.branch_id)
    return employee, roles


def can_book(user, roles):
    return bool(BOOKERS & roles) and user.has_perms(("hospitality.add_reservation", "hospitality.view_room", "hospitality.view_propertyguest"))


def can_check_in(user, roles):
    return bool(CHECKIN_ROLES & roles) and user.has_perms(("hospitality.change_reservation", "hospitality.add_guestfolio"))


def get(queryset, pk, label):
    row = queryset.filter(pk=pk).first()
    if not row:
        raise NotFound(f"{label} not found at your property.")
    return row


def money(amount):
    return format(amount, ".2f")


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def audit(request, employee, action, row):
    AuditLog.objects.create(actor=request.user, action=f"pms.booking.{action}",
        entity_type=f"front_office_booking.{type(row).__name__}", entity_id=str(row.pk),
        metadata={"branch_id": str(employee.branch_id), "employee_id": str(employee.pk)})


def corp_payload(row):
    return dict(id=str(row.pk), code=row.code, name=row.name, contact_name=row.contact_name,
                email=row.email, phone=row.phone, active=row.active)


def segment_payload(segment):
    plan = segment.native_plan
    return dict(id=str(plan.pk), valid_from=plan.valid_from.isoformat(), valid_to=plan.valid_to.isoformat(),
                gross=money(plan.gross), tax_rate=money(plan.tax_rate))


def rate_payload(row):
    return dict(id=str(row.pk), code=row.code, name=row.name, room_type=str(row.room_type_id),
        corporate_id=str(row.corporate_id) if row.corporate_id else None, inclusions=row.inclusions,
        active=row.active, segments=[segment_payload(segment) for segment in row.segments.all()])


def group_payload(group):
    members = []
    for member in group.members.all():
        reservation = member.reservation
        folio = getattr(reservation, "folio", None)
        members.append(dict(reservation_id=str(reservation.pk), reference=reservation.reference,
            room_id=str(reservation.room_id) if reservation.room_id else None,
            room=reservation.room.number if reservation.room_id else "Unassigned",
            booked_room=member.room_number, guest=reservation.customer.name, status=reservation.status,
            adults=reservation.adults, children=reservation.children, plan=member.plan_name,
            inclusions=member.inclusions, quote_total=money(member.quote_total),
            folio_id=str(folio.pk) if folio else None))
    return dict(id=str(group.pk), reference=group.reference, name=group.name,
        corporate_id=str(group.corporate_id) if group.corporate_id else None, corporate=group.corporate_name,
        arrival=group.arrival.isoformat(), departure=group.departure.isoformat(), total=money(group.total),
        evidence=group.evidence, members=members)


def group_query(branch):
    members = BookingMember.objects.select_related("reservation__room", "reservation__customer", "reservation__folio").order_by("reservation__reference")
    return BookingGroup.objects.filter(branch_id=branch).prefetch_related(Prefetch("members", queryset=members))


def rate_query(branch):
    return BookingRate.objects.filter(branch_id=branch).prefetch_related(Prefetch("segments",
        queryset=BookingRateSegment.objects.select_related("native_plan").order_by("native_plan__valid_from")))


def corporate_for(branch, pk):
    if pk is None:
        return None
    return get(CorporateProfile.objects.filter(branch_id=branch, active=True), pk, "Corporate profile")


def build_quote(branch, values):
    """Resolve every required room/day from stable native tariff rows; no writes."""
    corporate = corporate_for(branch, values["corporate_id"])
    arrival = values["arrival"]
    departure = values["departure"]
    today = timezone.localdate()
    if arrival < today or arrival > today + timedelta(days=730):
        raise ValidationError({"arrival": "Choose an arrival between today and 730 days from today."})
    quote_rooms = []
    booking_rows = []
    total = net_total = tax_total = ZERO
    for line in values["rooms"]:
        room = get(Room.objects.filter(branch_id=branch, is_active=True, room_type__is_active=True).select_related("room_type"),
                   line["room_id"], "Room")
        if room.room_type.branch_id != branch or room.status == Room.STATUS_OUT_OF_ORDER:
            raise ValidationError(f"Room {room.number} is unavailable.")
        if line["adults"] + line["children"] > room.room_type.capacity:
            raise ValidationError(f"Room {room.number} does not have sufficient capacity.")
        # A room marked occupied without consistent active stay evidence is not bookable.
        checked = Reservation.objects.filter(room=room, status=Reservation.STATUS_CHECKED_IN)
        if (room.status == Room.STATUS_OCCUPIED) != checked.exists():
            raise ValidationError(f"Room {room.number} has inconsistent occupancy; resolve it first.")
        if checked.filter(departure_date__lte=timezone.localdate()).exists():
            raise ValidationError(f"Room {room.number} has an unresolved overstay.")
        if Reservation.objects.filter(room=room, status__in=(Reservation.STATUS_RESERVED, Reservation.STATUS_CHECKED_IN),
                arrival_date__lt=departure, departure_date__gt=arrival).exists():
            raise ValidationError(f"Room {room.number} is already reserved for some of these dates.")
        guest = PropertyGuest.objects.filter(branch_id=branch, customer_id=line["customer_id"], customer__is_active=True).select_related("customer").first()
        if guest is None:
            raise NotFound("Registered guest not found at your property.")
        plan = get(rate_query(branch).filter(room_type_id=room.room_type_id, active=True), line["rate_plan_id"], "Active rate")
        if plan.corporate_id and (not corporate or plan.corporate_id != corporate.pk):
            raise ValidationError(f"Rate {plan.name} is restricted to its corporate contract.")
        segments = list(plan.segments.all())
        nights = []
        charges = []
        room_total = room_net = room_tax = ZERO
        for offset in range((departure - arrival).days):
            night = arrival + timedelta(days=offset)
            matches = [segment.native_plan for segment in segments if segment.native_plan.active
                and segment.native_plan.room_type_id == room.room_type_id
                and segment.native_plan.valid_from <= night <= segment.native_plan.valid_to]
            if len(matches) != 1:
                raise ValidationError(f"Rate {plan.name} must provide one active price for {night.isoformat()}.")
            native = matches[0]
            net, tax = split_tax(native.gross, native.tax_rate)
            room_total += native.gross; room_net += net; room_tax += tax
            nights.append(dict(night=night.isoformat(), gross=money(native.gross), net=money(net),
                tax=money(tax), tax_rate=money(native.tax_rate), source_plan_id=str(native.pk)))
            charges.append((native, night, net, tax))
        total += room_total; net_total += room_net; tax_total += room_tax
        quote_rooms.append(dict(room_id=str(room.pk), room=room.number, customer_id=str(guest.customer_id),
            guest=guest.customer.name, rate_plan_id=str(plan.pk), plan=plan.name, inclusions=plan.inclusions,
            adults=line["adults"], children=line["children"], total=money(room_total), net=money(room_net), tax=money(room_tax), nights=nights))
        booking_rows.append((room, guest.customer, plan, line, charges, room_total))
    quote = dict(arrival=arrival.isoformat(), departure=departure.isoformat(),
        corporate_id=str(corporate.pk) if corporate else None, corporate=corporate.name if corporate else "",
        total=money(total), net=money(net_total), tax=money(tax_total), rooms=quote_rooms)
    quote["fingerprint"] = digest([str(branch), quote])
    return quote, corporate, booking_rows


class BookingCentre(APIView):
    permission_classes = [IsAuthenticated]

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response

    def get(self, request):
        employee, roles = scope(request)
        branch = employee.branch_id
        g = PropertyGuest.objects.filter(branch_id=branch, customer__is_active=True).select_related("customer")
        if request.query_params.get("guest_q"):
            q = str(request.query_params["guest_q"]).strip()[:100]
            g = g.filter(customer__name__icontains=q)
        groups = group_query(branch)
        if request.query_params.get("group_q"):
            q = str(request.query_params["group_q"]).strip()[:100]
            groups = groups.filter(Q(name__icontains=q) | Q(reference__icontains=q) | Q(corporate_name__icontains=q))
        return Response(dict(
            branch=dict(id=str(branch), name=employee.branch.name),
            capabilities=dict(configure_rates="Financial Manager" in roles, manage_corporate=bool(CORPORATE_ROLES & roles),
                              book=can_book(request.user, roles), check_in=can_check_in(request.user, roles),
                              cancel_group="Front Office Manager" in roles and request.user.has_perm("hospitality.change_reservation")),
            room_types=[dict(id=str(r.pk), name=r.name) for r in RoomType.objects.filter(branch_id=branch, is_active=True).order_by("name")],
            rooms=[dict(id=str(r.pk), number=r.number, room_type=str(r.room_type_id), capacity=r.room_type.capacity,
                       status=r.status) for r in Room.objects.filter(branch_id=branch, is_active=True, room_type__is_active=True)
                   .exclude(status=Room.STATUS_OUT_OF_ORDER).select_related("room_type").order_by("number")[:1000]],
            guests=[dict(id=str(r.customer_id), name=r.customer.name) for r in g.order_by("customer__name", "pk")[:500]],
            corporates=[corp_payload(r) for r in CorporateProfile.objects.filter(branch_id=branch)[:1000]],
            plans=[rate_payload(r) for r in rate_query(branch)[:1000]],
            groups=[group_payload(r) for r in groups[:100]],
        ))

    def post(self, request):
        employee, roles = scope(request)
        if not isinstance(request.data, Mapping):
            raise ValidationError("A JSON object is required.")
        action = request.data.get("action")
        if action in ("corporate", "retire-corporate"):
            if not CORPORATE_ROLES & roles:
                raise PermissionDenied("Front Office Manager or Financial Manager required.")
            v = fields(CorporateInput if action == "corporate" else CorporateKey, request)
        elif action in ("rate-plan", "retire-plan"):
            if "Financial Manager" not in roles:
                raise PermissionDenied("Financial Manager required to configure rates.")
            v = fields(RateInput if action == "rate-plan" else PlanKey, request)
        elif action in ("quote", "book-group"):
            if not can_book(request.user, roles):
                raise PermissionDenied("Authorized reservation staff required.")
            v = fields(QuoteInput if action == "quote" else GroupInput, request)
        elif action == "check-in":
            if not can_check_in(request.user, roles):
                raise PermissionDenied("Authorized front office check-in and folio permissions required.")
            v = fields(MemberKey, request)
        elif action == "cancel-group":
            if "Front Office Manager" not in roles or not request.user.has_perm("hospitality.change_reservation"):
                raise PermissionDenied("Front Office Manager with reservation change permission required.")
            v = fields(GroupKey, request)
        else:
            raise ValidationError("Unknown booking centre action.")
        try:
            with transaction.atomic():
                branch = Branch.objects.select_for_update().get(pk=employee.branch_id)
                # Every quote and mutation uses the same property lock as native
                # reservation allocation, room moves, check-in and billing.
                if action == "corporate":
                    v["code"] = v["code"].upper() or allocate_master_code(
                        CorporateProfile.objects.filter(branch=branch), name=v["name"], prefix="CORP", max_length=30,
                    )
                    row = CorporateProfile.objects.create(branch=branch, created_by=employee, **v)
                    audit(request, employee, "corporate_created", row)
                    return Response(corp_payload(row), status=201)
                if action == "retire-corporate":
                    row = get(CorporateProfile.objects.select_for_update().filter(branch=branch), v["corporate_id"], "Corporate profile")
                    if row.active:
                        row.active = False; row.save(update_fields=["active"])
                        audit(request, employee, "corporate_retired", row)
                    return Response(corp_payload(row))
                if action == "rate-plan":
                    room_type = get(RoomType.objects.filter(branch=branch, is_active=True), v["room_type"], "Room type")
                    corporate = corporate_for(branch.pk, v["corporate_id"])
                    plan = BookingRate.objects.create(branch=branch, room_type=room_type, corporate=corporate,
                        code=v["code"].upper() or allocate_master_code(
                            BookingRate.objects.filter(branch=branch), name=v["name"], prefix="RATE", max_length=30,
                        ), name=v["name"], inclusions=v["inclusions"], created_by=employee)
                    for segment in v["segments"]:
                        native = RoomRatePlan.objects.create(room_type=room_type, name=plan.name, created_by=employee, **segment)
                        BookingRateSegment.objects.create(rate=plan, native_plan=native)
                    audit(request, employee, "rate_created", plan)
                    return Response(rate_payload(rate_query(branch.pk).get(pk=plan.pk)), status=201)
                if action == "retire-plan":
                    row = get(BookingRate.objects.select_for_update().filter(branch=branch), v["plan_id"], "Rate")
                    if row.active:
                        row.active = False; row.save(update_fields=["active"])
                        audit(request, employee, "rate_retired", row)
                    return Response(rate_payload(rate_query(branch.pk).get(pk=row.pk)))
                if action == "quote":
                    quote, _, _ = build_quote(branch.pk, v)
                    return Response(quote)
                if action == "book-group":
                    return self._book(request, employee, branch, v)
                if action == "check-in":
                    member = BookingMember.objects.filter(group__branch=branch, reservation__branch=branch,
                        reservation_id=v["reservation_id"]).select_related("reservation").first()
                    if member is None:
                        raise NotFound("Group member not found at your property.")
                    reservation = member.reservation
                    new_check_in = reservation.status == Reservation.STATUS_RESERVED
                    had_folio = hasattr(reservation, "folio")
                    if new_check_in:
                        reservation = transition_reservation(request.user, reservation, "check-in")
                    elif reservation.status != Reservation.STATUS_CHECKED_IN:
                        raise ValidationError("Only reserved or checked-in group members can open folios.")
                    folio = open_guest_folio(request.user, reservation)
                    if new_check_in or not had_folio:
                        audit(request, employee, "member_check_in", member)
                    group = group_query(branch.pk).get(pk=member.group_id)
                    return Response({"group": group_payload(group), "folio_id": str(folio.pk)})
                group = get(group_query(branch.pk), v["group_id"], "Booking group")
                reservations = [m.reservation for m in group.members.all()]
                if not reservations:
                    raise ValidationError("Booking group contains no reservations.")
                if any(r.status not in (Reservation.STATUS_RESERVED, Reservation.STATUS_CANCELLED) for r in reservations):
                    raise ValidationError("Only entirely reserved groups can be cancelled together. Resolve checked-in stays individually.")
                changed = False
                for reservation in reservations:
                    if reservation.status == Reservation.STATUS_RESERVED:
                        transition_reservation(request.user, reservation, "cancel")
                        changed = True
                if changed:
                    audit(request, employee, "group_cancelled", group)
                return Response(group_payload(group_query(branch.pk).get(pk=group.pk)))
        except IntegrityError as exc:
            raise ValidationError("The booking or code conflicts with existing evidence. Refresh and check before retrying.") from exc

    def _book(self, request, employee, branch, values):
        request_digest = digest(values)
        previous = BookingGroup.objects.filter(branch=branch, request_id=values["request_id"]).first()
        if previous:
            if previous.created_by_id != employee.pk or previous.request_digest != request_digest:
                raise ValidationError("This request identifier belongs to a different confirmed booking.")
            return Response(group_payload(group_query(branch.pk).get(pk=previous.pk)))
        quote, corporate, rows = build_quote(branch.pk, values)
        if quote["fingerprint"] != values["quote_fingerprint"]:
            raise ValidationError("The price, room, guest or plan changed. Review a refreshed quote before booking.")
        group = BookingGroup.objects.create(branch=branch, corporate=corporate,
            corporate_name=corporate.name if corporate else "", name=values["name"], reference=f"GRP-{uuid4().hex.upper()}",
            arrival=values["arrival"], departure=values["departure"], total=Decimal(quote["total"]),
            evidence=values["evidence"], request_id=values["request_id"], request_digest=request_digest,
            quote_fingerprint=quote["fingerprint"], created_by=employee)
        for index, (room, customer, plan, line, charges, total) in enumerate(rows, 1):
            reservation = save_reservation(dict(branch=branch, customer=customer, room=room,
                reference=f"{group.reference}-{index:02d}", arrival_date=group.arrival,
                departure_date=group.departure, adults=line["adults"], children=line["children"],
                notes=f"Group {group.reference}: {group.name}", created_by=request.user), request.user)
            # Finance approved the dated tariff; this snapshots its exact values.
            # It creates no nights, deposits, payments, revenue or ledger postings.
            anchor = charges[0][0]
            agreement = StayRateAgreement.objects.create(reservation=reservation, plan=anchor,
                plan_name=plan.name, gross=anchor.gross, tax_rate=anchor.tax_rate,
                evidence=values["evidence"], agreed_by=employee)
            BookingMember.objects.create(group=group, reservation=reservation, rate=plan,
                room_number=room.number, plan_name=plan.name, inclusions=plan.inclusions, quote_total=total)
            StayNightRate.objects.bulk_create([
                StayNightRate(agreement=agreement, source_plan=native, night=night,
                    gross=native.gross, tax_rate=native.tax_rate, net=net, tax=tax)
                for native, night, net, tax in charges
            ])
        audit(request, employee, "group_confirmed", group)
        return Response(group_payload(group_query(branch.pk).get(pk=group.pk)), status=201)
