"""Conservative Phase 1B endpoints; no posting, settlement or check-in actions."""
from datetime import date
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from core.master_codes import allocate_master_code
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from apps.hospitality.bill_preview import build_bill_preview
from apps.hospitality.cash_settlement import cashier_for_check, receipt_payload, settle_cash
from apps.hospitality.cash_config import cash_config
from apps.hospitality.extra_charges import approved_options
from apps.hospitality.room_service import room_options, open_room_service, confirm_delivery
from apps.hospitality.pos_documents import preferences
from apps.hospitality.cash_reversal import request_reversal, record_payout, payload as reversal_payload
from apps.hospitality.deposits import deposit_options, collect, deposit_payload, own_till, booking_remaining
from apps.hospitality.kot_cancellation import request_cancellation, review_cancellation, cancellation_payload
from apps.hospitality.bill_operations import operate, operation_payload, supervisor, waiter_options
from apps.hospitality.account_charges import account_targets, charge_payload
from apps.hospitality.electronic_evidence import evidence_enabled, evidence_payload, submit_evidence
from apps.hospitality.settlement_preflight import preflight_settlement
from apps.hospitality.models import (
    CashierSession, GuestFolio, KitchenOrderTicket, POSCheck, POSMembership,
    POSCashReceipt, POSAccountCharge, POSOrderLine, POSReservation, POSTable, PropertyGuest, Reservation, Room, RoomType,
)
from apps.hospitality.serializers import (
    CashierSessionSerializer, GuestFolioSerializer, KitchenOrderTicketSerializer,
    POSCheckSerializer, POSMembershipSerializer, POSOrderLineSerializer, POSReservationSerializer,
    POSTableSerializer, PropertyGuestSerializer, ReservationSerializer, RoomSerializer, RoomTypeSerializer,
)
from apps.hospitality.services import (
    add_pos_line, assigned_employee, change_room_condition, close_cashier_session, dispatch_kitchen_order_ticket,
    move_reservation_room, open_cashier_session, open_guest_folio, register_pos_member,
    register_property_guest, require_outlet, require_property, room_availability, save_reservation,
    transition_kitchen_order_ticket, transition_reservation, void_pos_order_line,
)
from apps.materials_control.models import OutletAssignment, Recipe
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from core.permissions.roles import HotelDjangoModelPermissions
from rest_framework.throttling import UserRateThrottle


class PropertyGuestViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = (HotelDjangoModelPermissions,)
    queryset = PropertyGuest.objects.select_related('customer', 'branch')
    serializer_class = PropertyGuestSerializer
    # The API exposes Customer UUIDs, not internal registration UUIDs.
    lookup_field = 'customer_id'
    lookup_url_kwarg = 'pk'
    http_method_names = ('get', 'head', 'options')

    def get_queryset(self):
        employee = assigned_employee(self.request.user)
        rows = super().get_queryset().filter(branch_id=employee.branch_id)
        term = self.request.query_params.get('q', '').strip()
        if term:
            from django.db.models import Q
            rows = rows.filter(Q(customer__name__icontains=term) | Q(customer__phone__icontains=term))
        return rows.order_by('customer__name', 'pk')

    def list(self, request, *args, **kwargs):
        # Apply the search limit only after filtering. Detail requests must
        # retain an unsliced property-scoped queryset for object lookup.
        rows = self.filter_queryset(self.get_queryset())[:100]
        page = self.paginate_queryset(rows)
        if page is not None:
            return self.get_paginated_response(self.get_serializer(page, many=True).data)
        return Response(self.get_serializer(rows, many=True).data)


class GuestRegistrationView(APIView):
    permission_classes = (IsAuthenticated,)

    def post(self, request):
        if not request.user.has_perm('hospitality.add_propertyguest'):
            raise PermissionDenied('Guest registration permission is required.')
        from rest_framework import serializers as drf_serializers
        class Input(drf_serializers.Serializer):
            name = drf_serializers.CharField(max_length=200)
            phone = drf_serializers.CharField(max_length=30, required=False, allow_blank=True)
            email = drf_serializers.EmailField(required=False, allow_blank=True)
            nationality = drf_serializers.CharField(max_length=100, required=False, allow_blank=True)
        form = Input(data=request.data)
        form.is_valid(raise_exception=True)
        row = register_property_guest(request.user, **form.validated_data)
        return Response(PropertyGuestSerializer(row).data, status=201)


class PropertyScopedMixin:
    permission_classes = (HotelDjangoModelPermissions,)
    http_method_names = ("get", "post", "head", "options")

    def property_id(self):
        return assigned_employee(self.request.user).branch_id

    def get_queryset(self):
        return super().get_queryset().filter(branch_id=self.property_id())


class RoomMasterDataMixin:
    """Hotel room master configuration, never guest or housekeeping posting.

    Property managers can access only their assigned branch; IT administrators
    can configure properties, including when they have no Employee record.
    """

    permission_classes = (HotelDjangoModelPermissions,)
    http_method_names = ("get", "post", "patch", "head", "options")

    def _is_administrator(self):
        user = self.request.user
        return user.is_superuser or user.groups.filter(name="System Administrator").exists()

    def _require_editor(self):
        if not self._is_administrator() and not self.request.user.groups.filter(
            name="Front Office Manager"
        ).exists():
            raise PermissionDenied("Room configuration is restricted to System Administrator and Front Office Manager.")

    def _require_property(self, branch):
        if not branch or not branch.is_active:
            raise ValidationError({"branch": "Choose an active hotel property."})
        if not self._is_administrator():
            require_property(self.request.user, branch.pk)

    def get_queryset(self):
        qs = super().get_queryset()
        if self._is_administrator():
            return qs
        return qs.filter(branch_id=assigned_employee(self.request.user).branch_id)

    def _validate_and_save(self, instance, serializer):
        for key, value in serializer.validated_data.items():
            setattr(instance, key, value)
        try:
            instance.full_clean()
        except DjangoValidationError as error:
            raise ValidationError(getattr(error, "message_dict", None) or error.messages)
        instance.save()
        serializer.instance = instance


