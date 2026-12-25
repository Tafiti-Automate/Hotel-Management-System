"""Read-only procurement backlog and issued commitment analysis.

Current backlog is independent of the historical LPO issue-date cohort.
No purchase, approval, receipt, notification or financial state is changed.
"""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Exists, OuterRef, Prefetch, Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.serializers import TECHNICAL_ROLE_NAMES
from apps.approvals.models import ApprovalWorkflow, PurchaseOrderApprovalWorkflow
from apps.materials_control.intelligence_reports import report_scope
from apps.materials_control.supplier_intelligence import _scoped_lines, _due
from apps.procurement.models import (
    PurchaseOrder, PurchaseOrderItem, PurchaseRequisition, RequisitionItem,
)
from core.combined_workspace import branch_sector, effective_modules
from core.constants.choices import ApprovalStatus, POStatus, PRStatus

ALLOWED_ROLES = {"Cost Controller", "Procurement Manager"}
ZERO = Decimal("0")
CENT = Decimal("0.01")
ISSUED = (POStatus.ISSUED, POStatus.PARTIALLY_RECEIVED, POStatus.RECEIVED)
LIVE_ORDERS = (POStatus.DRAFT, POStatus.PENDING_APPROVAL, POStatus.APPROVED, *ISSUED)
PENDING_REQUEST_APPROVAL = (
    PRStatus.SUBMITTED, PRStatus.HOD_APPROVED, PRStatus.PROCUREMENT_APPROVED,
    PRStatus.FINANCE_APPROVED, PRStatus.DIRECTOR_APPROVED,
)
SOURCING = (PRStatus.APPROVED, PRStatus.PARTIALLY_ORDERED, PRStatus.PARTIALLY_RECEIVED)


def _allowed_branch(request):
    user = request.user
    roles = set(user.groups.values_list("name", flat=True))
    employee = getattr(user, "employee_profile", None)
    if (
        not user.is_active or user.is_superuser or user.account_type != "employee"
        or user.must_change_password or not roles.intersection(ALLOWED_ROLES)
        or any(role.lower() in TECHNICAL_ROLE_NAMES for role in roles)
        or not employee or not employee.is_active or not employee.department.is_active
        or not employee.branch_id or not employee.branch.is_active
    ):
        raise PermissionDenied("This report requires an active Cost Controller or Procurement Manager assigned to a property.")
    modules = effective_modules(user)
    if modules is not None and "core" not in modules:
        raise PermissionDenied("The shared procurement module is not enabled for your property.")
    if (
        getattr(settings, "AXIS_DEPLOYMENT_PROFILE", "") == "combined"
        and branch_sector(employee.branch_id) not in {"hospitality", "retail"}
    ):
        raise PermissionDenied("Your operating property is not configured.")
    requested = request.query_params.get("branch")
    if requested and requested != str(employee.branch_id):
        raise PermissionDenied("This report is limited to your current operating property.")
    return employee.branch_id


def _branch_requests(branch_id):
    # Exclude contradictory source routing rather than expose records or names
    # from a different branch. Missing store routing can still be a draft task.
    foreign_lines = RequisitionItem.objects.filter(
        requisition_id=OuterRef("pk"), destination_store__isnull=False,
    ).exclude(destination_store__branch_id=branch_id)
    return PurchaseRequisition.objects.filter(branch_id=branch_id).filter(
        Q(source_store_requisition__store__isnull=True)
        | Q(source_store_requisition__store__branch_id=branch_id)
    ).filter(~Exists(foreign_lines))


