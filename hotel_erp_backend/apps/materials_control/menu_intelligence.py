"""Read-only menu economics from settled POS and frozen valuation evidence.

Imported PLUs and native recipe IDs remain separate because mappings can be
repointed. Never use current inventory prices to fill historical cost gaps.
"""
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_DOWN, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db.models import F

from apps.hospitality.models import (
    POSAccountCharge, POSCashReceipt, POSCashReversal, POSCheck,
    POSElectronicReceipt, POSItemReturn,
)
from apps.inventory.models import StockLedger
from apps.materials_control.models import POSSaleLine, Recipe, RecipeIngredient
from apps.materials_control.recipe_costing import expand_recipe_demand
from core.constants.choices import LedgerReferenceType

ZERO = Decimal("0")
CENT = Decimal("0.01")
QTY = Decimal("0.0001")
INTERNAL_METHODS = {"house_use", "complimentary"}


def _money(value):
    return str(value.quantize(CENT, rounding=ROUND_HALF_UP)) if value is not None else None


def _qty(value):
    return str(value.quantize(QTY, rounding=ROUND_HALF_UP))


def _ratio(numerator, denominator):
    if numerator is None or denominator is None or denominator <= ZERO:
        return None
    return numerator * Decimal("100") / denominator


def _initial(outlet, key, name, sku, source, target=None):
    return dict(branch_id=str(outlet.branch_id), branch=outlet.branch.name,
                outlet_id=str(outlet.pk), outlet=outlet.name,
                menu_item_id=str(key), menu_item=name, sku=sku, source=source,
                currency="UGX" if source == "native" else None,
                target=target, quantity=ZERO, returned_quantity=ZERO,
                internal_quantity=ZERO, sales=ZERO, returned_net=ZERO, gross=ZERO,
                cost=ZERO, internal_cost=ZERO, transactions=0, missing_net=0,
                missing_gross=0, unpriced=0, unpriced_internal=0, returns=0,
                methods=set(), notes=set())


def _row_for(rows, outlet, key, name, sku, source, target=None):
    lookup = (outlet.pk, source, str(key))
    if lookup not in rows:
        rows[lookup] = _initial(outlet, key, name, sku, source, target)
    return rows[lookup]


def _record(row, *, quantity, net, gross, cost, method, internal=False, refund=False, note=""):
    row["methods"].add(method)
    if note:
        row["notes"].add(note)
    if refund:
        row["returns"] += 1
        row["returned_quantity"] += quantity
        if net is None:
            row["missing_net"] += 1
        else:
            row["returned_net"] += net
            row["sales"] -= net
        if gross is None:
            row["missing_gross"] += 1
        else:
            row["gross"] -= gross
        # Native refunds retain the original consumed stock and COGS.
        return
    if internal:
        row["internal_quantity"] += quantity
        if cost is None:
            row["unpriced_internal"] += 1
        else:
            row["internal_cost"] += cost
        return
    row["transactions"] += 1
    row["quantity"] += quantity
    if net is None:
        row["missing_net"] += 1
    else:
        row["sales"] += net
    if gross is None:
        row["missing_gross"] += 1
    else:
        row["gross"] += gross
    if cost is None:
        row["unpriced"] += 1
    else:
        row["cost"] += cost


def _native_row(rows, outlet, group):
    recipe = group["recipe"]
    return _row_for(rows, outlet, recipe.pk, group["name"], recipe.code,
                    "native", recipe.target_food_cost_percent)


def _fee(receipt):
    # Do not read today's tax configuration for a historical receipt.
    data = receipt.pos_check.extra_charge
    if not data:
        return ZERO, ZERO
    if not isinstance(data, dict):
        return None
    try:
        gross, tax = Decimal(str(data["amount"])), Decimal(str(data["tax"]))
    except (KeyError, ValueError, TypeError, InvalidOperation):
        return None
    if (not gross.is_finite() or not tax.is_finite() or gross < ZERO or tax < ZERO
            or tax > gross or gross > receipt.gross or tax > receipt.tax):
        return None
    return gross, tax