class RoomTypeViewSet(RoomMasterDataMixin, viewsets.ModelViewSet):
    queryset = RoomType.objects.select_related("branch")
    serializer_class = RoomTypeSerializer

    @transaction.atomic
    def perform_create(self, serializer):
        self._require_editor()
        branch = serializer.validated_data.get("branch")
        self._require_property(branch)
        from apps.departments.models import Branch
        Branch.objects.select_for_update().get(pk=branch.pk)
        if not serializer.validated_data.get("code"):
            serializer.validated_data["code"] = allocate_master_code(
                RoomType.objects.filter(branch=branch), name=serializer.validated_data["name"],
                prefix="ROOM", max_length=20,
            )
        self._validate_and_save(RoomType(created_by=self.request.user), serializer)

    @transaction.atomic
    def perform_update(self, serializer):
        self._require_editor()
        current = self.get_object()
        self._require_property(current.branch)
        from apps.departments.models import Branch
        Branch.objects.select_for_update().get(pk=current.branch_id)
        proposed = serializer.validated_data
        if "branch" in proposed and proposed["branch"].pk != current.branch_id:
            raise ValidationError({"branch": "An existing room type cannot move to another hotel property."})
        if "code" in proposed and proposed["code"] != current.code and current.rooms.exists():
            raise ValidationError({"code": "Room type codes in use cannot be changed."})
        if proposed.get("is_active") is False and current.is_active and current.rooms.filter(is_active=True).exists():
            raise ValidationError({"is_active": "Deactivate or reassign active rooms before disabling this type."})
        self._validate_and_save(current, serializer)


class RoomViewSet(RoomMasterDataMixin, viewsets.ModelViewSet):
    queryset = Room.objects.select_related("room_type", "branch")
    serializer_class = RoomSerializer

    @action(detail=True, methods=("post",), url_path="change-condition")
    def change_condition(self, request, pk=None):
        room = change_room_condition(
            request.user, self.get_object(), request.data.get("condition"), request.data.get("reason"),
        )
        return Response(self.get_serializer(room).data)

    def _no_operational_fields(self):
        forbidden = {"status", "housekeeping_status"} & set(self.request.data)
        if forbidden:
            raise ValidationError({
                "detail": "Occupancy and housekeeping conditions must be changed through authorized front-desk and housekeeping workflows."
            })

    @transaction.atomic
    def perform_create(self, serializer):
        self._require_editor()
        self._no_operational_fields()
        branch = serializer.validated_data.get("branch")
        self._require_property(branch)
        from apps.departments.models import Branch
        Branch.objects.select_for_update().get(pk=branch.pk)
        room_type = serializer.validated_data.get("room_type")
        if not room_type or not room_type.is_active or room_type.branch_id != branch.pk:
            raise ValidationError({"room_type": "Choose an active room type from this hotel property."})
        self._validate_and_save(Room(created_by=self.request.user), serializer)

    @transaction.atomic
    def perform_update(self, serializer):
        self._require_editor()
        self._no_operational_fields()
        current = self.get_object()
        self._require_property(current.branch)
        from apps.departments.models import Branch
        Branch.objects.select_for_update().get(pk=current.branch_id)
        proposed = serializer.validated_data
        if "branch" in proposed and proposed["branch"].pk != current.branch_id:
            raise ValidationError({"branch": "Existing rooms cannot be moved between properties."})
        room_type = proposed.get("room_type", current.room_type)
        if not room_type.is_active or room_type.branch_id != current.branch_id:
            raise ValidationError({"room_type": "Choose an active room type belonging to this property."})
        from .supporting_departments import blocked_by_maintenance
        if proposed.get('is_active') is False and blocked_by_maintenance(current):raise ValidationError('Resolve critical maintenance before deactivation.')
        from .housekeeping import has_active
        if has_active(current) and (proposed.get('is_active') is False or any(field in proposed and proposed[field]!=getattr(current,field) for field in ('number','room_type'))):
            raise ValidationError('Resolve active housekeeping assignment before changing room master data.')
        reservations = current.reservations
        if reservations.exists() and any(
            field in proposed and proposed[field] != getattr(current, field)
            for field in ("number", "room_type")
        ):
            raise ValidationError({"detail": "A room with reservation history cannot be renumbered or retyped."})
        if proposed.get("is_active") is False and current.is_active and reservations.filter(
            status__in=(Reservation.STATUS_RESERVED, Reservation.STATUS_CHECKED_IN)
        ).exists():
            raise ValidationError({"is_active": "Cancel or resolve active reservations before deactivating this room."})
        self._validate_and_save(current, serializer)


class GuestFolioViewSet(PropertyScopedMixin, viewsets.ReadOnlyModelViewSet):
    queryset = GuestFolio.objects.select_related("reservation")
    serializer_class = GuestFolioSerializer
    http_method_names = ("get", "post", "head", "options")

    @action(detail=False, methods=("post",), url_path="open")
    def open(self, request):
        reservation_id = request.data.get("reservation")
        try:
            reservation = Reservation.objects.get(
                pk=reservation_id, branch_id=self.property_id(),
            )
        except (Reservation.DoesNotExist, ValueError, TypeError):
            raise ValidationError({"reservation": "Valid reservation at your property required."})
        folio = open_guest_folio(request.user, reservation)
        return Response(self.get_serializer(folio).data, status=200)


class CashierSessionViewSet(PropertyScopedMixin, viewsets.ReadOnlyModelViewSet):
    queryset = CashierSession.objects.select_related("outlet", "cashier")
    serializer_class = CashierSessionSerializer
    http_method_names = ("get", "post", "head", "options")

    def get_queryset(self):
        employee = assigned_employee(self.request.user)
        base = super().get_queryset()
        if self.request.user.groups.filter(name="Cashier").exists():
            return base.filter(cashier=employee)
        if self.request.user.groups.filter(name__in=("Bar Supervisor", "F&B Manager")).exists():
            outlet_ids = OutletAssignment.objects.filter(
                employee=employee, is_active=True,
                outlet__is_active=True, outlet__branch_id=employee.branch_id,
            ).values_list("outlet_id", flat=True)
            return base.filter(outlet_id__in=outlet_ids)
        return base.none()

    @action(detail=False, methods=("post",), url_path="open")
    def open(self, request):
        from apps.inventory.models import StoreLocation
        try:
            outlet = StoreLocation.objects.get(pk=request.data.get("outlet"))
        except (StoreLocation.DoesNotExist, ValueError, TypeError):
            raise ValidationError({"outlet": "Valid assigned outlet required."})
        try:
            amount = Decimal(str(request.data.get("opening_float", "")))
        except (InvalidOperation, TypeError, ValueError):
            raise ValidationError({"opening_float": "Valid monetary amount required."})
        if not amount.is_finite() or amount.as_tuple().exponent < -2:
            raise ValidationError({"opening_float": "Opening float supports at most two decimals."})
        session = open_cashier_session(request.user, outlet, amount)
        return Response(self.get_serializer(session).data, status=201)

    @action(detail=True, methods=("get",), url_path="cash-summary")
    def cash_summary(self, request, pk=None):
        from apps.hospitality.till_reconciliation import till_summary
        session = self.get_object()
        employee = require_property(request.user, session.branch_id)
        require_outlet(employee, session.outlet)
        response = Response(till_summary(session))
        response["Cache-Control"] = "no-store"
        return response

    @action(detail=True, methods=("get",), url_path="deposit-options")
    def deposit_options(self,request,pk=None):
        response=Response(deposit_options(request.user,self.get_object()))
        response["Cache-Control"]="no-store"
        return response

    @action(detail=True, methods=("get",), url_path="deposits")
    def deposits(self,request,pk=None):
        session=self.get_object()
        own_till(request.user,session)
        response=Response([deposit_payload(row) for row in session.reservation_deposits.all().order_by("-created_at")[:200]])
        response["Cache-Control"]="no-store"
        return response

    @action(detail=True, methods=("post",), url_path="collect-deposit")
    def collect_deposit(self,request,pk=None):
        row,created=collect(request.user,self.get_object(),kind=request.data.get("kind"),booking_id=request.data.get("booking"),
            request_id=request.data.get("request_id"),amount=request.data.get("amount"),note=request.data.get("note"),confirmed=request.data.get("confirmed"))
        return Response(deposit_payload(row),status=201 if created else 200)

    @action(detail=True, methods=("post",), url_path="close")
    def close(self, request, pk=None):
        session = self.get_object()
        try:
            count = Decimal(str(request.data.get("closing_count", "")))
        except (InvalidOperation, ValueError, TypeError):
            raise ValidationError({"closing_count": "Valid cash count required."})
        closed = close_cashier_session(request.user, session, count, request.data.get("note", ""))
        return Response(self.get_serializer(closed).data)



