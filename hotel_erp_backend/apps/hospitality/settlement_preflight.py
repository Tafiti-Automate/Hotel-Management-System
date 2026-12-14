"""Cashier settlement preflight: validates evidence, never accepts or posts money."""
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.departments.models import Branch
from apps.finance.ledger_models import LedgerJournal
from apps.hospitality.models import CashierSession, POSCheck
from apps.hospitality.extra_charges import extra_snapshot, extra_amount, validate_fee_for_settlement
from apps.hospitality.services import require_outlet, require_property
from apps.inventory.models import InventoryBalance
from apps.materials_control.models import FiscalPeriod
from apps.materials_control.recipe_costing import expand_recipe_demand

CENT = Decimal("0.01")
MAX_AMOUNT = Decimal("9999999999999.99")


def bill_fingerprint(check, lines):
    rows = sorted(
        (str(line["id"]), str(line["quantity"]), str(line["unit_price_snapshot"]),
         str(line["line_total"]))
        for line in lines if not line["voided_at"]
    )
    parts=[str(check.pk), str(getattr(check,"table_id",None)), getattr(check,"table_reference",""), str(getattr(check,"assigned_waiter_id",None)), rows]
    if getattr(check,"reservation_id",None):
        parts.append(["room_service",str(check.reservation_id),str(check.room_service_delivered_at or "")])
    if getattr(check,"pax",None) is not None or getattr(check,"footer_snapshot",""):
        parts.append(["documents",getattr(check,"pax",None),getattr(check,"footer_snapshot","")])
    fee=extra_snapshot(check)
    if fee:
        parts.append(fee)
    return sha256(json.dumps(parts, separators=(",", ":"), sort_keys=True).encode()).hexdigest()


def money_amount(value):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise ValidationError({"amount": "Enter a valid monetary amount."})
    if not amount.is_finite() or amount < 0 or amount > MAX_AMOUNT or amount.as_tuple().exponent < -2:
        raise ValidationError({"amount": "Use a nonnegative amount with at most two decimal places."})
    return amount.quantize(CENT)


def validate_tender(method, total, amount, reference=""):
    if method not in ("cash", "electronic", "mixed"):
        raise ValidationError({"method": "Only cash and electronic preflight are supported."})
    amount = money_amount(amount)
    if not total.is_finite() or total <= 0 or total > MAX_AMOUNT:
        raise ValidationError({"check": "A positive bill total within the supported range is required."})
    if not isinstance(reference, str):
        raise ValidationError({"reference": "Provide a valid reference."})
    reference = reference.strip()
    if method == "cash":
        if amount < total:
            raise ValidationError({"amount": "Cash tendered must cover the bill."})
        if reference:
            raise ValidationError({"reference": "Cash tender does not use an electronic reference."})
    else:
        if method=="mixed":
            if not 0<amount<total:raise ValidationError({"amount":"Electronic portion must be positive and less than the bill."})
        elif amount != total:
            raise ValidationError({"amount": "Electronic payment must match the full bill."})
        if not 3 <= len(reference) <= 100 or any(ord(c) < 32 for c in reference):
            raise ValidationError({"reference": "Enter a valid electronic transaction reference (3–100 characters)."})
    return amount, Decimal("0.00") if method=="mixed" else amount - total, reference


