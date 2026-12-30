"""Hotel-only, property-scoped guest service coordination; never posts charges.

Department queues deliberately exclude guest identity and contact data. Wake-up
calls and luggage assistance are staff tasks, not telecom or custody integrations.
"""
import hashlib
import json
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.audit_logs.services import record_audit
from apps.departments.models import Branch
from .guest_lifecycle import StrictInput, output
from .models import GuestServiceEvent, GuestServiceHandover, GuestServiceRequest, Reservation
from .services import assigned_employee, require_property

FRONT = {"Receptionist", "Front Office Manager"}
DEPARTMENT_ROLES = {
    "Housekeeping Supervisor": "housekeeping",
    "Engineering Supervisor": "engineering",
    "Laundry Supervisor": "laundry",
    "F&B Manager": "food_beverage",
}
ACTIVE = ("open", "in_progress")
ROUTING = {
    "housekeeping": "housekeeping", "engineering": "engineering",
    "laundry": "laundry", "food_beverage": "food_beverage",
}
PAGE_SIZE = 25


def scope(user):
    roles = set(user.groups.values_list("name", flat=True))
    if user.is_superuser or roles & {"System Administrator", "System Admin"}:
        raise PermissionDenied("An assigned hotel operating role is required.")
    front = bool(roles & FRONT) and user.has_perm("hospitality.view_reservation")
    manager = front and "Front Office Manager" in roles
    oversight = "General Manager" in roles
    departments = {dept for role, dept in DEPARTMENT_ROLES.items() if role in roles}
    if not (front or oversight or departments):
        raise PermissionDenied("Guest service access is not assigned to this role.")
    staff = assigned_employee(user)
    require_property(user, staff.branch_id)
    return staff, front, manager, oversight, departments


def scoped_rows(context):
    staff, front, _, oversight, departments = context
    rows = GuestServiceRequest.objects.filter(reservation__branch_id=staff.branch_id)
    if not (front or oversight):
        rows = rows.filter(department__in=departments)
    return rows.select_related("reservation__room", "reservation__customer", "created_by__user", "assigned_to__user")


def can_handle(row, context):
    _, front, manager, _, departments = context
    return manager or (front and row.department == "front_office") or row.department in departments


def employee_name(employee):
    return (employee.user.get_full_name().strip() or employee.user.username) if employee else None