class ReservationViewSet(PropertyScopedMixin, viewsets.ModelViewSet):
    queryset = Reservation.objects.select_related("room", "customer", "branch", "rate_agreement__plan__booking_segment", "folio")
    serializer_class = ReservationSerializer
    http_method_names = ("get", "post", "put", "patch", "head", "options")
    filterset_fields = ("status", "room", "arrival_date", "departure_date")

    def get_queryset(self):
        from django.db.models import Exists, OuterRef
        return super().get_queryset().annotate(guest_registration_exists=Exists(
            PropertyGuest.objects.filter(branch_id=OuterRef("branch_id"), customer_id=OuterRef("customer_id"))
        ))

    def _validate_guest(self, customer):
        if not PropertyGuest.objects.filter(customer=customer, branch_id=self.property_id()).exists():
            raise ValidationError({'customer': 'Guest must be registered at this property.'})

    @transaction.atomic
    def perform_create(self, serializer):
        values = dict(serializer.validated_data)
        self._validate_guest(values['customer'])
        plan_id = values.pop("rate_plan", None)
        evidence = values.pop("rate_evidence", None)
        gross = values.pop("expected_gross", None)
        tax = values.pop("expected_tax_rate", None)
        if plan_id is not None:
            from apps.departments.models import Branch
            from apps.hospitality.models import RoomRatePlan, StayRateAgreement
            from datetime import timedelta
            actor = self.request.user
            if actor.is_superuser or not actor.groups.filter(name__in=("Receptionist", "Reservations Agent", "Front Office Manager")).exists():
                raise PermissionDenied("Authorized reservation staff must confirm the guest's approved rate.")
            employee = require_property(actor, values["branch"].pk)
            Branch.objects.select_for_update().get(pk=employee.branch_id)
            plan = RoomRatePlan.objects.select_for_update().filter(
                pk=plan_id, active=True, booking_segment__isnull=True,
                room_type__branch_id=employee.branch_id,
                room_type_id=getattr(values.get("room"), "room_type_id", None),
                valid_from__lte=values["arrival_date"], valid_to__gte=values["departure_date"]-timedelta(days=1),
            ).first()
            if plan is None or plan.gross != gross or plan.tax_rate != tax:
                raise ValidationError("The approved rate changed or no longer covers this room and stay. Refresh rates before saving.")
            from django.utils import timezone
            if values["arrival_date"] < timezone.localdate():
                raise ValidationError("Choose today or a future arrival for a new priced reservation.")
            if not room_availability(employee.branch_id, values["arrival_date"], values["departure_date"], actor).filter(pk=values["room"].pk).exists():
                raise ValidationError("This room is not available for the selected stay. Refresh availability.")
            if values.get("adults", 1)+values.get("children", 0)>values["room"].room_type.capacity:
                raise ValidationError("Guest count exceeds the booked room capacity.")
            reservation = save_reservation(values, actor)
            StayRateAgreement.objects.create(reservation=reservation, plan=plan, plan_name=plan.name,
                gross=plan.gross, tax_rate=plan.tax_rate, evidence=evidence, agreed_by=employee)
        else:
            reservation = save_reservation(values, self.request.user)
        serializer.instance = reservation

    @action(detail=False, methods=("get",), url_path="eligible-rates")
    def eligible_rates(self, request):
        from apps.hospitality.models import RoomRatePlan
        from datetime import timedelta
        branch_id = self.property_id()
        require_property(request.user, branch_id)
        try:
            arrival = date.fromisoformat(request.query_params["arrival"])
            departure = date.fromisoformat(request.query_params["departure"])
            from uuid import UUID
            room_id = UUID(request.query_params["room"])
        except (KeyError, ValueError, TypeError):
            raise ValidationError("Select a room and valid arrival and departure dates.")
        if departure <= arrival:
            raise ValidationError("Departure must be after arrival.")
        room = Room.objects.filter(pk=room_id, branch_id=branch_id, is_active=True).first()
        if room is None:
            raise ValidationError("Select an active room at your property.")
        plans = RoomRatePlan.objects.filter(room_type_id=room.room_type_id, active=True,
            booking_segment__isnull=True, valid_from__lte=arrival, valid_to__gte=departure-timedelta(days=1)).order_by("name", "pk")
        response = Response([dict(id=str(plan.pk), name=plan.name, gross=str(plan.gross),
            tax_rate=str(plan.tax_rate), nights=(departure-arrival).days,
            total=str(plan.gross*(departure-arrival).days)) for plan in plans])
        response["Cache-Control"] = "no-store"
        return response

    def perform_update(self, serializer):
        # Property and status changes are deliberately forbidden.
        previous = self.get_object()
        if "branch" in serializer.validated_data and (
            serializer.validated_data["branch"].pk != previous.branch_id
        ):
            raise PermissionDenied("A reservation cannot be transferred between properties.")
        if "customer" in serializer.validated_data and (
            serializer.validated_data["customer"].pk != previous.customer_id
        ):
            raise ValidationError({"customer": "Guest identity cannot be changed on a booked reservation."})
        payload = {
            name: getattr(previous, name) for name in (
                "branch", "customer", "room", "reference", "arrival_date",
                "departure_date", "adults", "children", "notes",
            )
        }
        payload.update(serializer.validated_data)
        self._validate_guest(payload['customer'])
        reservation = save_reservation(payload, self.request.user, instance=previous)
        serializer.instance = reservation

    @action(detail=True, methods=("post",), url_path="check-in")
    @transaction.atomic
    def check_in(self, request, pk=None):
        reservation = transition_reservation(request.user, self.get_object(), "check-in")
        # Reception may open a folio in the same validated check-in transaction.
        # No rates, charges, receipts or postings are created automatically.
        if request.user.has_perm("hospitality.add_guestfolio"):
            open_guest_folio(request.user, reservation)
        return Response(self.get_serializer(Reservation.objects.select_related("rate_agreement__plan__booking_segment", "folio").get(pk=reservation.pk)).data)

    @action(detail=True, methods=("post",), url_path="move-room")
    def move_room(self, request, pk=None):
        reservation = move_reservation_room(
            request.user, self.get_object(), request.data.get("target_room"), request.data.get("reason"),
        )
        return Response(self.get_serializer(reservation).data)

    @action(detail=True, methods=("post",), url_path="cancel")
    def cancel(self, request, pk=None):
        reservation = transition_reservation(request.user, self.get_object(), "cancel")
        return Response(self.get_serializer(reservation).data)

    @action(detail=False, methods=("get",), url_path="availability")
    def availability(self, request):
        branch_id = self.property_id()
        try:
            arrival = date.fromisoformat(request.query_params["arrival"])
            departure = date.fromisoformat(request.query_params["departure"])
        except (ValueError, KeyError, TypeError):
            raise ValidationError({"dates": "Supply ISO arrival and departure dates (YYYY-MM-DD)."})
        rows = room_availability(branch_id, arrival, departure, request.user)
        return Response(RoomSerializer(rows, many=True).data)


