"""Read-only, property-scoped procurement intelligence; never place purchases."""
from bisect import bisect_left
from collections import defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.conf import settings
from django.db.models import F, Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.serializers import TECHNICAL_ROLE_NAMES
from apps.materials_control.intelligence_reports import report_scope
from apps.materials_control.supplier_intelligence import (
    _scoped_lines, build_supplier_intelligence,
)
from apps.procurement.models import PurchaseOrderItem, RequisitionItem, VendorQuotationItem
from core.combined_workspace import branch_sector, effective_modules
from core.constants.choices import POStatus, PRStatus


ZERO = Decimal("0")
UNIT = Decimal("0.0001")
PERCENT = Decimal("0.01")
ALLOWED_ROLES = {"Cost Controller", "Procurement Manager"}
OPEN_REQUESTS = (
    PRStatus.SUBMITTED, PRStatus.HOD_APPROVED, PRStatus.PROCUREMENT_APPROVED,
    PRStatus.FINANCE_APPROVED, PRStatus.DIRECTOR_APPROVED, PRStatus.APPROVED,
    PRStatus.PARTIALLY_ORDERED,
)
UNSENT_ORDERS = (POStatus.DRAFT, POStatus.PENDING_APPROVAL, POStatus.APPROVED)


class CanViewProcurementSupplierIntelligence(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        if (not user or not user.is_authenticated or not user.is_active or user.is_superuser
                or user.account_type != "employee" or user.must_change_password):
            return False
        roles = set(user.groups.values_list("name", flat=True))
        if not (roles & ALLOWED_ROLES) or any(role.lower() in TECHNICAL_ROLE_NAMES for role in roles):
            return False
        employee = getattr(user, "employee_profile", None)
        if not employee or not employee.is_active or not employee.branch_id:
            return False
        if not employee.branch.is_active or not employee.department_id or not employee.department.is_active:
            return False
        if getattr(settings, "AXIS_DEPLOYMENT_PROFILE", "") == "combined":
            if branch_sector(employee.branch_id) not in {"hospitality", "retail"}:
                return False
        modules = effective_modules(user)
        return modules is None or "core" in modules


def _threshold(raw):
    try:
        value = Decimal(str(raw))
        # Restrict precision and range, including NaN/Infinity. Default comes from the view.
        if not value.is_finite() or not ZERO <= value <= Decimal("100") or value.as_tuple().exponent < -2:
            raise ValueError
    except (ValueError, InvalidOperation):
        raise ValidationError({"threshold_pct": "Enter a percentage from 0 to 100 (up to two decimal places)."})
    return value


def _render(value, places=UNIT):
    return str(value.quantize(places, rounding=ROUND_HALF_UP)) if value is not None else None


def _currency(value):
    return (value or "").strip().upper()


def _is_positive(value):
    return value is not None and value > ZERO


def _line_rate(line):
    # Read stored approved quantity/base quantity. Never recompute historical
    # conversions using today's editable article catalogue or apply guessed VAT.
    quantity, base, cost = line.approved_quantity, line.approved_base_quantity, line.unit_cost
    return quantity * cost / base if all(_is_positive(v) for v in (quantity, base, cost)) else None


def _candidate(*, source_type, reference, requisition, supplier, item, recorded_at, price, issue=None):
    unit = item.base_unit
    currency = _currency(requisition.currency)
    if not currency or currency == "UNSPECIFIED":
        issue = "Currency is not recorded."
    if not unit:
        issue = "Article base unit is not configured."
    return {
        "key": (requisition.branch_id, supplier.pk, item.pk, currency),
        "recorded_at": recorded_at,
        "price": price,
        "issue": issue,
        "row": {
            "source_type": source_type,
            "reference": reference,
            "supplier_name": supplier.name,
            "supplier_id": str(supplier.pk),
            "item_name": item.name,
            "item_id": str(item.pk),
            "base_unit": (unit.abbreviation or unit.name) if unit else None,
            "currency": currency or None,
            "recorded_date": timezone.localdate(recorded_at).isoformat() if recorded_at else None,
            "quoted_unit_price": _render(price),
            "baseline_unit_price": None,
            "baseline_order_number": None,
            "baseline_date": None,
            "change_pct": None,
            "flagged": None,
        },
    }


def _quote_candidates(branch_id, start_date, end_date):
    today = timezone.localdate()
    # Only open purchase requests, active vendors and genuine vendor quote lines.
    # Missing validity is surfaced as unknown, expired quotes are not candidates.
    quotes = VendorQuotationItem.objects.filter(
        quotation__requisition__branch_id=branch_id,
        quotation__requisition__status__in=OPEN_REQUESTS,
        quotation__supplier__is_active=True,
        requisition_item__requisition_id=F("quotation__requisition_id"),
        item_id=F("requisition_item__item_id"),
        requisition_item__rejection_reason="",
        updated_at__date__gte=start_date, updated_at__date__lte=end_date,
    ).filter(
        Q(quotation__valid_until__isnull=True) | Q(quotation__valid_until__gte=today)
    ).filter(
        Q(requisition_item__destination_store__isnull=True)
        | Q(requisition_item__destination_store__branch_id=branch_id)
    ).select_related("quotation__requisition", "quotation__supplier", "item__base_unit", "requisition_item")
    for line in quotes.iterator(chunk_size=200):
        req, quote = line.quotation.requisition, line.quotation
        if line.requisition_item.rejected_at is not None or line.requisition_item.rejection_stage:
            continue
        if line.requisition_item.approved_quantity == ZERO:
            continue
        # VendorQuotationItem has no immutable conversion factor. An explicit
        # base-unit quote is comparable; a carton/pallet quote is not silently
        # retro-normalized through mutable master data.
        price = line.unit_price if line.unit_id and line.unit_id == line.item.base_unit_id and _is_positive(line.unit_price) else None
        issue = None
        if price is None:
            issue = "No frozen conversion for this quoted unit or missing price."
        elif not quote.valid_until:
            issue = "Quote validity is not recorded."
        yield _candidate(source_type="vendor_quote",
            reference=req.requisition_number or str(req.pk), requisition=req,
            supplier=quote.supplier, item=line.item, recorded_at=line.updated_at,
            price=price, issue=issue)

    # A stored allocation is also genuine source evidence, but its currency,
    # quote identity, unit and validity must still be demonstrable.
    allocated = RequisitionItem.objects.filter(
        requisition__branch_id=branch_id,
        requisition__status__in=OPEN_REQUESTS,
        procurement_supplier__is_active=True,
        procurement_supplier_price__isnull=False,
        procurement_allocated_at__date__gte=start_date,
        procurement_allocated_at__date__lte=end_date,
        rejected_at__isnull=True, rejection_stage="", rejection_reason="",
    ).filter(
        Q(destination_store__isnull=True) | Q(destination_store__branch_id=branch_id)
    ).select_related("requisition", "procurement_supplier", "procurement_supplier_price", "item__base_unit")
    for line in allocated.iterator(chunk_size=200):
        catalog = line.procurement_supplier_price
        if line.approved_quantity == ZERO:
            continue
        if not catalog.is_active or (
            catalog.quotation_valid_until and catalog.quotation_valid_until < today
        ):
            continue
        price = line.procurement_unit_cost if (
            line.procurement_unit_id and line.procurement_unit_id == line.item.base_unit_id
            and _is_positive(line.procurement_quantity) and _is_positive(line.procurement_unit_cost)
        ) else None
        issue = None
        if catalog.item_id != line.item_id or catalog.supplier_id != line.procurement_supplier_id:
            issue = "Stored allocation does not match its supplier or article."
            price = None
        elif _currency(catalog.currency) != _currency(line.requisition.currency):
            issue = "Quote and requisition currencies do not match."
            price = None
        elif not catalog.quotation_valid_until:
            issue = "Allocated quote validity is not recorded."
        elif price is None:
            issue = "Allocation lacks a frozen base-unit price."
        yield _candidate(source_type="allocated_quote",
            reference=line.requisition.requisition_number or str(line.requisition_id),
            requisition=line.requisition, supplier=line.procurement_supplier,
            item=line.item, recorded_at=line.procurement_allocated_at, price=price, issue=issue)


def _lpo_candidates(branch_id, start_date, end_date):
    rows = PurchaseOrderItem.objects.filter(
        purchase_order__requisition__branch_id=branch_id,
        purchase_order__status__in=UNSENT_ORDERS,
        purchase_order__supplier__is_active=True,
        purchase_order__sent_at__isnull=True,
    ).filter(
        Q(requisition_item__isnull=True) | Q(
            requisition_item__requisition__branch_id=branch_id,
            requisition_item__item_id=F("item_id"),
            requisition_item__requisition__currency=F("purchase_order__requisition__currency"),
        )
    ).filter(
        Q(destination_type=RequisitionItem.DESTINATION_STORE,
          destination_store__branch_id=branch_id, destination_department__isnull=True)
        | Q(destination_type=RequisitionItem.DESTINATION_STORE, destination_store__isnull=True,
            destination_department__isnull=True, purchase_order__store__branch_id=branch_id)
        | Q(destination_type=RequisitionItem.DESTINATION_WORKSPACE,
            destination_department__isnull=False, destination_store__isnull=True)
    ).filter(
        Q(purchase_order__status=POStatus.DRAFT, updated_at__date__gte=start_date, updated_at__date__lte=end_date)
        | Q(purchase_order__status__in=(POStatus.PENDING_APPROVAL, POStatus.APPROVED),
            purchase_order__submitted_for_approval_at__date__gte=start_date,
            purchase_order__submitted_for_approval_at__date__lte=end_date)
    ).select_related("purchase_order__requisition", "purchase_order__supplier", "item__base_unit")
    for line in rows.iterator(chunk_size=200):
        order = line.purchase_order
        recorded_at = line.updated_at if order.status == POStatus.DRAFT else order.submitted_for_approval_at
        if line.approved_quantity == ZERO:
            continue
        price = _line_rate(line)
        yield _candidate(source_type="unsent_lpo", reference=order.lpo_number or order.po_number,
            requisition=order.requisition, supplier=order.supplier, item=line.item,
            recorded_at=recorded_at, price=price,
            issue=None if price is not None else "Missing positive stored quantity, base quantity or price.")


def _baseline_histories(candidates, branch_id):
    keys = {c["key"] for c in candidates if c["price"] is not None and not c["issue"] and c["recorded_at"]}
    if not keys:
        return {}
    cutoff = max(c["recorded_at"] for c in candidates if c["key"] in keys and c["recorded_at"])
    rows = _scoped_lines([branch_id]).filter(
        purchase_order__sent_at__lt=cutoff,
        purchase_order__supplier_id__in={key[1] for key in keys},
        item_id__in={key[2] for key in keys},
    ).filter(
        Q(requisition_item__isnull=True) | Q(
            requisition_item__item_id=F("item_id"),
            requisition_item__requisition__currency=F("purchase_order__requisition__currency"),
        )
    ).order_by("purchase_order__sent_at", "purchase_order_id", "item_id", "pk")
    histories = defaultdict(list)
    for line in rows.iterator(chunk_size=300):
        order = line.purchase_order
        key = (branch_id, order.supplier_id, line.item_id, _currency(order.requisition.currency))
        if key not in keys:
            continue
        quantity, base, cost = line.approved_quantity, line.approved_base_quantity, line.unit_cost
        if quantity == ZERO:
            continue
        # Do not compare a partial snapshot of a multi-line LPO when another
        # line contributing to the same item lacks frozen cost evidence.
        history = histories[key]
        if not history or history[-1]["order_id"] != order.pk:
            history.append({"order_id": order.pk, "number": order.lpo_number or order.po_number,
                            "sent_at": order.sent_at, "base": ZERO, "value": ZERO, "valid": True})
        record = history[-1]
        if not all(_is_positive(v) for v in (quantity, base, cost)):
            record["valid"] = False
        else:
            record["base"] += base
            record["value"] += quantity * cost
    return {
        key: ([r["sent_at"] for r in snapshots if r["valid"] and r["base"] > ZERO],
              [r for r in snapshots if r["valid"] and r["base"] > ZERO])
        for key, snapshots in histories.items()
    }


def _variance_rows(candidates, histories, threshold):
    rows = []
    for candidate in candidates:
        row = candidate["row"]
        problem = candidate["issue"]
        stamp = candidate["recorded_at"]
        price = candidate["price"]
        if not problem and price is not None and stamp:
            dates, snapshots = histories.get(candidate["key"], ([], []))
            index = bisect_left(dates, stamp) - 1
            if index >= 0:
                baseline = snapshots[index]
                prior = baseline["value"] / baseline["base"]
                change = (price - prior) * Decimal("100") / prior
                row.update(
                    baseline_unit_price=_render(prior),
                    baseline_order_number=baseline["number"],
                    baseline_date=timezone.localdate(baseline["sent_at"]).isoformat(),
                    change_pct=_render(change, PERCENT),
                    flagged=change > ZERO and change >= threshold,
                    evidence_status="comparable",
                    note="Ex-VAT base-unit price; positive increases are advisory, not a purchasing decision.",
                )
            else:
                problem = "No earlier comparable issued LPO for this supplier, article and currency in this property."
        if row["change_pct"] is None:
            row.update(evidence_status="unknown", note=problem or "Missing price capture timestamp or unit price.")
        rows.append(row)
    rows.sort(key=lambda r: (not bool(r["flagged"]),
                             -(Decimal(r["change_pct"]) if r["change_pct"] is not None else ZERO),
                             r["reference"], r["item_name"], r["source_type"]))
    return rows


class ProcurementSupplierIntelligenceView(APIView):
    """A property-scoped advisory report; no mutations or automatic decisions."""
    permission_classes = [CanViewProcurementSupplierIntelligence]

    def get(self, request):
        scope = report_scope(request, False)
        if not scope["branch_ids"]:
            raise PermissionDenied("Select your assigned property.")
        threshold = _threshold(request.query_params.get("threshold_pct", "10"))
        branch_id = scope["branch_ids"][0]
        report = build_supplier_intelligence(**scope)
        candidates = list(_quote_candidates(branch_id, scope["start_date"], scope["end_date"]))
        candidates.extend(_lpo_candidates(branch_id, scope["start_date"], scope["end_date"]))
        report["quote_variances"] = _variance_rows(candidates, _baseline_histories(candidates, branch_id), threshold)
        report["threshold_pct"] = _render(threshold, PERCENT)
        for change in report["price_changes"]:
            value = Decimal(change["change_pct"])
            change["flagged"] = value > ZERO and value >= threshold
        report["notes"].extend([
            "Current, non-expired vendor quote/allocated quote lines and unsent LPO price snapshots recorded within the selected dates; not a historical reconstruction of open requests.",
            "Compare prices only against a strictly earlier comparable issued LPO in the assigned property, same supplier, article and currency; ex-VAT with frozen LPO quantity conversions. Quote/allocated unit conversion is not frozen, so non-base-unit quotes are reported as unknown rather than using today's catalogue conversion.",
            "Only increases meeting the chosen threshold are flagged. Missing validity, currency, price or historical evidence stays unknown, not zero; an alert is advisory only. No order, message, approval or stock movement is created.",
        ])
        return Response(report)
