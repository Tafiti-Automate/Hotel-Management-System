"""Property-scoped guest directory and immutable, staff-attested registration cards.

No document identifiers, scans, payment data, or electronic signature images are
collected. Existing reservation/check-in/folio rules remain authoritative.
"""
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q, OuterRef, Subquery
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit_logs.services import record_audit
from apps.departments.models import Branch
from .models import GuestRegistrationCard, PropertyGuest, Reservation
from .services import assigned_employee, require_property

FRONT_OFFICE_ROLES = ("Receptionist", "Reservations Agent", "Front Office Manager")
VERIFY_ROLES = ("Receptionist", "Front Office Manager")
ACTIVE_STAYS = (Reservation.STATUS_RESERVED, Reservation.STATUS_CHECKED_IN)
PAGE_SIZE = 25


def output(data, status=200):
    response = Response(data, status=status)
    response["Cache-Control"] = "no-store"
    return response


def front_office(user):
    if user.is_superuser or not user.groups.filter(name__in=FRONT_OFFICE_ROLES).exists():
        raise PermissionDenied("An assigned front office operating role is required.")
    if not user.has_perms(("hospitality.view_propertyguest", "hospitality.view_reservation")):
        raise PermissionDenied("Guest and reservation viewing permissions are required.")
    employee = assigned_employee(user)
    return require_property(user, employee.branch_id)


def role(user, *names):
    return user.groups.filter(name__in=names).exists()


def can_verify(user):
    return role(user, *VERIFY_ROLES) and user.has_perm("hospitality.change_reservation")


def guest_row(branch_id, customer_id, lock=False):
    rows = PropertyGuest.objects.filter(branch_id=branch_id, customer_id=customer_id)
    if lock:
        rows = rows.select_for_update()
    else:
        rows = rows.select_related("customer", "branch")
    guest = rows.first()
    if not guest:
        raise NotFound("Guest is not registered at this property.")
    return guest


def guest_payload(row):
    return {
        "id": str(row.customer_id), "name": row.customer.name,
        "phone": row.customer.phone, "email": row.customer.email,
        "nationality": row.nationality, "vip": row.vip,
        "preferences": row.preferences, "registered_at": row.created_at,
        "version": row.updated_at.isoformat(),
    }


def stay_payload(row):
    return {
        "id": str(row.pk), "reference": row.reference,
        "arrival_date": row.arrival_date, "departure_date": row.departure_date,
        "status": row.status, "room_number": row.room.number if row.room_id else None,
        "adults": row.adults, "children": row.children, "checked_in_at": row.checked_in_at,
        "booking_notes": row.notes,
    }


def registration_snapshot(reservation, guest):
    return {
        "property": reservation.branch.name,
        "guest_id": str(guest.customer_id), "guest_name": guest.customer.name,
        "nationality": guest.nationality, "reference": reservation.reference,
        "room_id": str(reservation.room_id or ""),
        "room_number": reservation.room.number if reservation.room_id else "",
        "arrival_date": reservation.arrival_date.isoformat(),
        "departure_date": reservation.departure_date.isoformat(),
        "adults": reservation.adults, "children": reservation.children,
    }


def card_payload(card, reservation, guest):
    if not card:
        return None
    return {
        "id": str(card.pk), "revision": card.revision,
        "identity_type": card.identity_type, "identity_label": card.get_identity_type_display(),
        "snapshot": card.snapshot, "special_requests": card.special_requests,
        "verified_at": card.verified_at, "verified_by": card.snapshot.get("verified_by", ""),
        "guest_acknowledged": True, "correction_reason": card.correction_reason,
        "matches_current_booking": all(card.snapshot.get(key) == value
                                       for key, value in registration_snapshot(reservation, guest).items()),
    }


def register_payload(user, reservation, guest, latest):
    active = reservation.status in ACTIVE_STAYS
    # Identity verification records actual arrival-related evidence only.
    on_stay = reservation.arrival_date <= timezone.localdate() < reservation.departure_date
    eligible = active and on_stay and bool(reservation.room_id)
    return {
        "reservation": stay_payload(reservation),
        "guest": { "id": str(guest.customer_id), "name": guest.customer.name, "nationality": guest.nationality },
        "latest": card_payload(latest, reservation, guest),
        "can_capture": eligible and not latest and can_verify(user),
        "can_correct": eligible and bool(latest) and can_verify(user) and role(user, "Front Office Manager"),
    }