class POSOutletScopedMixin(PropertyScopedMixin):
    """Limit POS operational records to active employee outlet assignments."""

    def assigned_outlet_ids(self):
        employee = assigned_employee(self.request.user)
        return OutletAssignment.objects.filter(
            employee=employee, is_active=True, outlet__is_active=True,
            outlet__branch_id=employee.branch_id,
        ).values_list("outlet_id", flat=True)


class POSTableViewSet(POSOutletScopedMixin, viewsets.ModelViewSet):
    queryset = POSTable.objects.select_related("branch", "outlet")
    serializer_class = POSTableSerializer
    http_method_names = ("get", "post", "patch", "head", "options")
    filterset_fields = ("outlet", "is_active")

    def get_queryset(self):
        return super().get_queryset().filter(outlet_id__in=self.assigned_outlet_ids())

    def _require_manager(self):
        if not self.request.user.groups.filter(name__in=("Bar Supervisor", "F&B Manager")).exists():
            raise PermissionDenied("POS table configuration is restricted to Bar Supervisor and F&B Manager.")

    def _save(self, instance, serializer):
        # On creation the unsaved instance has no related branch or outlet.
        # Do not evaluate the existing relation unless the field is omitted on update.
        branch = serializer.validated_data["branch"] if "branch" in serializer.validated_data else instance.branch
        outlet = serializer.validated_data["outlet"] if "outlet" in serializer.validated_data else instance.outlet
        employee = require_property(self.request.user, branch.pk)
        require_outlet(employee, outlet)
        from apps.departments.models import Branch
        Branch.objects.select_for_update().get(pk=branch.pk)
        if instance._state.adding and not serializer.validated_data.get("code"):
            serializer.validated_data["code"] = allocate_master_code(
                POSTable.objects.filter(outlet=outlet), name=serializer.validated_data.get("name", ""),
                prefix="TBL", max_length=30,
            )
        for field, value in serializer.validated_data.items():
            setattr(instance, field, value)
        try:
            instance.full_clean()
        except DjangoValidationError as error:
            raise ValidationError(getattr(error, "message_dict", None) or error.messages)
        instance.save()
        serializer.instance = instance

    @transaction.atomic
    def perform_create(self, serializer):
        self._require_manager()
        self._save(POSTable(created_by=self.request.user), serializer)

    @transaction.atomic
    def perform_update(self, serializer):
        self._require_manager()
        current = self.get_object()
        if "branch" in serializer.validated_data and serializer.validated_data["branch"].pk != current.branch_id:
            raise ValidationError({"branch": "Existing POS tables cannot move between properties."})
        if "outlet" in serializer.validated_data and serializer.validated_data["outlet"].pk != current.outlet_id and current.pos_checks.exists():
            raise ValidationError({"outlet": "A POS table with check history cannot move to another outlet."})
        self._save(current, serializer)

    @action(detail=False, methods=("get",), url_path="availability")
    def availability(self, request):
        rows = self.get_queryset()
        outlet = request.query_params.get("outlet")
        if outlet:
            rows = rows.filter(outlet_id=outlet)
        from django.db.models import OuterRef, Subquery
        latest=POSCheck.objects.filter(table_id=OuterRef("pk")).order_by("-created_at","-pk")
        rows=rows.annotate(last_check_id=Subquery(latest.values("pk")[:1]),
                           last_check_status=Subquery(latest.values("status")[:1]),
                           last_bill_requested=Subquery(latest.values("bill_requested_at")[:1]),
                           last_cleared=Subquery(latest.values("table_cleared_at")[:1]))
        open_checks = {
            str(row.table_id): {"id": str(row.pk), "reference": row.reference,
                                "bill_requested": bool(row.bill_requested_at), "pax": row.pax}
            for row in POSCheck.objects.filter(table__in=rows, status=POSCheck.STATUS_OPEN).only(
                "id", "table_id", "reference", "bill_requested_at", "pax")
        }
        payload = []
        for table in rows:
            value = POSTableSerializer(table).data
            value["open_check"] = open_checks.get(str(table.pk))
            value["state"] = "occupied" if value["open_check"] else "available"
            value["service_state"] = ("bill_requested" if value["open_check"]["bill_requested"] else "occupied") if value["open_check"] else "available"
            value["clear_check"] = None
            # Existing settled checks without an explicit service marker remain
            # available; never create a retrospective cleanup obligation.
            if not value["open_check"] and table.last_check_status == POSCheck.STATUS_SETTLED and table.last_bill_requested and not table.last_cleared:
                value["service_state"]="to_clear"
                value["clear_check"]=str(table.last_check_id)
            payload.append(value)
        response=Response(payload)
        response["Cache-Control"]="no-store"
        return response