def _native_groups(receipt, *, cash):
    """Aggregate all non-voided lines by recipe; reconcile original sale totals."""
    check = receipt.pos_check
    lines = [line for line in check.order_lines.all() if line.voided_at is None]
    if any(line.recipe.outlet_id != check.outlet_id for line in lines):
        # Fail closed rather than reveal another outlet's menu metadata.
        return {}, False
    groups = {}
    cash_lines = list(receipt.line_snapshots.all()) if cash else []
    snapshot_by_line = {snap.line_id: snap for snap in cash_lines}
    complete_snapshots = bool(lines and cash and set(snapshot_by_line) == {line.pk for line in lines}
                              and all(snap.quantity > ZERO and ZERO <= snap.tax <= snap.gross
                                      for snap in cash_lines))
    for line in lines:
        snap = snapshot_by_line.get(line.pk) if complete_snapshots else None
        record = groups.setdefault(line.recipe_id, dict(
            recipe=line.recipe, name=snap.name if snap else line.item_name_snapshot,
            quantity=ZERO, gross=ZERO, tax=ZERO, net=None,
        ))
        record["quantity"] += snap.quantity if snap else line.quantity
        record["gross"] += snap.gross if snap else line.line_total
        if snap:
            record["tax"] += snap.tax
    fee = _fee(receipt)
    total = sum((group["gross"] for group in groups.values()), ZERO)
    if not groups or fee is None or any(group["quantity"] <= ZERO or group["gross"] < ZERO
                                       for group in groups.values()):
        return groups, False
    fee_gross, fee_tax = fee
    if total + fee_gross != receipt.gross:
        return groups, False
    if complete_snapshots and sum((group["tax"] for group in groups.values()), ZERO) + fee_tax == receipt.tax:
        for group in groups.values():
            group["net"] = group["gross"] - group["tax"]
    elif len(groups) == 1:
        # One recipe owns the whole receipt's item revenue (excluding non-stock fees).
        next(iter(groups.values()))["net"] = receipt.net - (fee_gross - fee_tax)
    elif receipt.tax == fee_tax:
        for group in groups.values():
            group["net"] = group["gross"]
    # For multi-recipe electronic or account sales with positive menu taxes, no
    # historical per-line tax was stored; don't invent a proportional tax split.
    if any(group["net"] is not None and group["net"] < ZERO for group in groups.values()):
        return groups, False
    return groups, True


def _historical_recipe(recipe, receipt_time, outlet_id, ancestors=frozenset()):
    """Only reconcile ledger allocations against the recorded immutable revision."""
    if (recipe.pk in ancestors or recipe.outlet_id != outlet_id
            or recipe.status not in (Recipe.STATUS_PUBLISHED, Recipe.STATUS_ARCHIVED)
            or recipe.published_at is None or recipe.published_at > receipt_time):
        return False
    ingredients = list(RecipeIngredient.objects.filter(recipe=recipe).select_related("sub_recipe"))
    if not ingredients or any(line.updated_at > receipt_time for line in ingredients):
        return False
    return all(not line.sub_recipe_id or _historical_recipe(
        line.sub_recipe, receipt_time, outlet_id, ancestors | {recipe.pk}
    ) for line in ingredients)