def payload(row, context, history=False):
    staff, front, manager, oversight, _ = context
    now = timezone.now()
    active = row.status in ACTIVE
    handler = can_handle(row, context)
    current_stay = row.reservation.status == Reservation.STATUS_CHECKED_IN
    actions = []
    if active:
        if handler and row.status == "open" and current_stay:
            actions.append("claim")
        if handler and row.status == "in_progress" and (row.assigned_to_id == staff.pk or manager):
            actions.extend(("resolve", "release"))
        if front and row.priority != "urgent":
            actions.append("escalate")
        if front and (row.status == "open" or manager):
            actions.append("cancel")
        if manager and current_stay and row.category not in ("wake_up", "luggage"):
            actions.append("reassign")
    result = {
        "id": str(row.pk), "reference": "GS-" + row.pk.hex.upper(),
        "category": row.category, "department": row.department, "priority": row.priority,
        "status": row.status, "subject": row.subject, "instructions": row.instructions,
        "room": (row.reservation.room.number if row.reservation.room_id else None) if current_stay else None,
        "stay_status": row.reservation.status, "luggage_pieces": row.luggage_pieces,
        "due_at": row.due_at, "created_at": row.created_at, "started_at": row.started_at,
        "closed_at": row.closed_at, "created_by": employee_name(row.created_by),
        "assigned_to": employee_name(row.assigned_to), "resolution": row.resolution,
        "overdue": active and row.due_at <= now, "revision": row.revision,
        "response_minutes": int((row.started_at - row.created_at).total_seconds() // 60) if row.started_at else None,
        "resolution_minutes": int((row.closed_at - row.created_at).total_seconds() // 60) if row.status == "resolved" else None,
        "actions": actions,
    }
    if front or oversight:
        result.update(guest=row.reservation.customer.name, reservation_reference=row.reservation.reference)
    if history:
        events = row.events.select_related("actor__user")
        # A newly assigned department sees only its own operational notes.
        if not (front or oversight):
            events = events.filter(department=row.department)
        result["events"] = [
            {"action": event.action, "status": event.status, "department": event.department,
             "revision": event.revision, "actor": employee_name(event.actor),
             "note": event.note, "occurred_at": event.occurred_at}
            for event in events
        ]
    return result


def fingerprint(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()


def prior_operation(operation_id, data, context, request_id=None):
    event = GuestServiceEvent.objects.filter(pk=operation_id).first()
    if not event:
        return None
    row = scoped_rows(context).filter(pk=event.request_id).first()
    if not row or event.actor_id != context[0].pk or event.fingerprint != fingerprint(data) or (request_id and row.pk != request_id):
        raise ValidationError("This operation reference has already been used. Refresh before taking another action.")
    return output(payload(row, context, history=True))


def event(row, staff, user, action, data, note=""):
    GuestServiceEvent.objects.create(
        id=data["operation_id"], request=row, actor=staff, action=action,
        revision=row.revision, department=row.department, status=row.status,
        note=note, fingerprint=fingerprint(data),
    )
    record_audit(action="guest_service_" + action, entity_type="hospitality.GuestServiceRequest",
                 entity_id=str(row.pk), actor=user,
                 metadata={"property": str(staff.branch_id), "department": row.department,
                           "status": row.status, "revision": row.revision})


class QueueQuery(serializers.Serializer):
    page = serializers.IntegerField(min_value=1, default=1)
    q = serializers.CharField(max_length=120, allow_blank=True, default="")
    department = serializers.ChoiceField(choices=GuestServiceRequest.DEPARTMENTS, required=False)
    status = serializers.ChoiceField(choices=["active", "overdue", "urgent", "all", *[s for s, _ in GuestServiceRequest.STATUSES]], default="active")


class CreateInput(StrictInput):
    operation_id = serializers.UUIDField()
    reservation = serializers.UUIDField()
    category = serializers.ChoiceField(choices=GuestServiceRequest.CATEGORIES)
    department = serializers.ChoiceField(choices=GuestServiceRequest.DEPARTMENTS)
    priority = serializers.ChoiceField(choices=GuestServiceRequest.PRIORITIES, default="normal")
    subject = serializers.CharField(max_length=120)
    instructions = serializers.CharField(max_length=500, allow_blank=True, default="")
    due_at = serializers.DateTimeField(required=False)
    luggage_pieces = serializers.IntegerField(min_value=1, max_value=100, required=False)

    def validate(self, data):
        category = data["category"]
        required = ROUTING.get(category) or ("front_office" if category in ("wake_up", "luggage", "concierge") else None)
        if required and data["department"] != required:
            raise ValidationError({"department": "Choose the department responsible for this service type."})
        if category == "wake_up" and not data.get("due_at"):
            raise ValidationError({"due_at": "Record the requested wake-up date and time."})
        if (category == "luggage") != ("luggage_pieces" in data):
            raise ValidationError({"luggage_pieces": "Record the piece count for luggage assistance only."})
        return data


class GuestServiceQueue(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        context = scope(request.user)
        query = QueueQuery(data=request.query_params)
        query.is_valid(raise_exception=True)
        v = query.validated_data
        rows = scoped_rows(context)
        active = rows.filter(status__in=ACTIVE)
        counts = {"open": active.filter(status="open").count(), "in_progress": active.filter(status="in_progress").count(),
                  "overdue": active.filter(due_at__lte=timezone.now()).count(), "urgent": active.filter(priority="urgent").count()}
        if v.get("department"):
            rows = rows.filter(department=v["department"])
        if v["status"] == "overdue":
            rows = rows.filter(status__in=ACTIVE, due_at__lte=timezone.now())
        elif v["status"] == "urgent":
            rows = rows.filter(status__in=ACTIVE, priority="urgent")
        elif v["status"] == "active":
            rows = rows.filter(status__in=ACTIVE)
        elif v["status"] != "all":
            rows = rows.filter(status=v["status"])
        if v["q"]:
            q = v["q"]
            search = Q(subject__icontains=q) | Q(reservation__room__number__icontains=q)
            if context[1] or context[3]:
                search |= Q(reservation__customer__name__icontains=q) | Q(reservation__reference__icontains=q)
            rows = rows.filter(search)
        if v["status"] in ("resolved", "cancelled", "all"):
            rows = rows.order_by("-created_at", "id")
        else:
            rows = rows.order_by("-priority", "due_at", "id")
        pager = Paginator(rows, PAGE_SIZE)
        page = pager.get_page(v["page"])
        return output({"results": [payload(r, context) for r in page], "count": pager.count,
                       "page": page.number, "pages": pager.num_pages, "counts": counts,
                       "can_create": context[1], "can_handover": context[1],
                       "can_review_handover": context[1] or context[3],
                       "can_view_guest": context[1] or context[3],
                       "departments": [key for key, _ in GuestServiceRequest.DEPARTMENTS if context[1] or context[3] or key in context[4]]})

    @transaction.atomic
    def post(self, request):
        context = scope(request.user)
        staff, front, _, _, _ = context
        if not front:
            raise PermissionDenied("Front Office records guest service requests.")
        serializer = CreateInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        Branch.objects.select_for_update().get(pk=staff.branch_id)
        existing = prior_operation(data["operation_id"], data, context)
        if existing:
            return existing
        reservation = Reservation.objects.filter(pk=data["reservation"], branch_id=staff.branch_id,
                                                status=Reservation.STATUS_CHECKED_IN, room__isnull=False).first()
        if not reservation:
            raise NotFound("Select a currently checked-in guest at this property.")
        now = timezone.now()
        # Staff-defined deadline, or configurable-in-code initial service target.
        due = data.get("due_at") or now + timedelta(minutes=15 if data["priority"] == "urgent" else 60)
        if due <= now or due > now + timedelta(days=30):
            raise ValidationError({"due_at": "Choose a future deadline within the next 30 days."})
        if data["category"] == "wake_up" and timezone.localtime(due, ZoneInfo("Africa/Kampala")).date() > reservation.departure_date:
            raise ValidationError({"due_at": "Wake-up time must fall within the booking dates."})
        row = GuestServiceRequest.objects.create(
            reservation=reservation, category=data["category"], department=data["department"],
            priority=data["priority"], subject=data["subject"], instructions=data["instructions"],
            due_at=due, luggage_pieces=data.get("luggage_pieces"), created_by=staff,
        )
        event(row, staff, request.user, "created", data)
        return output(payload(row, context, history=True), status=201)


class GuestServiceStays(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        context = scope(request.user)
        if not context[1]:
            raise PermissionDenied("Front Office selects the associated stay.")
        q = serializers.CharField(max_length=120, allow_blank=True).run_validation(request.query_params.get("q", ""))
        page_no = serializers.IntegerField(min_value=1).run_validation(request.query_params.get("page", 1))
        rows = Reservation.objects.filter(branch_id=context[0].branch_id, status=Reservation.STATUS_CHECKED_IN, room__isnull=False).select_related("room", "customer").order_by("room__number", "id")
        if q:
            rows = rows.filter(Q(room__number__icontains=q) | Q(customer__name__icontains=q) | Q(reference__icontains=q))
        pager = Paginator(rows, PAGE_SIZE)
        page = pager.get_page(page_no)
        return output({"results": [{"id": str(r.pk), "guest": r.customer.name, "room": r.room.number,
                                    "reference": r.reference} for r in page], "page": page.number,
                       "pages": pager.num_pages, "count": pager.count})


class ActionInput(StrictInput):
    operation_id = serializers.UUIDField()
    expected_revision = serializers.IntegerField(min_value=1)
    action = serializers.ChoiceField(choices=["claim", "resolve", "release", "escalate", "cancel", "reassign"])
    note = serializers.CharField(max_length=500, allow_blank=True, default="")
    department = serializers.ChoiceField(choices=GuestServiceRequest.DEPARTMENTS, required=False)

    def validate(self, data):
        action = data["action"]
        if action != "claim" and not data["note"]:
            raise ValidationError({"note": "Record the reason or outcome for this action."})
        if (action == "reassign") != ("department" in data):
            raise ValidationError({"department": "Select a destination department for reassignment only."})
        return data


class GuestServiceDetail(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, request_id):
        context = scope(request.user)
        row = scoped_rows(context).filter(pk=request_id).first()
        if not row:
            raise NotFound("Guest service request is not available in your queue.")
        return output(payload(row, context, history=True))

    @transaction.atomic
    def post(self, request, request_id):
        context = scope(request.user)
        staff = context[0]
        serializer = ActionInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        Branch.objects.select_for_update().get(pk=staff.branch_id)
        row = scoped_rows(context).filter(pk=request_id).first()
        if not row:
            raise NotFound("Guest service request is not available in your queue.")
        existing = prior_operation(data["operation_id"], data, context, request_id)
        if existing:
            return existing
        if row.revision != data["expected_revision"]:
            raise ValidationError("This request changed. Refresh and review the current status.")
        action = data["action"]
        if action not in payload(row, context)["actions"]:
            raise PermissionDenied("This action is not available to your role for the current request status.")
        now = timezone.now()
        if action == "claim":
            row.assigned_to = staff
            row.status = "in_progress"
            if not row.started_at:
                row.started_at = now
        elif action == "resolve":
            if row.category == "wake_up" and now < row.due_at - timedelta(minutes=5):
                raise ValidationError("A scheduled wake-up call cannot be marked complete this early. Cancel if the guest no longer wants the call.")
            row.status = "resolved"
            row.closed_at = now
            row.resolution = data["note"]
        elif action == "cancel":
            row.status = "cancelled"
            row.closed_at = now
            row.resolution = data["note"]
        elif action == "escalate":
            row.priority = "urgent"
        elif action in ("release", "reassign"):
            if action == "reassign":
                if row.department == data["department"]:
                    raise ValidationError("Select a different department.")
                row.department = data["department"]
            row.status = "open"
            row.assigned_to = None
        row.revision += 1
        row.save()
        event(row, staff, request.user, action, data, data["note"])
        return output(payload(row, context, history=True))


def handover_payload(row, staff, can_ack=False):
    return {"id": str(row.pk), "prepared_at": row.prepared_at, "prepared_by": employee_name(row.prepared_by),
            "note": row.note, "outstanding": row.outstanding, "acknowledged_at": row.acknowledged_at,
            "acknowledged_by": employee_name(row.acknowledged_by),
            "can_acknowledge": can_ack and not row.acknowledged_at and row.prepared_by_id != staff.pk}


class HandoverInput(StrictInput):
    operation_id = serializers.UUIDField()
    note = serializers.CharField(max_length=500, allow_blank=True, default="")


class GuestServiceHandovers(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        staff, front, _, oversight, _ = scope(request.user)
        if not (front or oversight):
            raise PermissionDenied("Front Office handovers are restricted.")
        page_no = serializers.IntegerField(min_value=1).run_validation(request.query_params.get("page", 1))
        rows = GuestServiceHandover.objects.filter(branch_id=staff.branch_id).select_related("prepared_by__user", "acknowledged_by__user").order_by("-prepared_at", "id")
        pager = Paginator(rows, 10)
        page = pager.get_page(page_no)
        return output({"results": [handover_payload(r, staff, front) for r in page], "page": page.number, "pages": pager.num_pages})

    @transaction.atomic
    def post(self, request):
        context = scope(request.user)
        staff = context[0]
        if not context[1]:
            raise PermissionDenied("Front Office staff prepare handovers.")
        serializer = HandoverInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        Branch.objects.select_for_update().get(pk=staff.branch_id)
        existing = GuestServiceHandover.objects.filter(pk=data["operation_id"]).first()
        if existing:
            if existing.branch_id != staff.branch_id or existing.prepared_by_id != staff.pk or existing.note != data["note"]:
                raise ValidationError("This handover reference has already been used.")
            return output(handover_payload(existing, staff, True))
        if GuestServiceHandover.objects.filter(branch_id=staff.branch_id, acknowledged_at__isnull=True).exists():
            raise ValidationError("The previous handover must be acknowledged by another Front Office employee first.")
        snapshot = []
        for row in scoped_rows(context).filter(status__in=ACTIVE):
            snapshot.append({"id": str(row.pk), "subject": row.subject, "department": row.department,
                             "status": row.status, "priority": row.priority, "due_at": row.due_at.isoformat(),
                             "room": row.reservation.room.number if row.reservation.room_id and row.reservation.status == Reservation.STATUS_CHECKED_IN else None,
                             "assigned_to": employee_name(row.assigned_to), "revision": row.revision})
        handover = GuestServiceHandover.objects.create(id=data["operation_id"], branch_id=staff.branch_id,
                                                       prepared_by=staff, note=data["note"], outstanding=snapshot)
        record_audit(action="guest_service_handover_prepared", entity_type="hospitality.GuestServiceHandover",
                     entity_id=str(handover.pk), actor=request.user,
                     metadata={"property": str(staff.branch_id), "outstanding": len(snapshot)})
        return output(handover_payload(handover, staff, True), status=201)


class GuestServiceHandoverAcknowledge(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request, handover_id):
        staff, front, _, _, _ = scope(request.user)
        if not front:
            raise PermissionDenied("Front Office staff acknowledge handovers.")
        serializer = StrictInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        Branch.objects.select_for_update().get(pk=staff.branch_id)
        row = GuestServiceHandover.objects.filter(pk=handover_id, branch_id=staff.branch_id).first()
        if not row:
            raise NotFound("This handover does not belong to your property.")
        if row.prepared_by_id == staff.pk:
            raise PermissionDenied("A different employee must acknowledge the handover.")
        if row.acknowledged_at:
            if row.acknowledged_by_id == staff.pk:
                return output(handover_payload(row, staff, True))
            raise ValidationError("This handover was already acknowledged.")
        row.acknowledged_by = staff
        row.acknowledged_at = timezone.now()
        row.save(update_fields=["acknowledged_by", "acknowledged_at"])
        record_audit(action="guest_service_handover_acknowledged", entity_type="hospitality.GuestServiceHandover",
                     entity_id=str(row.pk), actor=request.user, metadata={"property": str(staff.branch_id)})
        return output(handover_payload(row, staff, True))
