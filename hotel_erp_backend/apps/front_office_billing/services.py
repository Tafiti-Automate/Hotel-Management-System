"""Controlled split-window allocation and linkage to existing settlements."""
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.departments.models import Branch
from apps.hospitality.folio_settlement import charge_rows, original_ar, used_charge, valid_charge
from apps.hospitality.models import AccommodationNight, GuestFolio, POSAccountCharge
from apps.hospitality.services import assigned_employee, require_property
from .models import BillingAllocation, BillingWindow, ChargeRouting, WindowSettlement

ZERO = Decimal("0.00")
ROLES = ("Financial Manager", "General Manager", "Front Office Manager", "Receptionist")
NOTICE = (
    "Billing windows allocate responsibility for existing posted charges. Company statements "
    "are not credit approvals or fiscal invoices. The original guest folio remains the sole "
    "receivable; all outstanding charges and verified settlements still govern checkout."
)


def scope(user, *, write=False):
    if user.is_superuser or not user.groups.filter(name__in=ROLES).exists():
        raise PermissionDenied("Assigned front office or finance role required.")
    employee = assigned_employee(user)
    require_property(user, employee.branch_id)
    if write and not user.groups.filter(name="Financial Manager").exists():
        raise PermissionDenied("Financial Manager required for billing routing.")
    return employee


def _money(value):
    return format(value, ".2f")


def _folio(employee, folio_id, *, lock=False):
    q = GuestFolio.objects.filter(pk=folio_id, branch_id=employee.branch_id,
                                 reservation__branch_id=employee.branch_id)
    if lock:
        Branch.objects.select_for_update().get(pk=employee.branch_id)
        q = q.select_for_update()
    row = q.first()
    if row is None:
        raise NotFound("Folio not found in your property.")
    if lock and (row.status != "open" or row.reservation.status != "checked_in"):
        raise ValidationError("Open checked-in folio required.")
    return row


def _target(folio, kind, target_id, *, lock=False):
    model = AccommodationNight if kind == "night" else POSAccountCharge
    q = model.objects.filter(pk=target_id, folio_id=folio.pk)
    if lock:
        q = q.select_for_update()
    row = q.first()
    if not row or not valid_charge(row, folio) or row.journal.branch_id != folio.branch_id:
        raise NotFound("Matching property folio charge required.")
    return row


def routing_for_charge(row):
    field = "night_id" if isinstance(row, AccommodationNight) else "charge_id"
    return ChargeRouting.objects.filter(**{field: row.pk}).first()


def _links_total(allocation, *, posted=False):
    q = allocation.settlements.all()
    if posted:
        q = q.filter(settlement__journal__status="posted")
    return q.aggregate(t=Sum("settlement__amount"))["t"] or ZERO


def _safe_routing(row, routing):
    if routing.folio_id != row.folio_id or routing.gross != row.gross:
        raise ValidationError("Invalid split-charge source; Finance must review.")
    allocations = list(routing.allocations.select_related("window"))
    if (not allocations or sum((a.amount for a in allocations), ZERO) != row.gross
            or any(a.window.folio_id != row.folio_id or a.amount <= ZERO for a in allocations)):
        raise ValidationError("Split allocation does not conserve the original charge.")
    linked = ZERO
    for allocation in allocations:
        amount = _links_total(allocation)
        if amount > allocation.amount:
            raise ValidationError("Billing window is over-allocated; Finance must review.")
        linked += amount
        links = allocation.settlements.select_related("settlement__journal").all()
        for link in links:
            s = link.settlement
            target_id = s.night_id if isinstance(row, AccommodationNight) else s.charge_id
            if (target_id != row.pk or s.folio_id != row.folio_id
                    or s.branch_id != row.folio.branch_id or s.journal.branch_id != s.branch_id
                    or (s.deposit_id and allocation.window.kind != BillingWindow.GUEST)):
                raise ValidationError("Invalid split settlement linkage.")
    if linked != used_charge(row):
        raise ValidationError("Some settlements lack their required billing-window linkage.")
    return allocations