def _receipt_costs(receipt, groups):
    """Exact single-recipe receipt COGS or verified frozen-ledger allocation.

    Multiple recipes may share ingredient stock movements. Allocate each
    movement using its recorded quantity and immutable recipe demand only when
    every item reconciles exactly to recorded ledger quantities and total cost.
    No allocation is made against today's WAC or an edited recipe.
    """
    if not groups:
        return {}
    if len(groups) == 1:
        return {next(iter(groups)): receipt.cogs} if receipt.cogs >= ZERO else {}
    demands = {}
    try:
        for recipe_id, group in groups.items():
            recipe = group["recipe"]
            if not _historical_recipe(recipe, receipt.created_at, receipt.pos_check.outlet_id):
                return {}
            demand = expand_recipe_demand(recipe, group["quantity"], require_published=False)
            if not demand or any(q <= ZERO for q in demand.values()):
                return {}
            demands[recipe_id] = demand
    except (ValidationError, ArithmeticError):
        return {}
    need = defaultdict(lambda: ZERO)
    for demand in demands.values():
        for item_id, qty in demand.items():
            need[item_id] += qty
    ledger = list(StockLedger.objects.filter(
        reference_id=receipt.pk, reference_type=LedgerReferenceType.POS_DEPLETION,
        store_id=receipt.pos_check.outlet_id,
    ))
    by_item = {entry.item_id: entry for entry in ledger}
    if len(by_item) != len(ledger) or set(by_item) != set(need):
        return {}
    cost_by_recipe = {key: ZERO for key in groups}
    for item_id, total in need.items():
        entry = by_item[item_id]
        if (entry.quantity_in != ZERO or entry.quantity_out <= ZERO
                or entry.quantity_out != total.quantize(QTY)
                or entry.unit_cost_snapshot is None or entry.unit_cost_snapshot <= ZERO
                or entry.total_cost_snapshot is None or entry.total_cost_snapshot < ZERO):
            return {}
        if (entry.quantity_out * entry.unit_cost_snapshot).quantize(QTY) != entry.total_cost_snapshot:
            return {}
        for recipe_id, demand in demands.items():
            cost_by_recipe[recipe_id] += entry.total_cost_snapshot * demand.get(item_id, ZERO) / total
    if sum((entry.total_cost_snapshot for entry in ledger), ZERO).quantize(
        CENT, rounding=ROUND_HALF_UP
    ) != receipt.cogs:
        return {}
    # Largest-remainder cent reconciliation preserves actual receipt COGS exactly.
    floor = {key: val.quantize(CENT, rounding=ROUND_DOWN) for key, val in cost_by_recipe.items()}
    remainder = int((receipt.cogs - sum(floor.values(), ZERO)) / CENT)
    if remainder < 0 or remainder > len(floor):
        return {}
    ranked = sorted(floor, key=lambda key: (-(cost_by_recipe[key] - floor[key]), str(key)))
    for key in ranked[:remainder]:
        floor[key] += CENT
    return floor


def _native_receipts(model, branch_ids, start_date, end_date):
    query = model.objects.filter(
        pos_check__branch_id__in=branch_ids,
        pos_check__outlet__branch_id=F("pos_check__branch_id"),
        journal__branch_id=F("pos_check__branch_id"),
        pos_check__status=POSCheck.STATUS_SETTLED,
        business_date__range=(start_date, end_date),
    ).select_related("pos_check__outlet__branch", "journal").prefetch_related(
        "pos_check__order_lines__recipe"
    )
    if model is POSCashReceipt:
        query = query.prefetch_related("line_snapshots")
    return query.iterator(chunk_size=200)


