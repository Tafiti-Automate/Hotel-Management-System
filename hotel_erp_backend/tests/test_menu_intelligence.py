"""Menu intelligence uses historical evidence, never current WAC."""
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.departments.models import Branch, Department
from apps.employees.models import Employee
from apps.finance.ledger_models import LedgerJournal
from apps.finance.models import CashFlow
from apps.hospitality.models import (
    CashierSession, POSCashLineSnapshot, POSCashReceipt, POSCheck, POSItemReturn,
    POSOrderLine,
)
from apps.inventory.models import Category, InventoryBalance, Item, StockLedger, StoreLocation, UnitOfMeasure
from apps.materials_control.menu_intelligence import build_menu_intelligence
from apps.materials_control.models import (
    FiscalPeriod, POSImportBatch, POSPLUMapping, POSSaleLine, Recipe, RecipeIngredient,
)
from core.constants.choices import CashFlowType, LedgerReferenceType


@pytest.fixture
def menu_context():
    today = timezone.localdate()
    branch = Branch.objects.create(name="Menu test")
    outside = Branch.objects.create(name="Other property")
    outlet = StoreLocation.objects.create(branch=branch, name="Restaurant")
    other = StoreLocation.objects.create(branch=outside, name="Restricted outlet")
    department = Department.objects.create(name="Menu kitchen")
    user = get_user_model().objects.create_user(username="cost-menu", employee_code="CM1", password="test-password")
    employee = Employee.objects.create(user=user, branch=branch, department=department, designation="Cashier")
    unit = UnitOfMeasure.objects.create(name="Kilogram", abbreviation="kg")
    category = Category.objects.create(name="Ingredients")
    ingredient = Item.objects.create(category=category, name="Rice", unit="kg", base_unit=unit,
                                     reorder_level=D("1"))
    balance = InventoryBalance.objects.create(item=ingredient, store=outlet, quantity_in_stock=D("100"),
                                               weighted_average_cost=D("10"))
    period = FiscalPeriod.objects.create(branch=branch, name="Menu period",
                                         start_date=today-timedelta(days=30), end_date=today+timedelta(days=30))
    session = CashierSession.objects.create(branch=branch, outlet=outlet, cashier=employee,
                                            opened_at=timezone.now())
    return locals()


def recipe(s, name, amount, outlet=None):
    row = Recipe.objects.create(name=name, outlet=outlet or s["outlet"], yield_quantity=D("1"),
                                 target_food_cost_percent=D("30"), selling_price=D("100"))
    RecipeIngredient.objects.create(recipe=row, item=s["ingredient"], unit=s["unit"], quantity=D(amount))
    row.publish(s["user"])
    return row


def run(s, date=None):
    day = date or s["today"]
    return build_menu_intelligence(branch_ids=[s["branch"].pk], start_date=day, end_date=day)


def import_batch(s, article, plu, *, quantity, revenue, date=None):
    batch = POSImportBatch.objects.create(
        outlet=article.outlet, business_date=date or s["today"], source="Test",
        source_reference=plu,
    )
    POSPLUMapping.objects.create(outlet=article.outlet, recipe=article, external_plu=plu)
    return POSSaleLine.objects.create(batch=batch, external_plu=plu, external_name=article.name,
                                      external_reference="LINE-"+plu, quantity=D(quantity), net_sales=D(revenue))


def journal(s, key, day=None):
    return LedgerJournal.objects.create(branch=s["branch"], period=s["period"], source_key=key,
                                        business_date=day or s["today"], evidence="Synthetic scenario",
                                        prepared_by=s["user"])


def cashflow(s, amount, key, outgoing=False):
    return CashFlow.objects.create(store=s["outlet"], amount=D(amount), reference=key,
                                   transaction_type=CashFlowType.OUTFLOW if outgoing else CashFlowType.INFLOW)


