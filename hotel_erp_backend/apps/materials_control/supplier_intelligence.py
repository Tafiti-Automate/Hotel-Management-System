"""Branch-scoped purchasing performance, based on issued line and GRN evidence.

This report is observational: it never creates or modifies financial, stock,
procurement, notification or supplier records. A date range selects issued LPO
lines; receipt evidence is cut off at the end date. Monetary figures are
exclusive of VAT, separated by currency, and are not accounts payable.
"""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import F, Prefetch, Q
from django.utils import timezone

from apps.procurement.models import GoodsInspectionItem, GoodsReceiptItem, PurchaseOrderItem, RequisitionItem
from core.constants.choices import GoodsReceiptStatus, POStatus

ZERO = Decimal("0")
MONEY = Decimal("0.01")
UNIT = Decimal("0.0001")
ISSUED = (POStatus.ISSUED, POStatus.PARTIALLY_RECEIVED, POStatus.RECEIVED)
RECORDED = (GoodsReceiptStatus.RECEIVED, GoodsReceiptStatus.INSPECTED, GoodsReceiptStatus.POSTED)


def _number(value, places=MONEY):
    return str(value.quantize(places, rounding=ROUND_HALF_UP))


def _pct(numerator, denominator):
    return _number(numerator * Decimal("100") / denominator) if denominator > ZERO else None


def _date_of(timestamp):
    return timezone.localdate(timestamp) if timestamp else None


def _scoped_lines(branch_ids):
    # The primary LPO, source requisition (where present) and receiving store
    # must agree on branch. Legacy/mixed-branch documents without unambiguous
    # provenance are not attributed to any branch by this report.
    return PurchaseOrderItem.objects.filter(
        purchase_order__requisition__branch_id__in=branch_ids,
        purchase_order__status__in=ISSUED,
        purchase_order__sent_at__isnull=False,
    ).filter(
        Q(requisition_item__isnull=True)
        | Q(requisition_item__requisition__branch_id=F("purchase_order__requisition__branch_id"))
    ).filter(
        Q(destination_type=RequisitionItem.DESTINATION_STORE,
          destination_store__branch_id=F("purchase_order__requisition__branch_id"))
        | Q(destination_type=RequisitionItem.DESTINATION_STORE, destination_store__isnull=True,
            purchase_order__store__branch_id=F("purchase_order__requisition__branch_id"))
        | Q(destination_type=RequisitionItem.DESTINATION_WORKSPACE,
            destination_department__isnull=False, destination_store__isnull=True)
    ).select_related(
        "purchase_order__requisition__branch", "purchase_order__supplier", "item__base_unit",
    )


def _group(line):
    order = line.purchase_order
    req = order.requisition
    return (req.branch_id, order.supplier_id, req.currency.strip().upper() or "UNSPECIFIED")


def _line_amount(line):
    quantity = line.approved_base_quantity
    units = line.approved_quantity
    if units <= ZERO:
        return None
    if quantity <= ZERO or line.unit_cost <= ZERO:
        return None
    return quantity, units * line.unit_cost


def _due(order):
    sent = _date_of(order.sent_at)
    due = order.expected_date
    if not due and order.lead_time_days and order.lead_time_days <= 3650:
        due = sent + timedelta(days=order.lead_time_days)
    return due if due and due >= sent else None


def _metrics():
    return {
        "orders": set(), "ordered_lines": 0, "due_lines": 0, "on_time_lines": 0,
        "late_or_overdue_lines": 0, "not_yet_due_lines": 0, "no_due_date_lines": 0,
        "ordered_value": ZERO, "physically_received_value": ZERO, "posted_value": ZERO,
        "open_value": ZERO, "unposted_value": ZERO, "rejected_value": ZERO,
        "missing_evidence_receipts": 0, "missing_line_costs": 0,
    }


def _render_metrics(row):
    return {
        "issued_orders": len(row["orders"]),
        **{name: row[name] for name in (
            "ordered_lines", "due_lines", "on_time_lines", "late_or_overdue_lines",
            "not_yet_due_lines", "no_due_date_lines", "missing_evidence_receipts", "missing_line_costs",
        )},
        **{name: _number(value) for name, value in row.items() if name.endswith("_value")},
        "delivery_on_time_pct": _pct(Decimal(row["on_time_lines"]), Decimal(row["due_lines"])),
        "posted_fill_pct": _pct(row["posted_value"], row["ordered_value"]),
    }