def _serialize(row, classification, threshold):
    net = None if row["missing_net"] else row["sales"]
    cost = None if row["unpriced"] else row["cost"]
    contribution = None if net is None or cost is None else net - cost
    # An internal-only row has no sales and therefore no gross contribution.
    if not row["transactions"] and not row["returns"]:
        contribution = None
        net = None
        cost = None
    food_cost = _ratio(cost, net)
    target = row["target"]
    margin = _ratio(contribution, net)
    status = ("Incomplete cost or revenue evidence"
              if row["missing_net"] or row["unpriced"] else
              "No menu sales" if net is None else
              "No positive net revenue" if net <= ZERO else "Valued")
    notes = sorted(row["notes"])
    if target is not None:
        notes.append("Target is the configured recipe benchmark.")
    return dict(
        branch_id=row["branch_id"], branch=row["branch"], outlet_id=row["outlet_id"],
        outlet=row["outlet"], menu_item_id=row["menu_item_id"], menu_item=row["menu_item"],
        article=row["menu_item"], sku=row["sku"], source=row["source"], currency=row["currency"],
        quantity=_qty(row["quantity"]), sold_quantity=_qty(row["quantity"]),
        returned_quantity=_qty(row["returned_quantity"]),
        net_quantity=_qty(row["quantity"] - row["returned_quantity"]),
        gross_sales=None if row["missing_gross"] or (not row["transactions"] and not row["returns"]) else _money(row["gross"]),
        net_sales=_money(net), sales=_money(net), returned_net=_money(row["returned_net"]),
        cogs=_money(cost), known_cogs=_money(row["cost"]),
        gross_profit=_money(contribution), profit=_money(contribution),
        food_cost_percent=_money(food_cost), margin_percent=_money(margin),
        target_food_cost_percent=_money(target),
        variance_pp=_money(food_cost - target) if food_cost is not None and target is not None else None,
        unit_contribution=_money(contribution / (row["quantity"] - row["returned_quantity"]))
            if contribution is not None and row["quantity"] > row["returned_quantity"] else None,
        transactions=row["transactions"], refund_transactions=row["returns"],
        unpriced_transactions=row["unpriced"], missing_net_transactions=row["missing_net"],
        internal_quantity=_qty(row["internal_quantity"]),
        internal_cogs=_money(row["internal_cost"]) if not row["unpriced_internal"] else None,
        unpriced_internal_transactions=row["unpriced_internal"],
        valuation_status=status, classification=classification,
        recommended_action=threshold, methods=sorted(row["methods"]), note=" ".join(notes),
    )


def _classify(rows):
    """Compare fully evidenced, net-positive menu items within outlet and source."""
    output = []
    scopes = defaultdict(list)
    for row in rows.values():
        scopes[(row["outlet_id"], row["source"])].append(row)
    action = {
        "Star": "Maintain quality and visibility",
        "Plowhorse": "Review ingredient cost or selling price",
        "Puzzle": "Promote a high-contribution dish",
        "Dog": "Review recipe, price or placement",
        "Unclassified": "Review evidence or non-positive sales before assessing performance",
    }
    for group in scopes.values():
        eligible = [r for r in group if not r["missing_net"] and not r["unpriced"]
                    and r["sales"] > ZERO and r["quantity"] > r["returned_quantity"]]
        popularity = (sum((r["quantity"] - r["returned_quantity"] for r in eligible), ZERO)
                      / len(eligible)) if eligible else ZERO
        contribution = (sum(((r["sales"] - r["cost"]) / (r["quantity"] - r["returned_quantity"])
                            for r in eligible), ZERO) / len(eligible)) if eligible else ZERO
        for row in group:
            kind = "Unclassified"
            if row in eligible:
                quantity = row["quantity"] - row["returned_quantity"]
                unit = (row["sales"] - row["cost"]) / quantity
                kind = ("Star" if unit >= contribution else "Plowhorse") if quantity >= popularity else (
                    "Puzzle" if unit >= contribution else "Dog")
            output.append(_serialize(row, kind, action[kind]))
    return sorted(output, key=lambda r: (r["branch"], r["outlet"], r["source"], r["menu_item"], r["sku"]))