@transaction.atomic
def create_window(user, v):
    employee = scope(user, write=True)
    folio = _folio(employee, v["folio"], lock=True)
    kind = v["kind"]
    name = folio.reservation.customer.name if kind == BillingWindow.GUEST else v.get("name", "").strip()
    reference = v.get("reference", "").strip()
    evidence = v.get("evidence", "").strip()
    if kind == BillingWindow.COMPANY:
        if not name or not reference or len(evidence) < 12:
            raise ValidationError("Company payer name, written authorization reference and evidence are required.")
    elif reference or evidence or v.get("name"):
        raise ValidationError("Guest window uses the registered guest and requires no company details.")
    prior = BillingWindow.objects.filter(request_id=v["request_id"]).first()
    if prior:
        if (prior.folio_id != folio.pk or prior.created_by_id != employee.pk or prior.kind != kind
                or (kind == BillingWindow.COMPANY and (prior.name, prior.reference, prior.evidence) != (name, reference, evidence))):
            raise ValidationError("Billing window request identifier already used.")
        return prior, False
    if BillingWindow.objects.filter(folio=folio, kind=kind, **({"name": name} if kind == BillingWindow.COMPANY else {})).exists():
        raise ValidationError("That billing window already exists.")
    try:
        with transaction.atomic():
            return BillingWindow.objects.create(folio=folio, kind=kind, name=name,
                                                reference=reference, evidence=evidence,
                                                created_by=employee, request_id=v["request_id"]), True
    except IntegrityError as exc:
        raise ValidationError("Billing window already recorded.") from exc


@transaction.atomic
def route_charge(user, v):
    employee = scope(user, write=True)
    folio = _folio(employee, v["folio"], lock=True)
    row = _target(folio, v["target_kind"], v["target"], lock=True)
    requested = {entry["window"]: entry["amount"] for entry in v["allocations"]}
    if len(requested) != len(v["allocations"]):
        raise ValidationError("Use one amount per billing window.")
    if sum(requested.values(), ZERO) != row.gross:
        raise ValidationError("Window amounts must equal the original posted gross charge.")
    windows = BillingWindow.objects.filter(folio=folio, pk__in=requested)
    if windows.count() != len(requested):
        raise ValidationError("Every window must belong to this folio.")
    prior = ChargeRouting.objects.filter(request_id=v["request_id"]).first()
    if prior:
        source_id = prior.night_id if isinstance(row, AccommodationNight) else prior.charge_id
        existing = dict(prior.allocations.values_list("window_id", "amount"))
        if (prior.folio_id != folio.pk or prior.created_by_id != employee.pk or source_id != row.pk
                or prior.evidence != v["evidence"] or requested != existing):
            raise ValidationError("Routing request identifier already used.")
        return prior, False
    if routing_for_charge(row):
        raise ValidationError("Charge already routed; review the existing immutable allocation.")
    original_ar(row, folio.branch_id)
    if row.journal.business_date > timezone.localdate():
        raise ValidationError("Future-dated charges cannot be routed.")
    if used_charge(row) != ZERO:
        raise ValidationError("This charge has an existing settlement or deposit allocation; it cannot be split.")
    try:
        with transaction.atomic():
            routing = ChargeRouting.objects.create(
                folio=folio, night=row if isinstance(row, AccommodationNight) else None,
                charge=row if isinstance(row, POSAccountCharge) else None, gross=row.gross,
                evidence=v["evidence"], request_id=v["request_id"], created_by=employee,
            )
    except IntegrityError as exc:
        raise ValidationError("This charge routing or request is already recorded.") from exc
    BillingAllocation.objects.bulk_create([
        BillingAllocation(routing=routing, window=window, amount=requested[window.pk])
        for window in windows
    ])
    return routing, True


def validate_window_for_settlement(row, values):
    """Called under the original property/folio/charge locks, before its journal."""
    routing = routing_for_charge(row)
    window_id, request_id = values.get("billing_window"), values.get("billing_request_id")
    if not routing:
        if window_id or request_id:
            raise ValidationError("Select a billing window only for a routed charge.")
        return None
    if not window_id or not request_id:
        raise ValidationError("Routed charge requires billing window and unique settlement request identifier.")
    allocations = _safe_routing(row, routing)
    allocation = next((a for a in allocations if a.window_id == window_id), None)
    if not allocation:
        raise ValidationError("Select a matching billing window.")
    if WindowSettlement.objects.filter(request_id=request_id).exists():
        raise ValidationError("This billing settlement request is already recorded.")
    if values.get("deposit") and allocation.window.kind != BillingWindow.GUEST:
        raise ValidationError("Reservation deposits can only be applied to a guest billing window.")
    if values["amount"] > allocation.amount - _links_total(allocation):
        raise ValidationError("Amount exceeds the selected billing window's available balance.")
    return allocation


def link_window_settlement(settlement, allocation, request_id):
    """Called before commit of the same original settlement transaction."""
    if allocation is not None:
        try:
            with transaction.atomic():
                WindowSettlement.objects.create(
                    allocation=allocation, settlement=settlement, request_id=request_id,
                )
        except IntegrityError as exc:
            raise ValidationError("This billing settlement request is already recorded.") from exc


def validate_window_posting(settlement):
    """Posting cannot proceed without the correct split linkage."""
    row = settlement.night or settlement.charge
    routing = routing_for_charge(row)
    link = WindowSettlement.objects.filter(settlement=settlement).select_related(
        "allocation__window", "allocation__routing",
    ).first()
    if not routing:
        if link:
            raise ValidationError("Unrouted charge has unexpected billing-window linkage.")
        return
    allocations = _safe_routing(row, routing)
    if not link or link.allocation_id not in {a.pk for a in allocations}:
        raise ValidationError("Routed charge settlement is missing a valid billing-window linkage.")


