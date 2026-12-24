"""Advisory replenishment forecasts. This module never writes stock or purchasing documents."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal, ROUND_CEILING

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db.models import Q, Sum
from django.utils import timezone

from apps.employees.models import Employee
from apps.inventory.models import (
    InventoryBalance, InventoryBatch, ReorderRule, StockLedger,
    StoreKeeperAssignment, StoreLocation, SupplierItemPrice,
)
from apps.procurement.models import PurchaseOrderItem, RequisitionItem
from core.constants.choices import (
    GoodsReceiptStatus, ItemBusinessType, LedgerReferenceType, POStatus, PRStatus,
)

ZERO = Decimal("0")
UNIT = Decimal("0.0001")
LOOKBACK = 28
CONTROL_ROLES = {"Cost Controller", "Procurement Manager", "Purchasing Manager", "Purchasing Officer"}
ESCALATION_ROLE = "General Manager"
ISSUED = (POStatus.ISSUED, POStatus.PARTIALLY_RECEIVED, POStatus.RECEIVED)
OPEN_REQUESTS = (
    PRStatus.DRAFT, PRStatus.SUBMITTED, PRStatus.RETURNED, PRStatus.HOD_APPROVED,
    PRStatus.PROCUREMENT_APPROVED, PRStatus.FINANCE_APPROVED, PRStatus.DIRECTOR_APPROVED,
    PRStatus.APPROVED, PRStatus.PARTIALLY_ORDERED,
)
CONSUMPTION = (LedgerReferenceType.STOCK_ISSUE, LedgerReferenceType.SALE, LedgerReferenceType.POS_DEPLETION)
RECOVERIES = (LedgerReferenceType.STORE_RETURN, LedgerReferenceType.RETAIL_RETURN)


def _label(value):
    return format(value.quantize(UNIT), "f").rstrip("0").rstrip(".") or "0"


@dataclass(frozen=True)
class Forecast:
    critical: bool
    projected: Decimal
    timely: Decimal
    additional: Decimal


def forecast(*, today, available, daily, minimum, target, lead_days, arrivals, pipeline):
    """Check projected stock before each arrival, not just total inbound stock."""
    due = today + timedelta(days=lead_days)
    running = available
    critical = available <= ZERO and (daily > ZERO or minimum > ZERO or target > ZERO)
    timely = ZERO
    cursor = today
    for arrival, quantity in sorted(arrivals):
        if not today <= arrival <= due:
            continue
        running -= daily * (arrival - cursor).days
        if running < ZERO:
            critical = True
        running += quantity
        timely += quantity
        cursor = arrival
    running -= daily * (due - cursor).days
    critical = critical or running < ZERO
    if not critical and (running > minimum or (timely > ZERO and running >= minimum)):
        return None
    additional = max(ZERO, target - running - pipeline).quantize(UNIT, rounding=ROUND_CEILING)
    return Forecast(critical, running, timely, additional)


def _store_ids(employee):
    if not employee or not employee.is_active or not employee.user.is_active:
        return StoreLocation.objects.none()
    roles = set(employee.user.groups.values_list("name", flat=True))
    scope = Q(pk__in=[])
    if "Store Keeper" in roles:
        assignment_scope = Q(keeper_assignments__employee=employee, keeper_assignments__is_active=True)
        if employee.branch_id:
            assignment_scope &= Q(branch_id=employee.branch_id)
        scope |= assignment_scope
    if roles & (CONTROL_ROLES | {ESCALATION_ROLE}) and employee.branch_id:
        # Deliberately branch-scoped. No fallback to every branch for unassigned staff.
        scope |= Q(branch_id=employee.branch_id)
    return StoreLocation.objects.filter(scope, is_active=True, is_virtual_transit=False,
                                        branch__is_active=True).distinct()


def _store_forecasts(store, today):
    balances = {row.item_id: row for row in InventoryBalance.objects.filter(
        store=store, item__is_active=True,
        item__business_type__in=(ItemBusinessType.CONSUMABLE_EXPENSE, ItemBusinessType.RESALE_REVENUE),
    ).select_related("item__base_unit")}
    rules = list(ReorderRule.objects.filter(
        Q(store=store) | Q(store__isnull=True, item_id__in=balances),
        is_active=True, item__is_active=True,
        item__business_type__in=(ItemBusinessType.CONSUMABLE_EXPENSE, ItemBusinessType.RESALE_REVENUE),
    ).select_related("item__base_unit").order_by("created_at", "pk"))
    by_item = {}
    for rule in rules:
        # A store-specific rule always wins; oldest default is deterministic for legacy duplicates.
        if rule.item_id not in by_item or rule.store_id:
            by_item[rule.item_id] = rule
    items = {key: value.item for key, value in balances.items()}
    items.update({key: value.item for key, value in by_item.items()})
    if not items:
        return
    usage = defaultdict(lambda: ZERO)
    for row in StockLedger.objects.filter(
        store=store, item_id__in=items, reference_type__in=CONSUMPTION + RECOVERIES,
    ).with_accounting_date().filter(
        accounting_date__gte=today - timedelta(days=LOOKBACK), accounting_date__lt=today,
    ).order_by().values("item_id").annotate(out=Sum("quantity_out"), incoming=Sum("quantity_in")):
        usage[row["item_id"]] = max(ZERO, (row["out"] or ZERO) - (row["incoming"] or ZERO)) / LOOKBACK
    expired = {row["item_id"]: row["exp"] for row in InventoryBatch.objects.filter(
        store=store, item_id__in=items, expiry_date__lt=today, remaining_quantity__gt=ZERO,
    ).order_by().values("item_id").annotate(exp=Sum("remaining_quantity"))}
    prices = defaultdict(list)
    for price in SupplierItemPrice.objects.filter(
        item_id__in=items, is_active=True, supplier__is_active=True, effective_from__lte=today,
    ).filter(Q(quotation_valid_until__isnull=True) | Q(quotation_valid_until__gte=today)):
        prices[price.item_id].append(price)

    # Only issued orders are expected deliveries. Direct-to-workspace receipts never cover a store.
    orders = PurchaseOrderItem.objects.filter(
        Q(destination_store=store) | Q(destination_store__isnull=True, purchase_order__store=store),
        destination_type=RequisitionItem.DESTINATION_STORE, item_id__in=items,
        purchase_order__status__in=ISSUED,
    ).select_related("purchase_order", "item").prefetch_related("receipt_items__goods_receipt__inspection")
    receipts = defaultdict(list)
    for line in orders:
        if line.approved_base_quantity <= ZERO:
            continue
        posted = ZERO
        unposted = ZERO
        for receipt in line.receipt_items.all():
            if receipt.store_id != store.pk or receipt.goods_receipt.status not in (
                GoodsReceiptStatus.RECEIVED, GoodsReceiptStatus.INSPECTED, GoodsReceiptStatus.POSTED,
            ):
                continue
            # Quantity rejected at inspection is released for replacement; never count it twice.
            amount = max(ZERO, receipt.committed_purchase_quantity * line.conversion_factor)
            if receipt.inventory_changes_applied:
                posted += amount
            else:
                unposted += amount
        remaining = max(ZERO, line.approved_base_quantity - posted)
        unposted = min(remaining, unposted)
        due = (line.purchase_order.expected_date or line.purchase_order.delivery_due_date
               if line.purchase_order.status != POStatus.RECEIVED else None)
        if unposted:
            receipts[line.item_id].append((None, unposted))
        if remaining > unposted:
            receipts[line.item_id].append((due, remaining - unposted))

    # A pending requisition is not guaranteed supply, but staff must review it before duplicating it.
    requests = defaultdict(lambda: ZERO)
    for line in RequisitionItem.objects.filter(
        Q(destination_store=store) | Q(destination_store__isnull=True, requisition__source_store_requisition__store=store),
        destination_type=RequisitionItem.DESTINATION_STORE, item_id__in=items,
        requisition__status__in=OPEN_REQUESTS,
    ).select_related("item", "unit").prefetch_related("purchase_order_items__purchase_order"):
        if requests[line.item_id] is None:
            continue
        try:
            ordered = sum((po.approved_base_quantity for po in line.purchase_order_items.all()
                           if po.purchase_order.status in ISSUED), ZERO)
            requests[line.item_id] += max(ZERO, line.approved_base_quantity - ordered)
        except ValidationError:
            # Legacy unit metadata is not trustworthy. Do not guess a quantity.
            # Surface a review-only alert below rather than suggest a duplicate purchase.
            requests[line.item_id] = None
    for item_id, item in items.items():
        balance, rule = balances.get(item_id), by_item.get(item_id)
        minimum = rule.minimum_level if rule else (
            balance.reorder_level if balance and balance.reorder_level > ZERO else item.reorder_level
        )
        daily = usage[item_id]
        if not rule and minimum <= ZERO and daily <= ZERO:
            continue
        physical = balance.quantity_in_stock if balance else ZERO
        available = balance.available_quantity if balance else ZERO
        # Conservative: expired lots are not usable, even before formal quarantine.
        available = max(ZERO, available - (expired.get(item_id) or ZERO))
        candidates = prices[item_id]
        preferred = [p for p in candidates if rule and p.supplier_id == rule.preferred_supplier_id]
        configured = [p.lead_time_days for p in (preferred or candidates) if p.lead_time_days > 0]
        lead_days = min(365, max(configured)) if configured else 1
        target = item.maximum_level
        if target is None or target < minimum:
            target = minimum + (rule.reorder_quantity if rule else max(daily, Decimal("1")))
        due = today + timedelta(days=lead_days)
        arrivals = [(day, qty) for day, qty in receipts[item_id] if day and today <= day <= due]
        uncertain = sum((qty for day, qty in receipts[item_id] if not day or not today <= day <= due), ZERO)
        pending = requests[item_id]
        result = forecast(today=today, available=available, daily=daily, minimum=minimum,
                          target=target, lead_days=lead_days, arrivals=arrivals,
                          pipeline=uncertain + (pending or ZERO))
        if result is None:
            continue
        if not result.critical and result.additional == ZERO and not uncertain and not pending and result.projected >= minimum:
            continue
        unit = (item.base_unit.abbreviation or item.base_unit.name) if item.base_unit_id else item.unit
        pending_text = _label(pending) if pending is not None else "unknown (review unit setup)"
        proposal = _label(result.additional) if pending is not None else "review required"
        title = ("Critical shortage" if result.critical else "Purchase needed") + f": {item.name}"
        message = (
            f"{store.name} ({store.branch.name}) · forecast {today:%d %b %Y}. "
            f"Physical {_label(physical)}, usable estimate {_label(available)}, minimum {_label(minimum)} {unit}. "
            f"Average daily outflow {_label(daily)} {unit} over the last {LOOKBACK} completed days; "
            f"lead time {lead_days} day(s)" + (" (supplier catalogue)" if configured else " (assumed; confirm with Procurement)") +
            f". Expected within lead time {_label(result.timely)}, other outstanding/unposted "
            f"{_label(uncertain)}, pending requisitions {pending_text} {unit}. "
            f"Projected stock at lead time {_label(result.projected)} {unit}. "
            f"Suggested additional quantity: {proposal} {unit}. "
            "Check actual usable stock, existing requisitions, receiving and delivery dates first. "
            "Only an authorized officer may manually initiate or approve a purchase; nothing has been ordered."
        )
        yield item_id, result.critical, title[:255], message


def sync_replenishment_notifications_for_employee(employee, *, forecasts=None):
    """Called by the existing inbox or a dedicated tenant's scheduled management command."""
    if (not settings.INVENTORY_REPLENISHMENT_ALERTS_ENABLED or not employee
            or not employee.is_active or not employee.user.is_active):
        return []
    from apps.notifications.services import notify_employee

    today = timezone.localdate()
    roles = set(employee.user.groups.values_list("name", flat=True))
    management_only = not (roles & (CONTROL_ROLES | {"Store Keeper"}))
    notifications = []
    for store in _store_ids(employee).select_related("branch"):
        if forecasts is None:
            rows = _store_forecasts(store, today)
        else:
            if store.pk not in forecasts:
                forecasts[store.pk] = list(_store_forecasts(store, today))
            rows = forecasts[store.pk]
        for item_id, critical, title, message in rows:
            # GM sees urgent exceptions only, not routine buying suggestions.
            if management_only and not critical:
                continue
            # Immediate warning, immediate escalation when critical; bounded reminders.
            iso = today.isocalendar()
            bucket = today.isoformat() if critical else f"{iso.year}-W{iso.week:02}"
            severity = "critical" if critical else "warning"
            alert = notify_employee(
                employee, title=title, message=message,
                deduplication_key=f"purchase-needed:{store.pk}:{item_id}:{severity}:{bucket}",
            )
            if alert:
                # Refresh advisory numbers within the same reminder without unreading it.
                if alert.message != message or alert.title != title:
                    alert.message, alert.title = message, title
                    alert.save(update_fields=("message", "title", "updated_at"))
                notifications.append(alert)
    return notifications


def sync_all_replenishment_notifications():
    if not settings.INVENTORY_REPLENISHMENT_ALERTS_ENABLED:
        return 0
    employees = Employee.objects.select_related("user").filter(
        is_active=True, user__is_active=True,
        user__groups__name__in=CONTROL_ROLES | {ESCALATION_ROLE, "Store Keeper"},
    ).distinct()
    forecasts = {}
    return sum(len(sync_replenishment_notifications_for_employee(employee, forecasts=forecasts))
               for employee in employees)