class DirectoryQuery(serializers.Serializer):
    q = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    page = serializers.IntegerField(min_value=1, max_value=1000000, default=1)
    vip_only = serializers.BooleanField(required=False, default=False)


class GuestDirectory(APIView):
    permission_classes = (IsAuthenticated,)
    http_method_names = ("get", "head", "options")

    def get(self, request):
        staff = front_office(request.user)
        form = DirectoryQuery(data=request.query_params)
        form.is_valid(raise_exception=True)
        params = form.validated_data
        rows = PropertyGuest.objects.filter(branch_id=staff.branch_id).select_related("customer")
        q = params["q"].strip()
        if q:
            rows = rows.filter(Q(customer__name__icontains=q) | Q(customer__phone__icontains=q) |
                               Q(customer__email__icontains=q))
        if params["vip_only"]:
            rows = rows.filter(vip=True)
        paginator = Paginator(rows.order_by("customer__name", "pk"), PAGE_SIZE)
        page = paginator.get_page(params["page"])
        return output({"results": [{k: v for k, v in guest_payload(row).items()
                                     if k in ("id", "name", "phone", "email", "nationality", "vip")}
                                    for row in page.object_list],
                       "count": paginator.count, "page": page.number, "pages": paginator.num_pages})


class StrictInput(serializers.Serializer):
    def to_internal_value(self, data):
        if hasattr(data, "keys") and set(data.keys()) - set(self.fields):
            raise serializers.ValidationError({"non_field_errors": ["Unsupported fields were supplied. Use only the fields shown in this form."]})
        return super().to_internal_value(data)


class ProfileInput(StrictInput):
    expected_version = serializers.DateTimeField()
    preferences = serializers.CharField(max_length=500, allow_blank=True)
    vip = serializers.BooleanField(required=False)
    reason = serializers.CharField(min_length=8, max_length=250)