def reject_legacy_allocation_for_routed_charge(charge):
    if charge and charge.folio_id and routing_for_charge(charge):
        raise ValidationError("Use accommodation billing settlement and select the guest billing window for this split charge.")


def _label(row):
    return row.night.isoformat() if isinstance(row, AccommodationNight) else row.reference


def _line(row):
    posted, committed = used_charge(row, True), used_charge(row)
    return dict(id=str(row.pk), kind="night" if isinstance(row, AccommodationNight) else "pos",
                label=_label(row), gross=_money(row.gross), pending=_money(committed-posted),
                posted=_money(posted), balance=_money(row.gross-posted), available=_money(row.gross-committed),
                status=row.journal.status)


def statement(user, folio_id):
    employee = scope(user)
    folio = _folio(employee, folio_id)
    writable = folio.status == "open" and folio.reservation.status == "checked_in" and user.groups.filter(name="Financial Manager").exists()
    windows = {}
    for window in folio.billing_windows.order_by("kind", "created_at", "pk"):
        windows[window.pk] = dict(id=str(window.pk), kind=window.kind, name=window.name,
                                  reference=window.reference, evidence=window.evidence,
                                  gross=ZERO, pending_settlement=ZERO, posted_settlement=ZERO,
                                  balance=ZERO, available=ZERO, allocations=[])
    unallocated, warnings = [], []
    gross_total = posted_total = committed_total = ZERO
    for row in charge_rows(folio):
        if not valid_charge(row, folio) or row.journal.branch_id != folio.branch_id:
            warnings.append("A source charge has invalid property or reservation linkage.")
            continue
        line = _line(row)
        if row.journal.status == "posted":
            gross_total += row.gross
            posted_total += used_charge(row, True)
            committed_total += used_charge(row)
        routing = routing_for_charge(row)
        if not routing:
            routable = False
            if writable and row.journal.status == "posted" and used_charge(row) == ZERO:
                try:
                    original_ar(row, folio.branch_id)
                    routable = True
                except ValidationError:
                    warnings.append("A charge's original receivable must be reviewed.")
            unallocated.append(dict(**line, can_route=routable))
            continue
        try:
            allocations = _safe_routing(row, routing)
            if row.journal.status != "posted":
                raise ValidationError("Routed charge must remain posted.")
        except ValidationError:
            warnings.append("A split charge requires reconciliation by Finance.")
            unallocated.append(dict(**line, can_route=False))
            continue
        for allocation in allocations:
            window = windows[allocation.window_id]
            posted = _links_total(allocation, posted=True)
            committed = _links_total(allocation)
            window["gross"] += allocation.amount
            window["pending_settlement"] += committed-posted
            window["posted_settlement"] += posted
            window["balance"] += allocation.amount-posted
            window["available"] += allocation.amount-committed
            window["allocations"].append(dict(
                id=str(allocation.pk), routing_id=str(routing.pk), target=str(row.pk), target_kind=line["kind"],
                label=line["label"], amount=_money(allocation.amount), posted=_money(posted),
                pending=_money(committed-posted), balance=_money(allocation.amount-posted),
                available=_money(allocation.amount-committed), evidence=routing.evidence,
            ))
    money_keys = ("gross", "pending_settlement", "posted_settlement", "balance", "available")
    for window in windows.values():
        for key in money_keys:
            window[key] = _money(window[key])
    return dict(
        folio=dict(id=str(folio.pk), name=folio.reservation.reference+" · "+folio.reservation.customer.name,
                   status=folio.status, gross=_money(gross_total), posted_settlement=_money(posted_total),
                   pending_settlement=_money(committed_total-posted_total), balance=_money(gross_total-posted_total)),
        windows=list(windows.values()), unallocated_charges=unallocated, integrity_warnings=warnings,
        capabilities=dict(write=writable), notice=NOTICE,
    )


def list_folios(user):
    employee = scope(user)
    rows = GuestFolio.objects.filter(branch_id=employee.branch_id, reservation__branch_id=employee.branch_id
                                    ).select_related("reservation__customer", "reservation__room").order_by("-status", "-created_at", "pk")
    return dict(folios=[dict(id=str(row.pk), name=row.reservation.reference+" · "+row.reservation.customer.name,
                              room=row.reservation.room.number if row.reservation.room_id else "",
                              status=row.status) for row in rows[:500]],
                truncated=rows.count()>500, capabilities=dict(write=user.groups.filter(name="Financial Manager").exists()), notice=NOTICE)