class POSMembershipViewSet(PropertyScopedMixin, viewsets.ReadOnlyModelViewSet):
    queryset = POSMembership.objects.select_related("branch", "customer")
    serializer_class = POSMembershipSerializer
    http_method_names = ("get", "post", "head", "options")
    filterset_fields = ("is_active",)

    def get_queryset(self):
        rows = super().get_queryset()
        term = self.request.query_params.get("q", "").strip()
        if term:
            from django.db.models import Q
            rows = rows.filter(
                Q(membership_number__icontains=term) | Q(customer__name__icontains=term) | Q(customer__phone__icontains=term)
            )
        return rows

    @action(detail=False, methods=("post",), url_path="register")
    def register(self, request):
        if not request.user.has_perm("hospitality.add_posmembership"):
            raise PermissionDenied("POS membership registration permission is required.")
        from rest_framework import serializers as drf_serializers

        class Input(drf_serializers.Serializer):
            name = drf_serializers.CharField(max_length=200)
            phone = drf_serializers.CharField(max_length=30, required=False, allow_blank=True)
            email = drf_serializers.EmailField(required=False, allow_blank=True)
            membership_number = drf_serializers.CharField(max_length=40)
            notes = drf_serializers.CharField(max_length=250, required=False, allow_blank=True)

        form = Input(data=request.data)
        form.is_valid(raise_exception=True)
        member = register_pos_member(request.user, **form.validated_data)
        return Response(self.get_serializer(member).data, status=status.HTTP_201_CREATED)


class POSReservationViewSet(POSOutletScopedMixin, viewsets.ModelViewSet):
    queryset = POSReservation.objects.select_related("branch", "outlet", "table", "membership", "created_by_employee")
    serializer_class = POSReservationSerializer
    http_method_names = ("get", "post", "patch", "head", "options")
    filterset_fields = ("outlet", "table", "status", "booked_for")

    def get_queryset(self):
        return super().get_queryset().filter(outlet_id__in=self.assigned_outlet_ids())

    @transaction.atomic
    def perform_create(self, serializer):
        values = serializer.validated_data
        employee = require_property(self.request.user, values["branch"].pk)
        require_outlet(employee, values["outlet"])
        if values.get("status", POSReservation.STATUS_RESERVED) != POSReservation.STATUS_RESERVED:
            raise ValidationError({"status": "New POS reservations must start as reserved."})
        reservation = POSReservation(created_by_employee=employee, created_by=self.request.user, **values)
        try:
            reservation.full_clean()
        except DjangoValidationError as error:
            raise ValidationError(getattr(error, "message_dict", None) or error.messages)
        reservation.save()
        serializer.instance = reservation

    @transaction.atomic
    def perform_update(self, serializer):
        current = self.get_object()
        employee = require_property(self.request.user, current.branch_id)
        require_outlet(employee, current.outlet)
        from apps.departments.models import Branch
        Branch.objects.select_for_update().get(pk=current.branch_id)
        current=POSReservation.objects.select_for_update().get(pk=current.pk)
        if current.cash_deposits.exists():
            for field in ("outlet","membership","guest_name","guest_phone","reference"):
                if field in serializer.validated_data and serializer.validated_data[field]!=getattr(current,field):
                    raise ValidationError("Deposit-linked reservation identity cannot change.")
            if serializer.validated_data.get("status") in ("cancelled","no_show") and booking_remaining(current)>0:
                raise ValidationError("Resolve unapplied deposits before cancelling the booking.")
        if "branch" in serializer.validated_data and serializer.validated_data["branch"].pk != current.branch_id:
            raise ValidationError({"branch": "A POS reservation cannot move between properties."})
        for field, value in serializer.validated_data.items():
            setattr(current, field, value)
        try:
            current.full_clean()
        except DjangoValidationError as error:
            raise ValidationError(getattr(error, "message_dict", None) or error.messages)
        current.save()
        serializer.instance = current


class KitchenPasswordThrottle(UserRateThrottle):
    scope = "kitchen_password"


class KitchenOrderTicketViewSet(POSOutletScopedMixin, viewsets.ReadOnlyModelViewSet):
    queryset = KitchenOrderTicket.objects.select_related(
        "branch", "outlet", "pos_check__table", "sent_by__user", "status_changed_by__user",
    ).prefetch_related("lines__pos_order_line")
    serializer_class = KitchenOrderTicketSerializer
    http_method_names = ("get", "post", "head", "options")
    filterset_fields = ("outlet", "pos_check", "status")

    def get_queryset(self):
        return super().get_queryset().filter(outlet_id__in=self.assigned_outlet_ids())

    def _require_chef(self, request):
        if not request.user.groups.filter(name="Chef").exists():
            raise PermissionDenied("Chef access is required for the Kitchen Display System.")

    @action(detail=False, methods=("post",), url_path="verify-access", throttle_classes=(KitchenPasswordThrottle,))
    def verify_access(self, request):
        self._require_chef(request)
        password = str(request.data.get("password", ""))
        if not password or not request.user.check_password(password):
            raise PermissionDenied("Kitchen access could not be verified.")
        return Response({"verified": True})

    def _transition(self, request, pk, operation):
        self._require_chef(request)
        ticket = transition_kitchen_order_ticket(request.user, self.get_object(), operation)
        return Response(self.get_serializer(ticket).data)

    @action(detail=True, methods=("post",), url_path="seen")
    def seen(self, request, pk=None):
        return self._transition(request, pk, "seen")

    @action(detail=True, methods=("post",), url_path="start")
    def start(self, request, pk=None):
        return self._transition(request, pk, "start")

    @action(detail=True, methods=("post",), url_path="review-cancellation")
    def review_cancellation(self,request,pk=None):
        self._require_chef(request)
        row=review_cancellation(request.user,self.get_object(),cancellation_id=request.data.get("cancellation"),decision=request.data.get("decision"),note=request.data.get("note"))
        return Response(cancellation_payload(row))

    @action(detail=True, methods=("post",), url_path="ready")
    def ready(self, request, pk=None):
        return self._transition(request, pk, "ready")