def _branch_orders(branch_id):
    foreign_sources = PurchaseRequisition.objects.filter(
        consolidated_purchase_orders=OuterRef("pk"),
    ).exclude(pk__in=_branch_requests(branch_id).values("pk"))
    foreign_line_sources = PurchaseOrderItem.objects.filter(
        purchase_order_id=OuterRef("pk"), requisition_item__isnull=False,
    ).exclude(requisition_item__requisition_id__in=_branch_requests(branch_id).values("pk"))
    foreign_destinations = PurchaseOrderItem.objects.filter(
        purchase_order_id=OuterRef("pk"), destination_store__isnull=False,
    ).exclude(destination_store__branch_id=branch_id)
    return PurchaseOrder.objects.filter(
        requisition_id__in=_branch_requests(branch_id).values("pk"),
    ).filter(
        Q(store__isnull=True) | Q(store__branch_id=branch_id)
    ).filter(~Exists(foreign_sources), ~Exists(foreign_line_sources), ~Exists(foreign_destinations))


def _timestamp(value, now):
    # Future or impossible evidence is unknown, not zero days waiting.
    if value is None or value > now:
        return None
    return value


def _age_row(reference, stage, owner, waiting_since, now, detail, due_date=None):
    since = _timestamp(waiting_since, now)
    today = timezone.localdate(now)
    return {
        "reference": reference,
        "stage": stage,
        "owner": owner,
        "waiting_since": since.isoformat() if since else None,
        "waiting_days": (now - since).days if since else None,
        "due_date": due_date.isoformat() if due_date else None,
        "past_due": (due_date < today) if due_date else None,
        "detail": detail,
    }


def _current_approval(steps, submitted, now, branch_id):
    """First genuinely actionable pending step and its recorded activation."""
    since = _timestamp(submitted, now)
    for step in steps:
        if step.status in (ApprovalStatus.APPROVED, ApprovalStatus.SKIPPED):
            # Missing predecessor decision date means stage age is unknown.
            stamp = _timestamp(step.decided_at, now)
            since = stamp if stamp and (since is None or stamp >= since) else None
            continue
        if step.status != ApprovalStatus.PENDING:
            break
        owner = None
        if getattr(step, "approver_role_id", None):
            owner = step.approver_role.name
        elif step.approver_id and step.approver.branch_id == branch_id:
            if step.approver.is_active and step.approver.user.is_active:
                owner = step.approver.designation or "Assigned branch approver"
        return (
            owner or "Approval assignment to verify",
            since,
            step.stage_name or f"Approval stage {step.stage}",
        )
    return ("Approval route to verify", None, "No actionable approval stage confirmed")


def _remaining_sourcing(lines):
    """Do not duplicate a requisition already covered by an active LPO.

    Return unresolved line count and whether a quantity could not be verified.
    Current requisition units are used only to estimate open workflow, never
    to revalue historic issued lines.
    """
    remaining = 0
    unknown = not bool(lines)
    for line in lines:
        try:
            approved = line.approved_base_quantity
            orders = line.scoped_active_orders
            if any(entry.approved_quantity > ZERO and entry.approved_base_quantity <= ZERO for entry in orders):
                unknown = True
                continue
            covered = sum((entry.approved_base_quantity for entry in orders), ZERO)
            if approved > covered:
                remaining += 1
        except (DjangoValidationError, TypeError, ArithmeticError):
            unknown = True
    return remaining, unknown


