from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.utils import timezone
from django.test import override_settings
from apps.finance.ledger_models import LedgerAccount, LedgerJournal
from apps.finance.models import CashFlow, PaymentMethod
from apps.hospitality.models import POSCashReceipt, CashierSession, POSCheck, POSOrderLine
from apps.hospitality.cash_settlement import inclusive_tax
from apps.inventory.models import Category, Item, InventoryBalance, StockLedger
from apps.materials_control.models import FiscalPeriod, OutletAssignment, Recipe, RecipeIngredient
from rest_framework.exceptions import ValidationError
from .test_hospitality_api import operational_context


def test_tax_calculation():
    assert inclusive_tax(D("118.00"), "18") == D("18.00")
    assert inclusive_tax(D("100.00"), "0") == D("0.00")
    with pytest.raises(ValidationError):
        inclusive_tax(D("100.00"), "NaN")


@pytest.mark.django_db
def test_cash_settlement_atomic_retry_and_draft_journal(operational_context):
    c = operational_context
    cashier, employee = c["staff"]("Cashier", "cashier-native", c["a"])
    OutletAssignment.objects.create(employee=employee, outlet=c["outlet_a"], is_active=True)
    check = POSCheck.objects.create(branch=c["a"], outlet=c["outlet_a"], reference="NATIVE-CASH",
                                    opened_by=c["bar_person"])
    item = Item.objects.create(category=Category.objects.create(name="Cash ingredients"),
        name="Cash item", unit="piece", reorder_level=0)
    bal = InventoryBalance.objects.create(item=item, store=c["outlet_a"], quantity_in_stock=10,
                                          weighted_average_cost=2000)
    recipe = Recipe.objects.create(name="Cash menu", outlet=c["outlet_a"], yield_quantity=1,
                                   target_food_cost_percent=30, selling_price=11800)
    RecipeIngredient.objects.create(recipe=recipe, item=item, quantity=D("1"))
    recipe.publish(employee.user)
    POSOrderLine.objects.create(pos_check=check, recipe=recipe, client_reference="line-cash",
        item_name_snapshot=recipe.name, quantity=1, unit_price_snapshot=11800, line_total=11800,
        entered_by=c["bar_person"])
    today = timezone.localdate()
    CashierSession.objects.create(branch=c["a"], outlet=c["outlet_a"], cashier=employee,
        opened_at=timezone.now(), opening_float=0)
    period = FiscalPeriod.objects.create(branch=c["a"], name="Cash test period",
        start_date=today-timedelta(days=2), end_date=today+timedelta(days=5))
    LedgerJournal.objects.create(branch=c["a"], period=period, source_key="test-opening",
        business_date=today-timedelta(days=1), evidence="Test opening fixture", is_opening=True,
        status="posted", prepared_by=employee.user)
    for code, kind, cash in [("cash","asset",True), ("rev","revenue",False),
        ("tax","liability",False), ("inv","asset",False), ("cogs","expense",False)]:
        LedgerAccount.objects.create(branch=c["a"], code=code, name=code,
                                     kind=kind, is_cash=cash, report_group=code)
    PaymentMethod.objects.create(name="Native cash test")
    url=f"/api/v1/hospitality-pos-checks/{check.pk}/"
    preview=cashier.get(url+"bill-preview/")
    assert preview.status_code==200, preview.data
    data={"amount":"20000","bill_fingerprint":preview.data["bill_fingerprint"]}
    assert cashier.post(url+"settle-cash/",data,format="json").status_code==400
    assert POSCashReceipt.objects.count()==0
    cfg={str(c["outlet_a"].pk): {"enabled":True, "native_only":True, "tax_inclusive":True,
        "cash_payment_method":"Native cash test", "recipe_tax_rates":{str(recipe.pk):"18"},
        "accounts":{"cash":"cash","revenue":"rev","tax":"tax","inventory":"inv","cogs":"cogs"}}}
    with override_settings(POS_CASH_SETTLEMENT_CONFIG=cfg):
        assert c["bartender"].post(url+"settle-cash/",data,format="json").status_code==403
        assert cashier.post(url+"settle-cash/",dict(data,bill_fingerprint="stale"),format="json").status_code==400
        validated=cashier.post(url+"settlement-preflight/",dict(data,method="cash"),format="json")
        assert validated.status_code==200,validated.data
        assert validated.data["settlement_enabled"] is True
        assert POSCashReceipt.objects.count()==0
        first=cashier.post(url+"settle-cash/",data,format="json")
        assert first.status_code==201,first.data
        assert first.data["change"]=="8200.00"
        assert first.data["tax"]=="1800.00"
        assert first.data["journal_status"]=="draft"
        retry=cashier.post(url+"settle-cash/",data,format="json")
        assert retry.status_code==200,retry.data
        assert retry.data["receipt_number"]==first.data["receipt_number"]
        assert cashier.post(url+"settle-cash/",dict(data,amount="21000"),format="json").status_code==400
    receipt=POSCashReceipt.objects.get(pos_check=check)
    check.refresh_from_db()
    bal.refresh_from_db()
    assert check.status=="settled"
    assert bal.quantity_in_stock==D("9")
    assert CashFlow.objects.filter(reference=receipt.receipt_number).count()==1
    assert StockLedger.objects.filter(reference_id=receipt.pk).count()==1
    assert sum(x.debit for x in receipt.journal.lines.all())==sum(x.credit for x in receipt.journal.lines.all())==D("13800")
    assert cashier.get(url+"cash-receipt/").status_code==200
    assert c["other"].get(url+"cash-receipt/").status_code in (403,404)

    session_url=f"/api/v1/hospitality-cashier-sessions/{receipt.session_id}/"
    summary=cashier.get(session_url+"cash-summary/")
    assert summary.status_code==200,summary.data
    assert summary.data["expected_cash"]=="11800.00"
    assert cashier.post(session_url+"close/",{"closing_count":"11700","note":""},format="json").status_code==400
    closed=cashier.post(session_url+"close/",{"closing_count":"11700","note":"Count variance verified"},format="json")
    assert closed.status_code==200,closed.data
    assert cashier.get(session_url+"cash-summary/").data["variance"]=="-100.00"
