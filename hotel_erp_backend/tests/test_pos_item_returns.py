from datetime import timedelta
from uuid import uuid4
from decimal import Decimal as D

import pytest
from django.utils import timezone
from django.test import override_settings
from apps.finance.ledger_models import LedgerAccount, LedgerJournal
from apps.finance.models import CashFlow, PaymentMethod
from apps.hospitality.models import POSCashReceipt, POSCashReversal, CashierSession, POSCheck, POSOrderLine
from apps.finance.ledger_service import approve_journal, post_journal
from apps.hospitality.cash_settlement import inclusive_tax
from apps.inventory.models import Category, Item, InventoryBalance, InventoryBatch, StockLedger
from apps.materials_control.models import FiscalPeriod, OutletAssignment, Recipe, RecipeIngredient
from rest_framework.exceptions import ValidationError
from .test_hospitality_api import operational_context


from apps.hospitality.models import POSItemReturn,POSCashLineSnapshot
from apps.finance.pos_report_centre import build_rows
from apps.hospitality.day_close import report as day_report

@pytest.mark.django_db
def test_item_return_preserves_other_line_and_original_stock(operational_context):
    c = operational_context
    cashier, employee = c["staff"]("Cashier", "cashier-native", c["a"])
    OutletAssignment.objects.create(employee=employee, outlet=c["outlet_a"], is_active=True)
    check = POSCheck.objects.create(branch=c["a"], outlet=c["outlet_a"], reference="NATIVE-CASH",
                                    opened_by=c["bar_person"])
    item = Item.objects.create(category=Category.objects.create(name="Cash ingredients"),
        name="Cash item", unit="piece", reorder_level=0)
    bal = InventoryBalance.objects.create(item=item, store=c["outlet_a"], quantity_in_stock=10,
                                          weighted_average_cost=2000)
    batch = InventoryBatch.objects.create(item=item,store=c["outlet_a"],quantity=10,remaining_quantity=10,unit_cost=2000)
    recipe = Recipe.objects.create(name="Cash menu", outlet=c["outlet_a"], yield_quantity=1,
                                   target_food_cost_percent=30, selling_price=11800)
    RecipeIngredient.objects.create(recipe=recipe, item=item, quantity=D("1"))
    recipe.publish(employee.user)
    POSOrderLine.objects.create(pos_check=check, recipe=recipe, client_reference="line-cash",
        item_name_snapshot=recipe.name, quantity=1, unit_price_snapshot=11800, line_total=11800,
        entered_by=c["bar_person"])
    POSOrderLine.objects.create(pos_check=check,recipe=recipe,client_reference="line-cash-second",item_name_snapshot=recipe.name,quantity=1,unit_price_snapshot=11800,line_total=11800,entered_by=c["bar_person"])
    menu_url='/api/v1/hospitality-pos-checks/menu/'
    menu_params={'outlet':str(c['outlet_a'].pk)}
    def available_menu():
        result=cashier.get(menu_url,menu_params)
        assert result.status_code==200,result.data
        return next(r for r in result.data if r['id']==str(recipe.pk))
    assert available_menu()['available_servings']=='10'
    assert available_menu()['stock_status']=='available'
    today = timezone.localdate()
    CashierSession.objects.create(branch=c["a"], outlet=c["outlet_a"], cashier=employee,
        opened_at=timezone.now(), opening_float=0)
    period = FiscalPeriod.objects.create(branch=c["a"], name="Cash test period",
        start_date=today-timedelta(days=2), end_date=today+timedelta(days=5))
    LedgerJournal.objects.create(branch=c["a"], period=period, source_key="test-opening",
        business_date=today-timedelta(days=1), evidence="Test opening fixture", is_opening=True,
        status="posted", prepared_by=employee.user)
    for code, kind, cash in [("cash","asset",True), ("rev","revenue",False),
        ("tax","liability",False), ("inv","asset",False), ("cogs","expense",False), ("fee","revenue",False)]:
        LedgerAccount.objects.create(branch=c["a"], code=code, name=code,
                                     kind=kind, is_cash=cash, report_group=code)
    PaymentMethod.objects.create(name="Native cash test")
    url=f"/api/v1/hospitality-pos-checks/{check.pk}/"
    preview=cashier.get(url+"bill-preview/")
    assert preview.status_code==200, preview.data
    data={"amount":"30000","bill_fingerprint":preview.data["bill_fingerprint"]}
    assert cashier.post(url+"settle-cash/",data,format="json").status_code==400
    assert POSCashReceipt.objects.count()==0
    cfg={str(c["outlet_a"].pk): {"enabled":True, "native_only":True, "tax_inclusive":True,
        "cash_payment_method":"Native cash test", "recipe_tax_rates":{str(recipe.pk):"18"},
        "accounts":{"cash":"cash","revenue":"rev","tax":"tax","inventory":"inv","cogs":"cogs"}}}
    cfg[str(c["outlet_a"].pk)]["extra_charges"]={"enabled":True,"tax_and_revenue_approved":True,"types":{"service":{"label":"Service fee","amount":"1180","tax_rate":"18","revenue_account":"fee"}}}
    cfg[str(c["outlet_a"].pk)]["refunds"]={"enabled":True,"full_cash_no_stock_recovery_approved":True,"item_cash_no_stock_recovery_approved":True,"tax_reversal_approved":True}
    gm,gmp=c["staff"]("General Manager","item-return-gm",c["a"])
    fm,fmp=c["staff"]("Financial Manager","item-return-fm",c["a"])
    outside,_=c["staff"]("General Manager","item-return-other",c["b"])
    with override_settings(POS_CASH_SETTLEMENT_CONFIG=cfg):
        sale=cashier.post(url+"settle-cash/",data,format="json")
        assert sale.status_code==201,sale.data
        receipt=POSCashReceipt.objects.get(pos_check=check)
        assert receipt.gross==D("23600")
        snapshots=list(receipt.line_snapshots.all())
        assert len(snapshots)==2 and all(s.tax==D("1800") for s in snapshots)
        payload=dict(snapshot=str(snapshots[0].pk),disposition="consumed",reason="Guest complaint approved for review")
        assert cashier.post(url+"request-item-return/",payload,format="json").status_code==400
        approve_journal(actor=gmp.user,branch_id=c["a"].pk,journal_id=receipt.journal_id)
        post_journal(actor=fmp.user,branch_id=c["a"].pk,journal_id=receipt.journal_id)
        assert cashier.post(url+"request-item-return/",dict(payload,disposition="restock"),format="json").status_code==400
        request=cashier.post(url+"request-item-return/",payload,format="json")
        assert request.status_code==201,request.data
        assert cashier.post(url+"request-item-return/",payload,format="json").status_code==200
        assert cashier.post(url+"request-cash-reversal/",{"reason":"Attempt duplicate full refund"},format="json").status_code==400
        review="/api/v1/financial-reports/item-returns/"+request.data["id"]+"/review/"
        decision=dict(decision="approve",note="Verified original item and reason")
        assert outside.post(review,decision,format="json").status_code==404
        assert fm.post(review,decision,format="json").status_code==403
        payout=dict(return_id=request.data["id"],confirmed=True,note="Cash physically returned to guest")
        assert cashier.post(url+"record-item-refund/",payout,format="json").status_code==400
        assert gm.post(review,decision,format="json").status_code==200
        assert cashier.post(url+"record-item-refund/",dict(payout,confirmed=False),format="json").status_code==400
        paid=cashier.post(url+"record-item-refund/",payout,format="json");assert paid.status_code==201,paid.data
        assert cashier.post(url+"record-item-refund/",payout,format="json").status_code==200
        row=POSItemReturn.objects.get(pk=request.data["id"])
        assert row.journal.lines.get(account__code="rev").debit==D("10000")
        assert row.journal.lines.get(account__code="tax").debit==D("1800")
        assert row.journal.lines.get(account__code="cash").credit==D("11800")
        assert not row.journal.lines.filter(account__code__in=("inv","cogs")).exists()
        bal.refresh_from_db();batch.refresh_from_db()
        assert bal.quantity_in_stock==8 and batch.remaining_quantity==8
        assert CashFlow.objects.filter(reference=row.reference).count()==1
        assert not StockLedger.objects.filter(reference_id=row.pk).exists()
        assert len(cashier.get(url+"cash-receipt/").data["returnable_lines"])==1
        summary=cashier.get(f"/api/v1/hospitality-cashier-sessions/{receipt.session_id}/cash-summary/").data
        assert summary["expected_cash"]=="11800.00"
        approve_journal(actor=gmp.user,branch_id=c["a"].pk,journal_id=row.journal_id)
        post_journal(actor=fmp.user,branch_id=c["a"].pk,journal_id=row.journal_id)
        assert build_rows("refund-payouts",c["a"].pk,(today,today),c["outlet_a"].pk)[0]["amount"]==D("11800")
        daily=day_report(c["outlet_a"],today)
        assert daily["cash_refunds"]=="11800.00" and daily["net_sales_excluding_tax"]=="10000.00"