class GuestProfile(APIView):
    permission_classes = (IsAuthenticated,)
    http_method_names = ("get", "post", "head", "options")

    def get(self, request, customer_id):
        staff = front_office(request.user)
        guest = guest_row(staff.branch_id, customer_id)
        raw_page = serializers.IntegerField(min_value=1, max_value=1000000).run_validation(request.query_params.get("page", "1"))
        stays = Reservation.objects.filter(branch_id=staff.branch_id, customer_id=customer_id)
        counts = stays.aggregate(
            total=Count("pk"),
            completed=Count("pk", filter=Q(status=Reservation.STATUS_CHECKED_OUT)),
            active=Count("pk", filter=Q(status=Reservation.STATUS_CHECKED_IN)),
            upcoming=Count("pk", filter=Q(status=Reservation.STATUS_RESERVED, arrival_date__gte=timezone.localdate())),
        )
        latest = GuestRegistrationCard.objects.filter(reservation_id=OuterRef("pk")).order_by("-revision")
        paginator = Paginator(stays.select_related("room").annotate(card_revision=Subquery(latest.values("revision")[:1]))
                              .order_by("-arrival_date", "-created_at", "pk"), PAGE_SIZE)
        page = paginator.get_page(raw_page)
        return output({
            "guest": guest_payload(guest), "counts": counts,
            "stays": [{**stay_payload(row), "registration_revision": row.card_revision} for row in page.object_list],
            "page": page.number, "pages": paginator.num_pages,
            "can_edit": request.user.has_perm("hospitality.change_propertyguest"),
            "can_manage_vip": role(request.user, "Front Office Manager") and request.user.has_perm("hospitality.change_propertyguest"),
        })

    @transaction.atomic
    def post(self, request, customer_id):
        staff = front_office(request.user)
        if not request.user.has_perm("hospitality.change_propertyguest"):
            raise PermissionDenied("Guest profile change permission is required.")
        form = ProfileInput(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        guest = guest_row(staff.branch_id, customer_id, lock=True)
        if guest.updated_at != data["expected_version"]:
            raise ValidationError("Guest profile changed. Refresh before saving.")
        if "vip" in data and not role(request.user, "Front Office Manager"):
            raise PermissionDenied("Only the Front Office Manager can change VIP classification.")
        changes = []
        for field in ("preferences", "vip"):
            if field in data and getattr(guest, field) != data[field]:
                setattr(guest, field, data[field])
                changes.append(field)
        if changes:
            guest.save(update_fields=[*changes, "updated_at"])
            record_audit(action="guest_preferences_updated", entity_type="hospitality.PropertyGuest",
                         entity_id=str(guest.pk), actor=request.user,
                         metadata={"fields": changes, "reason": data["reason"], "property": str(staff.branch_id)})
        return output(guest_payload(guest))


class RegistrationInput(StrictInput):
    request_id = serializers.UUIDField()
    expected_revision = serializers.IntegerField(min_value=0, max_value=1000000)
    identity_type = serializers.ChoiceField(choices=GuestRegistrationCard.IDENTITY_TYPES)
    identity_verified = serializers.BooleanField()
    guest_acknowledged = serializers.BooleanField()
    special_requests = serializers.CharField(max_length=500, allow_blank=True, required=False, default="")
    correction_reason = serializers.CharField(max_length=250, allow_blank=True, required=False, default="")

    def validate(self, attrs):
        if not attrs["identity_verified"] or not attrs["guest_acknowledged"]:
            raise serializers.ValidationError("Staff must verify identification and confirm the guest acknowledged the registration details.")
        if attrs["expected_revision"] and len(attrs["correction_reason"]) < 8:
            raise serializers.ValidationError("An authorized registration correction requires a reason of at least 8 characters.")
        if not attrs["expected_revision"] and attrs["correction_reason"]:
            raise serializers.ValidationError("A correction reason is only applicable to a previous registration.")
        return attrs


class StayRegistration(APIView):
    permission_classes = (IsAuthenticated,)
    http_method_names = ("get", "post", "head", "options")

    @staticmethod
    def stay(branch_id, reservation_id, locked=False):
        rows = Reservation.objects.filter(branch_id=branch_id, pk=reservation_id)
        rows = rows.select_for_update() if locked else rows.select_related("room", "branch")
        reservation = rows.first()
        if not reservation:
            raise NotFound("Reservation is not available at this property.")
        return reservation

    def get(self, request, reservation_id):
        staff = front_office(request.user)
        reservation = self.stay(staff.branch_id, reservation_id)
        guest = guest_row(staff.branch_id, reservation.customer_id)
        latest = GuestRegistrationCard.objects.filter(reservation=reservation).order_by("-revision").first()
        return output(register_payload(request.user, reservation, guest, latest))

    @transaction.atomic
    def post(self, request, reservation_id):
        staff = front_office(request.user)
        if not can_verify(request.user):
            raise PermissionDenied("Only authorized reception staff and the Front Office Manager may verify identification.")
        form = RegistrationInput(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        Branch.objects.select_for_update().get(pk=staff.branch_id)
        reservation = self.stay(staff.branch_id, reservation_id, locked=True)
        guest = guest_row(staff.branch_id, reservation.customer_id, lock=True)
        latest = GuestRegistrationCard.objects.filter(reservation=reservation).order_by("-revision").first()
        same_request = GuestRegistrationCard.objects.filter(reservation=reservation, request_id=data["request_id"]).first()
        if same_request:
            if (same_request.verified_by_id != staff.pk or same_request.revision != data["expected_revision"] + 1
                    or any(getattr(same_request, key) != data[key] for key in ("identity_type", "special_requests", "correction_reason"))):
                raise ValidationError("Registration request reference was already used with different details.")
            return output(register_payload(request.user, reservation, guest, latest))
        revision = latest.revision if latest else 0
        if revision != data["expected_revision"]:
            raise ValidationError("Registration changed. Refresh before recording another version.")
        if revision and not role(request.user, "Front Office Manager"):
            raise PermissionDenied("Only the Front Office Manager can correct a verified registration.")
        if (reservation.status not in ACTIVE_STAYS or not reservation.room_id
                or not reservation.arrival_date <= timezone.localdate() < reservation.departure_date):
            raise ValidationError("Registration can only be verified for an assigned, active stay within its reserved dates.")
        snapshot = registration_snapshot(reservation, guest)
        snapshot["verified_by"] = request.user.get_full_name().strip() or request.user.username
        card = GuestRegistrationCard.objects.create(
            reservation=reservation, property_guest=guest, revision=revision + 1,
            request_id=data["request_id"], identity_type=data["identity_type"],
            special_requests=data["special_requests"], correction_reason=data["correction_reason"],
            snapshot=snapshot, verified_by=staff,
        )
        record_audit(action="guest_registration_verified" if not revision else "guest_registration_corrected",
                     entity_type="hospitality.GuestRegistrationCard", entity_id=str(card.pk), actor=request.user,
                     metadata={"reservation": str(reservation.pk), "property": str(staff.branch_id),
                               "revision": card.revision, "identity_type": card.identity_type})
        return output(register_payload(request.user, reservation, guest, card), status=201)