def _receipt_evidence(line, end_date, due):
    physical = posted = rejection = waiting = by_due = ZERO
    missing = 0
    order = line.purchase_order
    route_store = line.destination_store_id or order.store_id
    issued_on = _date_of(order.sent_at)
    for receipt in line.receipt_items.all():
        grn = receipt.goods_receipt
        if grn.purchase_order_id != order.pk or receipt.item_id != line.item_id:
            missing += 1
            continue
        if line.destination_type == RequisitionItem.DESTINATION_STORE:
            if receipt.store_id != route_store or receipt.direct_issue_department_id:
                missing += 1
                continue
        elif (receipt.store_id or receipt.direct_issue_department_id != line.destination_department_id):
            missing += 1
            continue
        # The date of physical delivery and the date on which its evidence
        # was recorded must both exist by the chosen cutoff.
        if grn.received_date > end_date or _date_of(grn.created_at) > end_date or _date_of(receipt.created_at) > end_date:
            continue
        if grn.received_date < issued_on or receipt.base_quantity <= ZERO:
            missing += 1
            continue
        count = receipt.base_quantity
        physical += count
        if due and grn.received_date <= due:
            by_due += count
        accepted = rejected = ZERO
        valid_decision = False
        for evidence in receipt.inspection_items.all():
            if (
                evidence.inspection.goods_receipt_id == grn.pk
                and evidence.item_id == line.item_id
                and evidence.inspection.inspection_date <= end_date
                and _date_of(evidence.updated_at) <= end_date
                and evidence.quantity_received == count
                and evidence.quantity_accepted >= ZERO and evidence.quantity_rejected >= ZERO
                and evidence.quantity_accepted + evidence.quantity_rejected == count
            ):
                accepted, rejected = evidence.quantity_accepted, evidence.quantity_rejected
                valid_decision = True
                break
        rejection += rejected
        posted_by_cutoff = (
            receipt.inventory_changes_applied and grn.status == GoodsReceiptStatus.POSTED
            and grn.posted_at and _date_of(grn.posted_at) <= end_date
        )
        if posted_by_cutoff and valid_decision:
            posted += accepted
        else:
            # Do not turn missing/legacy acceptance evidence into a verified
            # receipt or silently count it as fulfilled.
            if posted_by_cutoff or (receipt.inventory_changes_applied and not grn.posted_at):
                missing += 1
            waiting += count - rejected
    return physical, posted, rejection, waiting, by_due, missing


def _accumulate(metric, line, end_date):
    order = line.purchase_order
    metric["orders"].add(order.pk)
    if line.approved_quantity <= ZERO:
        return
    metric["ordered_lines"] += 1
    amounts = _line_amount(line)
    if amounts is None:
        metric["missing_line_costs"] += 1
    due = _due(order)
    physical, posted, rejection, waiting, by_due, missing = _receipt_evidence(line, end_date, due)
    metric["missing_evidence_receipts"] += missing
    quantity = max(ZERO, line.approved_base_quantity)
    if not due or quantity <= ZERO:
        metric["no_due_date_lines"] += 1
    elif due > end_date:
        metric["not_yet_due_lines"] += 1
    else:
        metric["due_lines"] += 1
        if by_due >= quantity:
            metric["on_time_lines"] += 1
        else:
            metric["late_or_overdue_lines"] += 1
    if amounts is None:
        return
    quantity, ordered_value = amounts
    unit_price = ordered_value / quantity
    # Commitment and fill values are capped by the order. Gross rejection
    # value remains uncapped so repeated rejected replacements stay visible.
    posted = min(quantity, posted)
    metric["ordered_value"] += ordered_value
    metric["physically_received_value"] += min(quantity, physical) * unit_price
    metric["posted_value"] += posted * unit_price
    metric["open_value"] += (quantity - posted) * unit_price
    metric["unposted_value"] += min(quantity - posted, waiting) * unit_price
    metric["rejected_value"] += rejection * unit_price


def _snapshot(line, amount):
    order = line.purchase_order
    return {
        "order_id": order.pk, "order_number": order.lpo_number or order.po_number,
        "date": _date_of(order.sent_at).isoformat(), "qty": amount[0], "value": amount[1],
    }


def _snapshot_add(history, key, line, amount):
    snapshots = history[key]
    if snapshots and snapshots[-1]["order_id"] == line.purchase_order_id:
        snapshots[-1]["qty"] += amount[0]
        snapshots[-1]["value"] += amount[1]
    else:
        snapshots.append(_snapshot(line, amount))
        if len(snapshots) > 2:
            snapshots.pop(0)