def build_bottlenecks(branch_id, now):
    branch_orders = _branch_orders(branch_id)
    active_lines = PurchaseOrderItem.objects.filter(
        purchase_order_id__in=branch_orders.values("pk"),
        purchase_order__status__in=LIVE_ORDERS,
    )
    request_lines = RequisitionItem.objects.select_related("item", "unit").prefetch_related(
        Prefetch("purchase_order_items", queryset=active_lines, to_attr="scoped_active_orders"),
    )
    requisitions = _branch_requests(branch_id).filter(
        status__in=(*PENDING_REQUEST_APPROVAL, PRStatus.RETURNED, *SOURCING),
    ).prefetch_related(
        Prefetch("approval_workflow", queryset=ApprovalWorkflow.objects.select_related(
            "approver__user",
        ).order_by("stage"), to_attr="recorded_approvals"),
        Prefetch("items", queryset=request_lines, to_attr="scoped_lines"),
    )
    rows = []
    for req in requisitions.iterator(chunk_size=200):
        reference = req.requisition_number
        if req.status in PENDING_REQUEST_APPROVAL:
            owner, since, step = _current_approval(req.recorded_approvals, req.submitted_at, now, branch_id)
            rows.append(_age_row(reference, "Requisition approval", owner, since, now, step))
        elif req.status == PRStatus.RETURNED:
            rows.append(_age_row(reference, "Requisition correction", "Requester", req.returned_at, now,
                                 "Returned for correction; resubmission required"))
        else:
            outstanding, unknown = _remaining_sourcing(req.scoped_lines)
            if not outstanding and not unknown:
                continue
            detail = f"{outstanding} approved line(s) still need LPO allocation." if outstanding else ""
            if unknown:
                detail = (detail + " Quantity evidence is incomplete; verify before ordering.").strip()
            # Approval starts the sourcing clock; partial ordering does not
            # reset the time remaining demand has been waiting.
            rows.append(_age_row(reference, "Sourcing", "Procurement", req.approved_at, now, detail))
    orders = branch_orders.filter(
        status__in=(POStatus.DRAFT, POStatus.PENDING_APPROVAL, POStatus.APPROVED,
                    POStatus.ISSUED, POStatus.PARTIALLY_RECEIVED),
    ).prefetch_related(
        Prefetch("approval_workflow", queryset=PurchaseOrderApprovalWorkflow.objects.select_related(
            "approver__user", "approver_role",
        ).order_by("stage"), to_attr="recorded_approvals"),
    )
    for order in orders.iterator(chunk_size=200):
        ref = order.lpo_number or order.po_number
        if order.status == POStatus.DRAFT:
            rows.append(_age_row(ref, "LPO preparation", "Procurement", order.created_at, now,
                                 "Draft LPO awaiting submission for approval"))
        elif order.status == POStatus.PENDING_APPROVAL:
            owner, since, step = _current_approval(order.recorded_approvals, order.submitted_for_approval_at, now, branch_id)
            rows.append(_age_row(ref, "LPO approval", owner, since, now, step))
        elif order.status == POStatus.APPROVED:
            rows.append(_age_row(ref, "LPO release", "Procurement", order.approved_at, now,
                                 "Approved LPO awaiting controlled release"))
        else:
            sent = _timestamp(order.sent_at, now)
            due = _due(order) if sent else None
            stage = "Partial delivery" if order.status == POStatus.PARTIALLY_RECEIVED else "Delivery pending"
            detail = (
                "Partial delivery recorded; remaining quantity is outstanding. "
                if order.status == POStatus.PARTIALLY_RECEIVED else
                "Issued LPO awaiting delivery. "
            ) + "Waiting time is measured from the recorded LPO release."
            rows.append(_age_row(ref, stage, "Supplier / Receiving", sent, now, detail, due))
    return sorted(rows, key=lambda row: (
        row["past_due"] is not True,
        row["waiting_days"] is None,
        -(row["waiting_days"] or 0),
        row["reference"],
    ))


def _money(value):
    return str(value.quantize(CENT, rounding=ROUND_HALF_UP))