def build_menu_intelligence(*, branch_ids, start_date, end_date):
    """Return JSON-friendly inclusive business-date menu profitability, read-only."""
    if (not isinstance(start_date, date) or isinstance(start_date, datetime)
            or not isinstance(end_date, date) or isinstance(end_date, datetime)
            or start_date > end_date):
        raise ValidationError("Select a valid inclusive menu-intelligence date range.")
    branch_ids = tuple(branch_ids or ())
    rows = {}
    skipped = 0
    incomplete_receipts = 0
    not_posted = 0
    overlap = 0
    # Stock-posted imported lines are evidence even if the batch is partially
    # processed. Draft/unmapped rows which never depleted stock are not sales.
    imported = POSSaleLine.objects.filter(
        batch__outlet__branch_id__in=branch_ids,
        batch__business_date__range=(start_date, end_date),
        inventory_changes_applied=True,
    ).select_related("batch__outlet__branch").order_by("batch__business_date", "created_at")
    for line in imported.iterator(chunk_size=200):
        outlet = line.batch.outlet
        name = line.external_name or line.external_plu
        row = _row_for(rows, outlet, line.external_plu, name, line.external_plu, "imported")
        # PLU is the immutable transaction-time identity, not a mutable mapping.
        row["menu_item"] = name
        _record(row, quantity=line.quantity, net=line.net_sales, gross=None,
                cost=line.cost_of_goods_sold, method="imported",
                note="Imported PLU identity; recipe mapping can change. No historical gross/tax or target snapshot.")
    seen_checks = set()
    for model in (POSCashReceipt, POSElectronicReceipt, POSAccountCharge):
        for receipt in _native_receipts(model, branch_ids, start_date, end_date):
            if receipt.pos_check_id in seen_checks:
                overlap += 1
                continue
            seen_checks.add(receipt.pos_check_id)
            groups, reconciled = _native_groups(receipt, cash=model is POSCashReceipt)
            if not groups:
                skipped += 1
                continue
            if not reconciled:
                incomplete_receipts += 1
            if receipt.journal.status != "posted":
                not_posted += 1
            costs = _receipt_costs(receipt, groups) if reconciled else {}
            method = "cash" if model is POSCashReceipt else (
                "electronic" if model is POSElectronicReceipt else receipt.method
            )
            for key, group in groups.items():
                row = _native_row(rows, receipt.pos_check.outlet, group)
                note_parts = []
                if not reconciled:
                    note_parts.append("Receipt item amounts do not reconcile.")
                elif group["net"] is None:
                    note_parts.append("No historic line tax allocation; exact net revenue unavailable.")
                if key not in costs:
                    note_parts.append("No reconcilable historic per-item ingredient cost.")
                elif len(groups) > 1:
                    note_parts.append("Cost allocated from reconciled frozen ingredient ledger.")
                _record(row, quantity=group["quantity"], net=group["net"] if reconciled else None,
                        gross=group["gross"] if reconciled else None, cost=costs.get(key), method=method,
                        internal=method in INTERNAL_METHODS, note=" ".join(note_parts))
    # Paid cash refunds reduce period revenue on their journal date. Stock and
    # original sale cost stay consumed. Pending/approved/rejected cases do not
    # affect this metric until physical payout is recorded.
    full = POSCashReversal.objects.filter(
        status="paid", journal__business_date__range=(start_date, end_date),
        receipt__pos_check__branch_id__in=branch_ids,
        receipt__pos_check__outlet__branch_id=F("receipt__pos_check__branch_id"),
        journal__branch_id=F("receipt__pos_check__branch_id"),
    ).select_related("receipt__pos_check__outlet__branch", "journal").prefetch_related(
        "receipt__pos_check__order_lines__recipe", "receipt__line_snapshots"
    )
    for refund in full.iterator(chunk_size=200):
        receipt = refund.receipt
        if refund.journal.status != "posted":
            not_posted += 1
        groups, reconciled = _native_groups(receipt, cash=True)
        if not groups:
            skipped += 1
            continue
        if not reconciled or refund.amount != receipt.gross:
            incomplete_receipts += 1
            reconciled = False
        for group in groups.values():
            _record(_native_row(rows, receipt.pos_check.outlet, group), quantity=group["quantity"],
                    net=group["net"] if reconciled else None, gross=group["gross"] if reconciled else None,
                    cost=None, method="cash_refund", refund=True,
                    note="Paid cash refund; original food cost retained.")
    partial = POSItemReturn.objects.filter(
        status="paid", journal__business_date__range=(start_date, end_date),
        snapshot__receipt__pos_check__branch_id__in=branch_ids,
        snapshot__receipt__pos_check__outlet__branch_id=F("snapshot__receipt__pos_check__branch_id"),
        snapshot__line__recipe__outlet_id=F("snapshot__receipt__pos_check__outlet_id"),
        snapshot__line__pos_check_id=F("snapshot__receipt__pos_check_id"),
        journal__branch_id=F("snapshot__receipt__pos_check__branch_id"),
    ).exclude(snapshot__receipt__reversal__status="paid").select_related(
        "snapshot__receipt__pos_check__outlet__branch", "snapshot__line__recipe", "journal"
    )
    for refund in partial.iterator(chunk_size=200):
        if refund.journal.status != "posted":
            not_posted += 1
        snap = refund.snapshot
        group = {"recipe": snap.line.recipe, "name": snap.name}
        _record(_native_row(rows, snap.receipt.pos_check.outlet, group), quantity=snap.quantity,
                net=snap.gross - snap.tax, gross=snap.gross, cost=None,
                method="cash_item_refund", refund=True,
                note="Paid item refund; original food cost retained.")
    results = _classify(rows)
    sales_rows = [row for row in rows.values() if row["transactions"] or row["returns"]]
    missing_net = sum(row["missing_net"] for row in sales_rows)
    missing_cost = sum(row["unpriced"] for row in sales_rows)
    # Native settlement payloads denominate all amounts in UGX. Imports have
    # no historical currency field; never combine them across properties or
    # with native currency totals as if a common currency were evidenced.
    currency_scopes = {(row["currency"], "" if row["currency"] else row["branch_id"]) for row in sales_rows}
    compatible_currency = len(currency_scopes) <= 1
    report_currency = next(iter(currency_scopes))[0] if len(currency_scopes) == 1 else None
    # Unknown/skipped receipt details cannot produce an exact portfolio total.
    coverage_complete = compatible_currency and not (skipped or overlap or incomplete_receipts or missing_net or missing_cost)
    net = sum((row["sales"] for row in sales_rows), ZERO)
    cost = sum((row["cost"] for row in sales_rows), ZERO)
    return {
        "rows": results,
        "summary": {
            "menu_items": len(results), "sales_rows": len(sales_rows),
            "currency": report_currency, "currency_compatible": compatible_currency,
            "known_net_sales": _money(net) if compatible_currency else None,
            "known_cogs": _money(cost) if compatible_currency else None,
            "net_sales": _money(net) if coverage_complete else None,
            "cogs": _money(cost) if coverage_complete else None,
            "gross_profit": _money(net - cost) if coverage_complete else None,
            "food_cost_percent": _money(_ratio(cost, net)) if coverage_complete else None,
            "margin_percent": _money(_ratio(net - cost, net)) if coverage_complete else None,
            "missing_net_transactions": missing_net, "unpriced_transactions": missing_cost,
            "skipped_receipts": skipped, "non_reconciling_receipts": incomplete_receipts,
            "overlapping_settlements": overlap, "unposted_journals": not_posted,
            "complete": coverage_complete,
        },
        "notice": (
            "Operational menu evidence, not GL-certified profit. Net menu revenue excludes taxes "
            "and non-inventory fees. Paid cash refunds reduce period revenue without restoring "
            "COGS; internal house use and complimentary consumption are separate. Historical "
            "costs use frozen sale/receipt or reconciled ingredient ledger evidence only; "
            "missing cost or tax data is not replaced by today's WAC or tax rate. Native amounts "
            "are UGX; imported currency is not recorded, so mixed-source or multi-property "
            "import totals are suppressed. Native and imported identities remain separate. "
            "Journal approval can be pending."
        ),
    }