def receipt(s, groups, *, cost, fee=None, snapshot=True, key="CASH-1"):
    # Synthetic immutable operational receipts and stock movements, exercising
    # the report reader without requiring any real settlement/payment service.
    check = POSCheck.objects.create(branch=s["branch"], outlet=s["outlet"], reference=key,
                                    opened_by=s["employee"], status=POSCheck.STATUS_SETTLED,
                                    extra_charge=fee or {})
    gross = sum((D(amount) for _, _, amount, _ in groups), D("0")) + D((fee or {}).get("amount", "0"))
    tax = sum((D(t) for _, _, _, t in groups), D("0")) + D((fee or {}).get("tax", "0"))
    r = POSCashReceipt.objects.create(pos_check=check, session=s["session"], journal=journal(s, key),
                                      cashflow=cashflow(s, gross, key), receipt_number=key, fingerprint="x"*64,
                                      business_date=s["today"], gross=gross, net=gross-tax, tax=tax, cogs=D(cost),
                                      tendered=gross, change=D("0"))
    snapshots = []
    for index, (article, qty, amount, line_tax) in enumerate(groups):
        line = POSOrderLine.objects.create(pos_check=check, recipe=article, client_reference=f"LINE-{index}",
                                          item_name_snapshot=article.name, quantity=D(qty),
                                          unit_price_snapshot=D(amount)/D(qty), line_total=D(amount),
                                          entered_by=s["employee"])
        if snapshot:
            snapshots.append(POSCashLineSnapshot.objects.create(receipt=r, line=line, name=article.name,
                                                                  quantity=D(qty), gross=D(amount), tax=D(line_tax)))
    return r, snapshots


def ledger(s, r, quantity, unit_cost):
    amount = D(quantity)*D(unit_cost)
    return StockLedger.objects.create(
        item=s["ingredient"], store=s["outlet"], business_date=s["today"],
        quantity_out=D(quantity), reference_type=LedgerReferenceType.POS_DEPLETION,
        reference_id=r.pk, unit_cost_snapshot=D(unit_cost), total_cost_snapshot=amount.quantize(D("0.0001")),
        wac_before=D(unit_cost), wac_after=D(unit_cost),
    )


@pytest.mark.django_db
def test_imported_food_cost_uses_frozen_evidence_and_stable_plu_identity(menu_context):
    s = menu_context
    a = recipe(s, "Rice meal", "2")
    b = recipe(s, "New mapping", "1")
    line = import_batch(s, a, "RICE-1", quantity="3", revenue="300")
    line.batch.process(s["user"])
    line.refresh_from_db()
    assert line.cost_of_goods_sold == D("60")
    InventoryBalance.objects.filter(pk=s["balance"].pk).update(weighted_average_cost=D("99"))
    POSPLUMapping.objects.filter(pk=line.mapping_id).update(recipe=b)
    # Exclude undepleted draft and another property's imported sale.
    import_batch(s, a, "DRAFT", quantity="1", revenue="999")
    other = recipe(s, "Private menu", "1", outlet=s["other"])
    foreign = import_batch(s, other, "SECRET", quantity="1", revenue="999")
    POSSaleLine.objects.filter(pk=foreign.pk).update(inventory_changes_applied=True, cost_of_goods_sold=D("10"))
    before = StockLedger.objects.count()
    result = run(s)
    assert StockLedger.objects.count() == before
    assert len(result["rows"]) == 1
    row = result["rows"][0]
    assert row["sku"] == "RICE-1" and row["menu_item"] == "Rice meal"
    assert row["net_sales"] == "300.00" and row["cogs"] == "60.00"
    assert row["food_cost_percent"] == "20.00" and row["margin_percent"] == "80.00"
    assert row["gross_profit"] == "240.00" and row["gross_sales"] is None
    assert result["summary"]["complete"] is True
    assert build_menu_intelligence(branch_ids=[], start_date=s["today"], end_date=s["today"])["rows"] == []


@pytest.mark.django_db
def test_imported_unknown_historical_cost_not_backfilled(menu_context):
    s = menu_context
    article = recipe(s, "No prior WAC", "1")
    line = import_batch(s, article, "NO-COST", quantity="1", revenue="100")
    InventoryBalance.objects.filter(pk=s["balance"].pk).update(weighted_average_cost=D("0"))
    line.batch.process(s["user"])
    InventoryBalance.objects.filter(pk=s["balance"].pk).update(weighted_average_cost=D("50"))
    row = run(s)["rows"][0]
    assert row["net_sales"] == "100.00"
    assert row["cogs"] is None and row["food_cost_percent"] is None
    assert row["gross_profit"] is None and row["classification"] == "Unclassified"
    assert not run(s)["summary"]["complete"]