@transaction.atomic
def preflight_settlement(user, check, *, method, amount, reference, fingerprint, channel=None):
    employee = require_property(user, check.branch_id)
    if not user.groups.filter(name="Cashier").exists() or not user.has_perm("hospitality.change_poscheck"):
        raise PermissionDenied("Only an assigned cashier can prepare settlement.")
    require_outlet(employee, check.outlet)
    # Same lock order as cashier open/close and POS operational transactions.
    Branch.objects.select_for_update().get(pk=check.branch_id)
    check = POSCheck.objects.select_for_update().get(pk=check.pk)
    if check.status != POSCheck.STATUS_OPEN:
        raise ValidationError({"check": "Only an open check can be prepared."})
    require_outlet(employee, check.outlet)
    if check.reservation_id:
        raise ValidationError("Room service must use the matching guest folio.")
    lines = list(check.order_lines.select_for_update().order_by("pk"))
    snapshot = [
        {"id": line.pk, "quantity": line.quantity, "unit_price_snapshot": line.unit_price_snapshot,
         "line_total": line.line_total, "voided_at": line.voided_at}
        for line in lines
    ]
    if not isinstance(fingerprint, str) or fingerprint != bill_fingerprint(check, snapshot):
        raise ValidationError({"bill": "The bill has changed. Refresh the bill before preparing settlement."})
    active = [line for line in lines if not line.voided_at]
    from apps.hospitality.electronic_evidence import require_unheld
    require_unheld(check)
    if not active:
        raise ValidationError("At least one active menu item is required.")
    validate_fee_for_settlement(check)
    total = sum((line.line_total for line in active), Decimal("0.00")) + extra_amount(check)
    if method=="mixed":
        from apps.hospitality.electronic_evidence import mixed_enabled
        if not mixed_enabled(check.outlet_id,channel):raise ValidationError("Mixed tender is not enabled for this outlet and channel.")
    tender, change, reference = validate_tender(method, total, amount, reference)
    session = CashierSession.objects.select_for_update().filter(
        branch_id=check.branch_id, outlet_id=check.outlet_id,
        cashier=employee, status=CashierSession.STATUS_OPEN,
    ).first()
    if not session:
        raise ValidationError({"cashier_session": "Open your own cashier session at this outlet first."})

    blockers = []
    demand = defaultdict(lambda: Decimal("0.0000"))
    for line in active:
        if line.recipe.outlet_id != check.outlet_id:
            blockers.append("An order line has an invalid outlet recipe.")
            continue
        try:
            expanded = expand_recipe_demand(line.recipe, line.quantity, require_published=True)
            if not expanded:
                blockers.append("An order item has no configured stock ingredients.")
            for item_id, quantity in expanded.items():
                demand[item_id] += quantity
        except DjangoValidationError:
            blockers.append("An order item has an invalid or unpublished recipe.")
    demand = {key: qty.quantize(Decimal("0.0001")) for key, qty in demand.items()}
    balances = {row.item_id: row for row in InventoryBalance.objects.select_for_update().filter(
        store_id=check.outlet_id, item_id__in=demand,
    ).order_by("item_id")}
    for item_id, qty in demand.items():
        balance = balances.get(item_id)
        if qty <= 0:
            blockers.append("A recipe ingredient quantity rounds to zero or is invalid.")
        elif balance is None or balance.available_quantity < qty:
            blockers.append("Insufficient available ingredient stock at this outlet.")
        elif balance.weighted_average_cost <= 0:
            blockers.append("Ingredient valuation requires a verified weighted-average cost.")

    today = timezone.localdate()
    periods = list(FiscalPeriod.objects.select_for_update().filter(
        branch_id=check.branch_id, start_date__lte=today, end_date__gte=today,
    ))
    if len(periods) != 1 or periods[0].status != FiscalPeriod.STATUS_OPEN:
        blockers.append("Exactly one open fiscal period is required.")
    if LedgerJournal.objects.filter(branch_id=check.branch_id, is_opening=True,
            status="posted", business_date__lt=today).count() != 1:
        blockers.append("A verified posted opening balance is required.")

    # An approved outlet revenue/tax/clearing/COGS mapping and an atomic posting
    # service are not yet configured. Electronic references are not provider proof.
    blockers.append("Finance posting and tax-account mappings are not enabled.")
    if method in ("electronic","mixed"):
        blockers.append("Electronic payment has not been verified by a payment provider.")
    return {
        "check": str(check.pk), "method": method, "currency": "UGX",
        "bill_total": format(total, ".2f"), "tendered": format(tender, ".2f"),
        "change": format(change, ".2f"), "cash_due":format(total-tender if method=="mixed" else Decimal("0.00"),".2f"), "reference": reference,
        "cashier_session": str(session.pk), "bill_fingerprint": fingerprint,
        "status": "preflight_only", "settlement_enabled": False,
        "blockers": list(dict.fromkeys(blockers)),
        "notice": "Validation only. Do not collect payment. No receipt, stock movement or journal was posted.",
    }