def build_commitments(branch_id, start_date, end_date, now):
    # Same authoritative issued-line and destination scope as supplier delivery
    # analytics, with additional exclusion of ambiguous mixed-branch orders.
    branch_orders = _branch_orders(branch_id)
    cohort = PurchaseOrderItem.objects.filter(
        purchase_order__requisition__branch_id=branch_id,
        purchase_order__status__in=ISSUED,
        purchase_order__sent_at__date__gte=start_date,
        purchase_order__sent_at__date__lte=end_date,
        purchase_order__sent_at__lte=now,
    )
    lines = _scoped_lines([branch_id]).filter(
        purchase_order_id__in=branch_orders.values("pk"),
        purchase_order__sent_at__date__gte=start_date,
        purchase_order__sent_at__date__lte=end_date,
        purchase_order__sent_at__lte=now,
    ).select_related(
        "requisition_item__requisition__department",
        "purchase_order__requisition__department",
    ).order_by("pk")
    excluded = cohort.count() - lines.count()
    bucket = lambda: defaultdict(lambda: [ZERO, 0])
    departments, suppliers, periods, currencies = bucket(), bucket(), bucket(), bucket()
    missing_costs = missing_currency = unknown_department = 0
    for line in lines.iterator(chunk_size=300):
        quantity, base = line.approved_quantity, line.approved_base_quantity
        if quantity == ZERO and base == ZERO:
            continue  # rejected line, no commitment
        if not quantity or quantity <= ZERO or not base or base <= ZERO or not line.unit_cost or line.unit_cost <= ZERO:
            missing_costs += 1
            continue
        order = line.purchase_order
        source = line.requisition_item.requisition if line.requisition_item_id else order.requisition
        currency = (order.requisition.currency or "").strip().upper()
        source_currency = (source.currency or "").strip().upper()
        if not currency or currency == "UNSPECIFIED" or (source_currency and source_currency != currency):
            missing_currency += 1
            continue
        # Preserve exact additive reconciliation; round each historic approved
        # line once, then group those same cents in every dimension.
        amount = (quantity * line.unit_cost).quantize(CENT, rounding=ROUND_HALF_UP)
        department = source.department
        if department is None:
            unknown_department += 1
        month = timezone.localdate(order.sent_at).strftime("%Y-%m")
        keys = (
            (departments, (str(department.pk) if department else None, department.name if department else "Department not recorded", currency)),
            (suppliers, (str(order.supplier_id), order.supplier.name, currency)),
            (periods, (month, month, currency)),
            (currencies, currency),
        )
        for group, key in keys:
            group[key][0] += amount
            group[key][1] += 1

    def render(groups):
        return [
            {"id": key[0], "label": key[1], "currency": key[2], "amount": _money(value[0]), "lines": value[1]}
            for key, value in sorted(groups.items(), key=lambda entry: (entry[0][2], entry[0][1], str(entry[0][0])))
        ]

    return {
        "by_department": render(departments),
        "by_supplier": render(suppliers),
        "by_period": render(periods),
        "by_currency": [
            {"currency": currency, "amount": _money(value[0]), "lines": value[1]}
            for currency, value in sorted(currencies.items())
        ],
        "missing_line_costs": missing_costs,
        "missing_currency_lines": missing_currency,
        "unknown_department_lines": unknown_department,
        "excluded_unconfirmed_lines": excluded,
    }


class ProcurementWorkflowIntelligenceView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        branch_id = _allowed_branch(request)
        scope = report_scope(request, False)
        start, end = scope["start_date"], scope["end_date"]
        now = timezone.now()
        return Response({
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "as_of": timezone.localdate(now).isoformat(),
            "bottlenecks": build_bottlenecks(branch_id, now),
            "spend": build_commitments(branch_id, start, end, now),
            "notes": [
                "Bottlenecks show the current operating property's open records as of today, regardless of the selected historical date range.",
                "Waiting days are complete elapsed days from recorded stage evidence; missing evidence stays unknown. Only recorded LPO delivery dates or captured supplier lead times determine past-due status; no approval SLA is assumed.",
                "Commitments are approved purchase-unit quantities multiplied by their issued ex-VAT LPO unit cost, rounded per line and grouped by release month, source requisition department and supplier. This is not actual invoice value, cash paid or accounting expense.",
                "Each currency is separate. Missing cost/currency or ambiguous routing excludes a line from priced totals and is counted separately. Unrecorded requesting department remains explicitly unknown.",
                "Only currently issued, partially received or received LPOs released in the selected range are counted. This is not a retrospective reconstruction of historic document states.",
            ],
        })