class POSCheckViewSet(PropertyScopedMixin, viewsets.ModelViewSet):
    queryset = POSCheck.objects.select_related("branch", "outlet", "table", "membership", "pos_reservation", "reservation")
    serializer_class = POSCheckSerializer
    http_method_names = ("get", "post", "head", "options")
    filterset_fields = ("outlet", "table", "membership", "pos_reservation", "status")

    def get_queryset(self):
        employee = assigned_employee(self.request.user)
        outlet_ids = OutletAssignment.objects.filter(
            employee=employee, is_active=True, outlet__is_active=True,
            outlet__branch_id=employee.branch_id,
        ).values_list("outlet_id", flat=True)
        return super().get_queryset().filter(outlet_id__in=outlet_ids)

    @action(detail=False, methods=("get",), url_path="room-service-rooms")
    def room_service_rooms(self,request):
        response=Response(room_options(request.user,request.query_params.get("outlet")))
        response["Cache-Control"]="no-store"
        return response

    @action(detail=False, methods=("post",), url_path="open-room-service")
    def open_room_service(self,request):
        check,created=open_room_service(request.user,outlet_id=request.data.get("outlet"),
            folio_id=request.data.get("folio"),request_id=request.data.get("request_id"),note=request.data.get("note",""))
        response=Response(self.get_serializer(check).data,status=201 if created else 200)
        response["Cache-Control"]="no-store"
        return response

    @action(detail=True, methods=("post",), url_path="request-table-bill")
    def request_table_bill(self,request,pk=None):
        from apps.hospitality.table_service import record_table_service
        check=record_table_service(request.user,self.get_object(),"request_bill")
        return Response(self.get_serializer(check).data)

    @action(detail=True, methods=("post",), url_path="clear-table")
    def clear_table(self,request,pk=None):
        from apps.hospitality.table_service import record_table_service
        check=record_table_service(request.user,self.get_object(),"clear")
        return Response(self.get_serializer(check).data)

    @action(detail=True, methods=("post",), url_path="room-service-deliver")
    def room_service_deliver(self,request,pk=None):
        check=confirm_delivery(request.user,self.get_object(),request.data.get("note"))
        return Response(self.get_serializer(check).data)

    @action(detail=False, methods=("get",), url_path="document-options")
    def document_options(self,request):
        employee=assigned_employee(request.user)
        outlet=request.query_params.get("outlet","")
        assignment=OutletAssignment.objects.filter(employee=employee,is_active=True,outlet__is_active=True,
            outlet__branch_id=employee.branch_id,outlet_id=outlet).first()
        if not assignment:
            raise PermissionDenied("Assigned outlet required.")
        response=Response(preferences(assignment.outlet_id))
        response["Cache-Control"]="no-store"
        return response

    @action(detail=False, methods=('get',), url_path='menu')
    def menu(self, request):
        employee = assigned_employee(request.user)
        outlet_id = request.query_params.get('outlet', '')
        assignment = OutletAssignment.objects.filter(
            employee=employee, is_active=True, outlet__is_active=True,
            outlet__branch_id=employee.branch_id, outlet_id=outlet_id,
        ).first()
        if not assignment:
            raise PermissionDenied('Assigned outlet required to view menu.')
        recipes = Recipe.objects.filter(
            outlet_id=outlet_id, status=Recipe.STATUS_PUBLISHED,
            is_sub_recipe=False, selling_price__gt=0,
        ).exclude(pos_menu_profile__hidden=True).select_related('pos_menu_profile').defer('pos_menu_profile__photo_thumbnail').order_by('name')
        from apps.hospitality.menu_availability import menu_availability
        recipes = list(recipes)
        availability = menu_availability(recipes, outlet_id)
        response=Response([{'id': str(row.pk), 'name': row.name, 'price': str(row.selling_price),
            'category':getattr(getattr(row,'pos_menu_profile',None),'category','') or 'Uncategorized',
            'subcategory':getattr(getattr(row,'pos_menu_profile',None),'subcategory',''),
            'photo_revision':getattr(getattr(row,'pos_menu_profile',None),'photo_revision',''),
            **availability[row.pk]} for row in recipes])
        response['Cache-Control']='no-store'
        return response

    @action(detail=True, methods=('get',), url_path='lines')
    def lines(self, request, pk=None):
        check = self.get_object()
        return Response(POSOrderLineSerializer(check.order_lines.all(), many=True).data)

    @action(detail=True, methods=("get",), url_path="bill-preview")
    def bill_preview(self, request, pk=None):
        # get_object enforces model permission, property and assigned outlet scope.
        check = self.get_object()
        employee = require_property(request.user, check.branch_id)
        require_outlet(employee, check.outlet)
        cashier_session_open = (
            request.user.groups.filter(name="Cashier").exists()
            and request.user.has_perm("hospitality.view_cashiersession")
            and CashierSession.objects.filter(
                branch_id=check.branch_id, outlet_id=check.outlet_id,
                cashier=employee, status=CashierSession.STATUS_OPEN,
            ).exists()
        )
        lines = check.order_lines.values(
            "id", "item_name_snapshot", "quantity", "unit_price_snapshot", "line_total", "voided_at", "discount_amount",
        )
        preview = build_bill_preview(check, lines, cashier_session_open=cashier_session_open)
        from .provider_payments import enabled as momo_enabled
        preview["momo_enabled"] = cashier_session_open and momo_enabled(check)
        preview["electronic_evidence_enabled"] = cashier_session_open and evidence_enabled(check.outlet_id)
        preview["electronic_hold"] = check.electronic_evidence.filter(status__in=("pending", "matched")).exists()
        preview["kitchen_hold"] = check.order_lines.filter(kitchen_cancellations__status="pending").exists()
        if cashier_session_open and request.user.has_perm("hospitality.change_poscheck") and cash_config(check.outlet_id):
            preview["notice"] = "Provisional bill. Cash pilot is configured; validate settlement before confirming actual cash received."
        response = Response(preview)
        response["Cache-Control"] = "no-store"
        return response

    @action(detail=True, methods=("post",), url_path="settlement-preflight")
    def settlement_preflight(self, request, pk=None):
        check = self.get_object()
        if request.data.get("method") == "cash" and cash_config(check.outlet_id):
            if request.data.get("reference"):
                raise ValidationError("Cash does not use an electronic transaction reference.")
            result = settle_cash(request.user, check, amount=request.data.get("amount"),
                                 fingerprint=request.data.get("bill_fingerprint"), validate_only=True)
        else:
            result = preflight_settlement(
                request.user, check, method=request.data.get("method"),
                amount=request.data.get("amount"), reference=request.data.get("reference", ""),
                fingerprint=request.data.get("bill_fingerprint"),channel=request.data.get("channel"),
            )
        response = Response(result)
        response["Cache-Control"] = "no-store"
        return response

    @action(detail=True, methods=("post",), url_path="momo-request")
    def momo_request(self,request,pk=None):
        from .provider_payments import start
        a=start(request.user,self.get_object(),request.data.get('phone'),request.data.get('bill_fingerprint'),request.data.get('confirmed'))
        return Response(evidence_payload(a.evidence),status=201,headers={'Cache-Control':'no-store'})

    @action(detail=True, methods=("post",), url_path="momo-status")
    def momo_status(self,request,pk=None):
        from .provider_payments import refresh
        from rest_framework import serializers
        key=serializers.UUIDField().run_validation(request.data.get('attempt'))
        a=refresh(request.user,self.get_object(),key)
        return Response(evidence_payload(a.evidence),headers={'Cache-Control':'no-store'})

    @action(detail=True, methods=("post",), url_path="electronic-evidence")
    def electronic_evidence(self, request, pk=None):
        row, created = submit_evidence(request.user, self.get_object(),
            channel=request.data.get("channel"), reference=request.data.get("reference"),
            amount=request.data.get("amount"), fingerprint=request.data.get("bill_fingerprint"),mixed=request.data.get("mixed",False))
        response = Response(evidence_payload(row), status=201 if created else 200)
        response["Cache-Control"] = "no-store"
        return response

    @action(detail=True, methods=("get",), url_path="electronic-evidence-status")
    def electronic_evidence_status(self, request, pk=None):
        check = self.get_object()
        employee = cashier_for_check(request.user, check)
        rows = check.electronic_evidence.filter(session__cashier=employee).order_by("-created_at")
        response = Response([evidence_payload(row) for row in rows[:20]])
        response["Cache-Control"] = "no-store"
        return response

    @action(detail=True, methods=("get",), url_path="bill-operation-options")
    def bill_operation_options(self,request,pk=None):
        check=self.get_object()
        supervisor(request.user,check)
        response=Response({"waiters":waiter_options(check),"extra_charges":approved_options(check)})
        response["Cache-Control"]="no-store"
        return response

    @action(detail=True, methods=("get",), url_path="bill-operation-history")
    def bill_operation_history(self,request,pk=None):
        check=self.get_object()
        supervisor(request.user,check)
        response=Response([operation_payload(row) for row in check.bill_operations.all()[:100]])
        response["Cache-Control"]="no-store"
        return response

    @action(detail=True, methods=("post",), url_path="bill-operation")
    def bill_operation(self,request,pk=None):
        row,created=operate(request.user,self.get_object(),action=request.data.get("action"),
            request_id=request.data.get("request_id"),expected=request.data.get("bill_fingerprint"),
            reason=request.data.get("reason"),target=request.data.get("target"),
            lines=request.data.get("lines"),destination_expected=request.data.get("destination_fingerprint"),
            partial_quantities=request.data.get("partial_quantities"),discount_amount=request.data.get("discount_amount"),charge_code=request.data.get("charge_code"),pax=request.data.get("pax"))
        response=Response(operation_payload(row),status=201 if created else 200)
        response["Cache-Control"]="no-store"
        return response

    @action(detail=True, methods=("get",), url_path="account-targets")
    def account_targets(self, request, pk=None):
        check = self.get_object()
        cashier_for_check(request.user, check)
        response = Response(account_targets(check, cash_config(check.outlet_id)))
        response["Cache-Control"] = "no-store"
        return response

    @action(detail=True, methods=("post",), url_path="account-charge")
    def account_charge(self, request, pk=None):
        method = request.data.get("method")
        if method not in ("credit_sale", "room_charge", "event_charge", "house_use", "meal_plan", "complimentary"):
            raise ValidationError("Select a supported account charge method.")
        reason=request.data.get("reason","")
        if not isinstance(reason,str) or len(reason.strip())>250:
            raise ValidationError("Reason must be text of at most 250 characters.")
        validate_only = request.data.get("validate_only") is True
        try:
            result = settle_cash(request.user, self.get_object(), amount=None,
                fingerprint=request.data.get("bill_fingerprint"), method=method,
                target_id=request.data.get("target"), validate_only=validate_only, reason=reason)
        except DjangoValidationError as error:
            raise ValidationError(error.messages) from error
        if validate_only:
            response = Response(result)
        else:
            charge, created = result
            response = Response(charge_payload(charge), status=201 if created else 200)
        response["Cache-Control"] = "no-store"
        return response

    @action(detail=True, methods=("get",), url_path="account-charge-record")
    def account_charge_record(self, request, pk=None):
        check = self.get_object()
        employee = cashier_for_check(request.user, check)
        charge = POSAccountCharge.objects.filter(pos_check=check, session__cashier=employee).select_related("journal").first()
        if not charge:
            from rest_framework.exceptions import NotFound
            raise NotFound("Account charge not found.")
        response = Response(charge_payload(charge))
        response["Cache-Control"] = "no-store"
        return response

    @action(detail=True, methods=("post",), url_path="settle-cash")
    def settle_cash(self, request, pk=None):
        try:
            receipt, created = settle_cash(
                request.user, self.get_object(), amount=request.data.get("amount"),
                fingerprint=request.data.get("bill_fingerprint"),
            )
        except DjangoValidationError as error:
            raise ValidationError(error.messages) from error
        response = Response(receipt_payload(receipt), status=201 if created else 200)
        response["Cache-Control"] = "no-store"
        return response

    @action(detail=True, methods=("post",), url_path="settle-electronic")
    def settle_electronic(self,request,pk=None):
        from apps.hospitality.electronic_receipt import payload
        try:
            row,created=settle_cash(request.user,self.get_object(),amount=None,method="electronic",
                evidence_id=request.data.get("evidence"),fingerprint=request.data.get("bill_fingerprint"),cash_amount=request.data.get("cash_amount"),cash_confirmed=request.data.get("cash_confirmed",False))
        except DjangoValidationError as exc:raise ValidationError(exc.messages) from exc
        response=Response(payload(row),status=201 if created else 200);response["Cache-Control"]="no-store";return response

    @action(detail=True, methods=("get",), url_path="electronic-receipt")
    def electronic_receipt(self,request,pk=None):
        from apps.hospitality.models import POSElectronicReceipt
        from apps.hospitality.electronic_receipt import payload
        from rest_framework.exceptions import NotFound
        check=self.get_object();employee=cashier_for_check(request.user,check)
        row=POSElectronicReceipt.objects.filter(pos_check=check,session__cashier=employee).select_related("journal","evidence").first()
        if not row:raise NotFound("Electronic receipt not found.")
        response=Response(payload(row));response["Cache-Control"]="no-store";return response

    @action(detail=True, methods=("get",), url_path="cash-receipt")
    def cash_receipt(self, request, pk=None):
        check = self.get_object()
        employee = cashier_for_check(request.user, check)
        receipt = POSCashReceipt.objects.filter(pos_check=check, session__cashier=employee).select_related("journal").first()
        if receipt is None:
            from rest_framework.exceptions import NotFound
            raise NotFound("Cash receipt not found.")
        response = Response(receipt_payload(receipt))
        response["Cache-Control"] = "no-store"
        return response

    @action(detail=True, methods=("post",), url_path="request-item-return")
    def request_item_return(self,request,pk=None):
        from .item_returns import request_return,payload
        row,created=request_return(request.user,self.get_object(),request.data.get('snapshot'),request.data.get('disposition'),request.data.get('reason'))
        return Response(payload(row),status=201 if created else 200)

    @action(detail=True, methods=("post",), url_path="record-item-refund")
    def record_item_refund(self,request,pk=None):
        from .item_returns import payout,payload
        row,created=payout(request.user,self.get_object(),request.data.get('return_id'),request.data.get('confirmed'),request.data.get('note'))
        return Response(payload(row),status=201 if created else 200)

    @action(detail=True, methods=("post",), url_path="request-cash-reversal")
    def request_cash_reversal(self,request,pk=None):
        row,created=request_reversal(request.user,self.get_object(),request.data.get("reason"))
        return Response(reversal_payload(row),status=201 if created else 200)

    @action(detail=True, methods=("post",), url_path="record-cash-refund")
    def record_cash_refund(self,request,pk=None):
        row,created=record_payout(request.user,self.get_object(),confirmed=request.data.get("confirmed"),note=request.data.get("note"))
        return Response(reversal_payload(row),status=201 if created else 200)

    @action(detail=True, methods=('post',), url_path='add-line')
    def add_line(self, request, pk=None):
        check = self.get_object()
        try:
            recipe = Recipe.objects.get(pk=request.data.get('recipe'))
        except (Recipe.DoesNotExist, ValueError, TypeError):
            raise ValidationError({'recipe': 'Valid published menu item required.'})
        try:
            quantity = Decimal(str(request.data.get('quantity', '')))
        except (InvalidOperation, ValueError):
            raise ValidationError({'quantity': 'Valid positive quantity required.'})
        if not quantity.is_finite() or quantity <= 0 or quantity.as_tuple().exponent < -4 or quantity >= Decimal('10000000000'):
            raise ValidationError({'quantity': 'Quantity must be positive, with up to four decimals.'})
        reference = str(request.data.get('client_reference', '')).strip()
        if not reference or len(reference) > 80:
            raise ValidationError({'client_reference': 'Unique request reference (max 80 characters) required.'})
        line = add_pos_line(request.user, check, recipe, quantity, reference, request.data.get("order_note", ""), expected_price=request.data.get("expected_price"))
        return Response(POSOrderLineSerializer(line).data, status=201)

    @action(detail=True, methods=("post",), url_path="send-kot")
    def send_kot(self, request, pk=None):
        ticket = dispatch_kitchen_order_ticket(request.user, self.get_object())
        ticket = KitchenOrderTicket.objects.select_related(
            "pos_check__table", "sent_by__user", "status_changed_by__user",
        ).prefetch_related("lines__pos_order_line").get(pk=ticket.pk)
        return Response(KitchenOrderTicketSerializer(ticket).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=("get",), url_path="kitchen-tickets")
    def kitchen_tickets(self, request, pk=None):
        check = self.get_object()
        rows = KitchenOrderTicket.objects.filter(pos_check=check).select_related(
            "pos_check__table", "sent_by__user", "status_changed_by__user",
        ).prefetch_related("lines__pos_order_line")
        return Response(KitchenOrderTicketSerializer(rows, many=True).data)

    @action(detail=False, methods=("get",), url_path="outlets")
    def outlets(self, request):
        employee = assigned_employee(request.user)
        assignments = OutletAssignment.objects.filter(
            employee=employee, is_active=True, outlet__is_active=True,
            outlet__branch_id=employee.branch_id,
        ).select_related("outlet").order_by("outlet__name")
        return Response([{"id": str(row.outlet_id), "name": row.outlet.name} for row in assignments])

    @action(detail=True, methods=("post",), url_path="request-kot-cancellation")
    def request_kot_cancellation(self,request,pk=None):
        row,created=request_cancellation(request.user,self.get_object(),line_id=request.data.get("line"),request_id=request.data.get("request_id"),reason=request.data.get("reason"),expected=request.data.get("bill_fingerprint"))
        return Response(cancellation_payload(row),status=201 if created else 200)

    @action(detail=True, methods=("post",), url_path="void-line")
    def void_line(self, request, pk=None):
        line = void_pos_order_line(request.user, self.get_object(), request.data.get("line"), request.data.get("reason", ""))
        return Response(POSOrderLineSerializer(line).data)

    def perform_create(self, serializer):
        payload = serializer.validated_data
        employee = require_property(self.request.user, payload["branch"].pk)
        require_outlet(employee, payload["outlet"])
        if payload.get("reservation"):
            raise ValidationError({
                "reservation": "Room charges are disabled until guest folio settlement controls are available.",
            })
        with transaction.atomic():
            from apps.departments.models import Branch
            Branch.objects.select_for_update().get(pk=payload["branch"].pk)
            from apps.hospitality.day_close import require_open_day
            require_open_day(payload["outlet"].pk)
            table = payload.get("table")
            if table:
                latest=POSCheck.objects.filter(table=table).order_by("-created_at","-pk").first()
                if latest and latest.status==POSCheck.STATUS_SETTLED and latest.bill_requested_at and not latest.table_cleared_at:
                    raise ValidationError({"table": "Confirm the settled table has been cleared before opening a new check."})
            if table and not payload.get("table_reference"):
                payload["table_reference"] = table.code
            reservation = payload.get("pos_reservation")
            if reservation and reservation.status not in (POSReservation.STATUS_RESERVED, POSReservation.STATUS_SEATED):
                raise ValidationError({"pos_reservation": "Only a reserved or seated restaurant reservation can open a POS check."})
            if reservation and payload.get("pax") is None:
                payload["pax"]=reservation.party_size
            check = POSCheck(**payload, footer_snapshot=preferences(payload["outlet"].pk)["footer_note"], opened_by=employee, created_by=self.request.user)
            try:
                check.full_clean()
            except DjangoValidationError as error:
                raise ValidationError(getattr(error, "message_dict", None) or error.messages)
            check.save()
            if reservation and reservation.status == POSReservation.STATUS_RESERVED:
                reservation.status = POSReservation.STATUS_SEATED
                reservation.save(update_fields=("status", "updated_at"))
        serializer.instance = check