@pytest.mark.django_db
def test_multi_recipe_native_receipt_allocates_frozen_ledger_and_accounts_for_tax(menu_context):
    s = menu_context
    a, b = recipe(s, "Rice one", "2"), recipe(s, "Rice two", "3")
    r, _ = receipt(s, [(a, "1", "118", "18"), (b, "2", "236", "36")], cost="80")
    ledger(s, r, "8", "10")
    InventoryBalance.objects.filter(pk=s["balance"].pk).update(weighted_average_cost=D("900"))
    rows = {row["menu_item"]: row for row in run(s)["rows"]}
    assert rows["Rice one"]["net_sales"] == "100.00"
    assert rows["Rice one"]["cogs"] == "20.00"
    assert rows["Rice one"]["food_cost_percent"] == "20.00"
    assert rows["Rice one"]["variance_pp"] == "-10.00"
    assert rows["Rice two"]["cogs"] == "60.00"
    assert rows["Rice two"]["food_cost_percent"] == "30.00"
    assert run(s)["summary"]["gross_profit"] == "220.00"


@pytest.mark.django_db
def test_missing_line_tax_and_cost_are_not_apportioned_by_turnover(menu_context):
    s = menu_context
    a, b = recipe(s, "First", "1"), recipe(s, "Second", "1")
    receipt(s, [(a, "1", "118", "18"), (b, "1", "236", "36")], cost="20", snapshot=False)
    result = run(s)
    assert len(result["rows"]) == 2
    for row in result["rows"]:
        assert row["gross_sales"] in ("118.00", "236.00")
        assert row["net_sales"] is None and row["cogs"] is None
        assert row["food_cost_percent"] is None and row["classification"] == "Unclassified"
    assert result["summary"]["net_sales"] is None


@pytest.mark.django_db
def test_paid_item_refund_reduces_sales_but_does_not_reverse_consumed_cost(menu_context):
    s = menu_context
    a = recipe(s, "Meal", "2")
    r, snapshots = receipt(s, [(a, "1", "118", "18"), (a, "1", "118", "18")], cost="40")
    refund_journal = journal(s, "REFUND-1")
    POSItemReturn.objects.create(snapshot=snapshots[0], reference="REFUND-1",
                                 disposition="consumed", reason="Synthetic return",
                                 status="paid", requested_by=s["user"], approved_by=s["user"],
                                 paid_by=s["user"], paid_at=timezone.now(), journal=refund_journal,
                                 cashflow=cashflow(s, "118", "REFUND-1", outgoing=True))
    POSItemReturn.objects.create(snapshot=snapshots[1], reference="PENDING-1",
                                 disposition="consumed", reason="Not paid",
                                 requested_by=s["user"])
    row = run(s)["rows"][0]
    assert row["quantity"] == "2.0000" and row["returned_quantity"] == "1.0000"
    assert row["net_sales"] == "100.00" and row["cogs"] == "40.00"
    assert row["gross_profit"] == "60.00" and row["food_cost_percent"] == "40.00"
    assert row["refund_transactions"] == 1
    assert run(s, s["today"] + timedelta(days=1))["rows"] == []

@pytest.mark.django_db
def test_unverified_import_currency_never_aggregates_across_properties(menu_context):
    s = menu_context
    a = recipe(s, "Local menu", "1")
    line = import_batch(s, a, "LOCAL", quantity="1", revenue="100")
    line.batch.process(s["user"])
    other = recipe(s, "Other menu", "1", outlet=s["other"])
    foreign = import_batch(s, other, "OTHER", quantity="1", revenue="500")
    POSSaleLine.objects.filter(pk=foreign.pk).update(inventory_changes_applied=True, cost_of_goods_sold=D("30"))
    out = build_menu_intelligence(branch_ids=[s["branch"].pk, s["outside"].pk],
                                   start_date=s["today"], end_date=s["today"])
    assert len(out["rows"]) == 2
    assert out["summary"]["net_sales"] is None
    assert out["summary"]["currency_compatible"] is False
    assert all(row["currency"] is None for row in out["rows"])