def build_supplier_intelligence(*, branch_ids, start_date, end_date):
    """Return JSON-safe supplier, delivery and base-unit price-change evidence.

    Start/end are inclusive local dates. Caller is responsible for deriving
    allowed branch IDs from authenticated scope; an empty scope returns no data.
    """
    if not isinstance(start_date, date) or not isinstance(end_date, date) or start_date > end_date:
        raise ValueError("An ordered, inclusive date range is required.")
    branch_ids = tuple(branch_ids or ())
    scoped = _scoped_lines(branch_ids)
    receipt_queryset = GoodsReceiptItem.objects.filter(goods_receipt__status__in=RECORDED).select_related(
        "goods_receipt",
    ).prefetch_related(Prefetch("inspection_items", queryset=GoodsInspectionItem.objects.select_related("inspection")))
    lines = scoped.filter(
        purchase_order__sent_at__date__gte=start_date, purchase_order__sent_at__date__lte=end_date,
    ).prefetch_related(Prefetch("receipt_items", queryset=receipt_queryset)).order_by(
        "purchase_order__sent_at", "purchase_order_id", "item_id", "pk",
    )
    groups = defaultdict(_metrics)
    currencies = defaultdict(_metrics)
    total = _metrics()
    labels = {}
    keys = {}
    history = defaultdict(list)
    for line in lines.iterator(chunk_size=200):
        if line.approved_quantity <= ZERO:
            continue
        group = _group(line)
        order = line.purchase_order
        _accumulate(groups[group], line, end_date)
        # Avoid rescanning GRNs to derive currency totals below.
        labels[group] = (order.requisition.branch.name, order.supplier.name)
        amount = _line_amount(line)
        if amount is not None and group[2] != "UNSPECIFIED":
            key = (*group, line.item_id)
            unit = line.item.base_unit
            keys[key] = (line.item.name, (unit.abbreviation or unit.name) if unit else line.item.unit)
            _snapshot_add(history, key, line, amount)

    # For an article with just one priced order in the selected dates, obtain
    # its latest earlier comparable LPO, never current catalogue prices.
    need_baseline = {key for key, snapshots in history.items() if len(snapshots) == 1}
    if need_baseline:
        prior = scoped.filter(
            purchase_order__sent_at__date__lt=start_date,
            purchase_order__supplier_id__in={key[1] for key in need_baseline},
            item_id__in={key[3] for key in need_baseline},
        ).order_by("purchase_order__sent_at", "purchase_order_id", "item_id", "pk")
        previous = defaultdict(list)
        for line in prior.iterator(chunk_size=500):
            key = (*_group(line), line.item_id)
            if key not in need_baseline:
                continue
            amount = _line_amount(line)
            if amount is not None:
                _snapshot_add(previous, key, line, amount)
        for key, snapshots in previous.items():
            history[key].insert(0, snapshots[-1])

    suppliers = []
    for group, metric in groups.items():
        branch_id, supplier_id, currency = group
        branch_name, supplier_name = labels[group]
        suppliers.append({
            "branch_id": str(branch_id), "branch_name": branch_name,
            "supplier_id": str(supplier_id), "supplier_name": supplier_name, "currency": currency,
            **_render_metrics(metric),
        })
        for target in (currencies[currency], total):
            for field, value in metric.items():
                if field == "orders":
                    target[field].update(value)
                else:
                    target[field] += value
    suppliers.sort(key=lambda row: (row["branch_name"], row["supplier_name"], row["currency"]))

    changes = []
    comparable = 0
    for key, snapshots in history.items():
        if len(snapshots) != 2:
            continue
        comparable += 1
        previous, latest = snapshots
        before = previous["value"] / previous["qty"]
        after = latest["value"] / latest["qty"]
        change = after - before
        if change.quantize(UNIT, rounding=ROUND_HALF_UP) == ZERO:
            continue
        branch_id, supplier_id, currency, item_id = key
        branch_name, supplier_name = labels[key[:3]]
        item_name, unit = keys[key]
        changes.append({
            "branch_id": str(branch_id), "branch_name": branch_name,
            "supplier_id": str(supplier_id), "supplier_name": supplier_name, "currency": currency,
            "item_id": str(item_id), "item_name": item_name, "base_unit": unit,
            "previous_order_number": previous["order_number"], "previous_date": previous["date"],
            "previous_unit_price": _number(before, UNIT),
            "latest_order_number": latest["order_number"], "latest_date": latest["date"],
            "latest_unit_price": _number(after, UNIT),
            "change_value": _number(change, UNIT), "change_pct": _pct(change, before),
        })
    changes.sort(key=lambda row: (-abs(Decimal(row["change_pct"])), row["branch_name"], row["supplier_name"], row["item_name"]))

    summary = _render_metrics(total)
    # Currency denominations must never be added for presentation.
    for name in list(summary):
        if name.endswith("_value") or name == "posted_fill_pct":
            del summary[name]
    summary.update({
        "by_currency": [{"currency": currency, **_render_metrics(metric)} for currency, metric in sorted(currencies.items())],
        "comparable_price_pairs": comparable, "price_changes": len(changes),
        "no_prior_price_snapshot": len(history) - comparable,
    })
    return {
        "start_date": start_date.isoformat(), "end_date": end_date.isoformat(),
        "summary": summary, "suppliers": suppliers, "price_changes": changes,
        "notes": [
            "Cohort: currently issued, partially received or received LPO lines released in the date range; cancelled/draft orders and ambiguous or mixed-branch routing are excluded. This is not a retrospective reconstruction of document status.",
            "On-time delivery measures whether approved base quantity was physically recorded as received by a known due date. Inspection quality is separate; future or unknown due dates are excluded from the on-time denominator.",
            "Posted value requires matching acceptance evidence and posting by the cutoff. Unposted physical goods do not fulfil the committed order. Rejected value includes repeated rejected replacements.",
            "Orders and receipts are valued ex-VAT at the approved LPO base-unit cost, not invoice totals, WAC or accounts payable; values are not combined across currencies. Missing quantity, cost or receipt evidence is flagged.",
            "Price changes compare the two latest distinct issued LPOs per branch, supplier, item and currency, with the latest inside the selected dates. Multiple order lines are quantity-weighted using approved base-unit snapshots.",
        ],
    }
