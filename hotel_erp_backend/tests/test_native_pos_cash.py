from datetime import timedelta
from uuid import uuid4
from decimal import Decimal as D

import pytest
from django.utils import timezone
from django.test import override_settings
from apps.finance.ledger_models import LedgerAccount, LedgerJournal
from apps.finance.models import CashFlow, PaymentMethod
from apps.hospitality.models import POSCashReceipt, POSCashReversal, CashierSession, POSCheck, POSOrderLine, POSTable
from apps.finance.ledger_service import approve_journal, post_journal
from apps.hospitality.cash_settlement import inclusive_tax
from apps.inventory.models import Category, Item, InventoryBalance, InventoryBatch, StockLedger
from apps.materials_control.models import FiscalPeriod, OutletAssignment, Recipe, RecipeIngredient
from rest_framework.exceptions import ValidationError
from .test_hospitality_api import operational_context


def test_tax_calculation():
    assert inclusive_tax(D("118.00"), "18") == D("18.00")
    assert inclusive_tax(D("100.00"), "0") == D("0.00")
    with pytest.raises(ValidationError):
        inclusive_tax(D("100.00"), "NaN")


@pytest.mark.django_db
@pytest.mark.parametrize("with_fee,with_refund",[(False,False),(True,False),(True,True)])
def test_cash_settlement_atomic_retry_and_draft_journal(operational_context,with_fee,with_refund):
    c = operational_context
    cashier, employee = c["staff"]("Cashier", "cashier-native", c["a"])
    OutletAssignment.objects.create(employee=employee, outlet=c["outlet_a"], is_active=True)
    table = POSTable.objects.create(branch=c["a"],outlet=c["outlet_a"],code="CASH-T01",seats=4)
    check = POSCheck.objects.create(branch=c["a"], outlet=c["outlet_a"], table=table, reference="NATIVE-CASH",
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
    availability="/api/v1/hospitality-pos-tables/availability/"
    def table_state():
        rows=c["bartender"].get(availability,{"outlet":str(c["outlet_a"].pk)})
        assert rows.status_code==200,rows.data
        return next(r for r in rows.data if r["id"]==str(table.pk))
    assert table_state()["service_state"]=="occupied"
    assert c["bartender"].post(url+"clear-table/",{},format="json").status_code==400
    assert cashier.post(url+"request-table-bill/",{},format="json").status_code==403
    preview_before=cashier.get(url+"bill-preview/")
    request_bill=c["bartender"].post(url+"request-table-bill/",{},format="json")
    assert request_bill.status_code==200,request_bill.data
    assert c["bartender"].post(url+"request-table-bill/",{},format="json").data["bill_requested_at"]==request_bill.data["bill_requested_at"]
    assert table_state()["service_state"]=="bill_requested"
    preview=cashier.get(url+"bill-preview/")
    assert preview.data["bill_fingerprint"]==preview_before.data["bill_fingerprint"]
    assert preview.status_code==200, preview.data
    data={"amount":"20000","bill_fingerprint":preview.data["bill_fingerprint"]}
    assert cashier.post(url+"settle-cash/",data,format="json").status_code==400
    assert POSCashReceipt.objects.count()==0
    cfg={str(c["outlet_a"].pk): {"enabled":True, "native_only":True, "tax_inclusive":True,
        "cash_payment_method":"Native cash test", "recipe_tax_rates":{str(recipe.pk):"18"},
        "accounts":{"cash":"cash","revenue":"rev","tax":"tax","inventory":"inv","cogs":"cogs"}}}
    cfg[str(c["outlet_a"].pk)]["extra_charges"]={"enabled":True,"tax_and_revenue_approved":True,"types":{"service":{"label":"Service fee","amount":"1180","tax_rate":"18","revenue_account":"fee"}}}
    with override_settings(POS_CASH_SETTLEMENT_CONFIG=cfg):
        if with_fee:
            supervisor,supervisor_employee=c["staff"]("Bar Supervisor","fee-supervisor",c["a"])
            OutletAssignment.objects.create(employee=supervisor_employee,outlet=c["outlet_a"],is_active=True)
            op={"action":"extra_charge","request_id":str(uuid4()),"reason":"Approved service fee","charge_code":"service","bill_fingerprint":data["bill_fingerprint"]}
            fee_result=supervisor.post(url+"bill-operation/",op,format="json")
            assert fee_result.status_code==201,fee_result.data
            assert supervisor.post(url+"bill-operation/",op,format="json").status_code==200
            assert cashier.post(url+"settle-cash/",data,format="json").status_code==400
            updated=cashier.get(url+"bill-preview/").data
            assert updated["draft_total"]=="12980.00" and updated["extra_charge_total"]=="1180.00"
            data["bill_fingerprint"]=updated["bill_fingerprint"]
        assert c["bartender"].post(url+"settle-cash/",data,format="json").status_code==403
        assert cashier.post(url+"settle-cash/",dict(data,bill_fingerprint="stale"),format="json").status_code==400
        validated=cashier.post(url+"settlement-preflight/",dict(data,method="cash"),format="json")
        assert validated.status_code==200,validated.data
        assert validated.data["settlement_enabled"] is True
        assert POSCashReceipt.objects.count()==0
        assert available_menu()['available_servings']=='10'
        batch.refresh_from_db()
        assert batch.remaining_quantity==D("10")
        first=cashier.post(url+"settle-cash/",data,format="json")
        assert first.status_code==201,first.data
        assert first.data["change"]==("7020.00" if with_fee else "8200.00")
        assert first.data["tax"]==("1980.00" if with_fee else "1800.00")
        assert first.data["journal_status"]=="draft"
        retry=cashier.post(url+"settle-cash/",data,format="json")
        assert retry.status_code==200,retry.data
        assert retry.data["receipt_number"]==first.data["receipt_number"]
        assert cashier.post(url+"settle-cash/",dict(data,amount="21000"),format="json").status_code==400
    receipt=POSCashReceipt.objects.get(pos_check=check)
    check.refresh_from_db()
    bal.refresh_from_db()
    assert check.status=="settled"
    assert table_state()["service_state"]=="to_clear"
    premature=c["bartender"].post("/api/v1/hospitality-pos-checks/",{"branch":str(c["a"].pk),"outlet":str(c["outlet_a"].pk),"table":str(table.pk),"reference":"CASH-T01-NEXT"},format="json")
    assert premature.status_code==400,premature.data
    assert "cleared" in str(premature.data)
    assert cashier.post(url+"clear-table/",{},format="json").status_code==403
    cleared=c["bartender"].post(url+"clear-table/",{},format="json")
    assert cleared.status_code==200,cleared.data
    assert c["bartender"].post(url+"clear-table/",{},format="json").data["table_cleared_at"]==cleared.data["table_cleared_at"]
    assert table_state()["service_state"]=="available"
    assert POSCashReceipt.objects.filter(pos_check=check).count()==1
    report_client,_=c["staff"]("Financial Manager","native-report-fm",c["a"])
    report_url="/api/v1/financial-reports/pos-sales/"
    report=report_client.get(report_url,{"start":today.isoformat(),"end":today.isoformat(),"view_by":"receipt","reference":receipt.receipt_number})
    assert report.status_code==200,report.data
    report_row=report.data["pos_sales"][0]
    assert report_row["cash"]==str(receipt.gross) and report_row["journal_status"]=="draft" and report_row["recognized_net_before_refunds"] is None
    detail=report_client.get(report_url+str(check.pk)+"/details/")
    assert detail.status_code==200 and detail.data["receipt"][0]["receipt_no"]==receipt.receipt_number
    assert bal.quantity_in_stock==D("9")
    assert available_menu()['available_servings']=='9'
    batch.refresh_from_db()
    assert batch.remaining_quantity==D("9")
    movement=StockLedger.objects.get(reference_id=receipt.pk)
    assert movement.store_id==c['outlet_a'].pk and movement.quantity_out==D('1')
    assert movement.reference_type=='pos_depletion'
    assert CashFlow.objects.filter(reference=receipt.receipt_number).count()==1
    assert StockLedger.objects.filter(reference_id=receipt.pk).count()==1
    assert sum(x.debit for x in receipt.journal.lines.all())==sum(x.credit for x in receipt.journal.lines.all())==D("14980" if with_fee else "13800")
    assert receipt.journal.lines.filter(account__code="fee").count()==int(with_fee)
    if with_fee:
        assert receipt.journal.lines.get(account__code="fee").credit==D("1000")
    assert cashier.get(url+"cash-receipt/").status_code==200
    assert c["other"].get(url+"cash-receipt/").status_code in (403,404)

    session_url=f"/api/v1/hospitality-cashier-sessions/{receipt.session_id}/"
    summary=cashier.get(session_url+"cash-summary/")
    assert summary.status_code==200,summary.data
    assert summary.data["expected_cash"]==("12980.00" if with_fee else "11800.00")
    if with_refund:
        gm,gm_person=c["staff"]("General Manager","refund-gm",c["a"])
        fm,fm_person=c["staff"]("Financial Manager","refund-fm",c["a"])
        outside,_=c["staff"]("General Manager","refund-other",c["b"])
        approve_journal(actor=gm_person.user,branch_id=c["a"].pk,journal_id=receipt.journal_id)
        post_journal(actor=fm_person.user,branch_id=c["a"].pk,journal_id=receipt.journal_id)
        reason={"reason":"Guest approved full refund"}
        assert cashier.post(url+"request-cash-reversal/",reason,format="json").status_code==400
        cfg[str(c["outlet_a"].pk)]["refunds"]={"enabled":True,"full_cash_no_stock_recovery_approved":True,"tax_reversal_approved":True}
        with override_settings(POS_CASH_SETTLEMENT_CONFIG=cfg):
            requested=cashier.post(url+"request-cash-reversal/",reason,format="json")
            assert requested.status_code==201,requested.data
            assert cashier.post(url+"request-cash-reversal/",reason,format="json").status_code==200
            payout={"confirmed":True,"note":"Cash returned to customer"}
            assert cashier.post(url+"record-cash-refund/",payout,format="json").status_code==400
            assert cashier.post(session_url+"close/",{"closing_count":"12980","note":""},format="json").status_code==400
            review="/api/v1/financial-reports/cash-reversals/"+requested.data["id"]+"/review/"
            decision={"decision":"approve","note":"Original receipt verified"}
            assert outside.post(review,decision,format="json").status_code==404
            assert fm.post(review,decision,format="json").status_code==403
            approved=gm.post(review,decision,format="json")
            assert approved.status_code==200,approved.data
            assert cashier.post(url+"record-cash-refund/",dict(payout,confirmed=False),format="json").status_code==400
            paid=cashier.post(url+"record-cash-refund/",payout,format="json")
            assert paid.status_code==201,paid.data
            assert cashier.post(url+"record-cash-refund/",payout,format="json").status_code==200
            refund=POSCashReversal.objects.get(receipt=receipt)
            assert refund.status=="paid" and refund.journal.status=="draft"
            assert sum(x.debit for x in refund.journal.lines.all())==sum(x.credit for x in refund.journal.lines.all())==D("12980")
            assert refund.journal.lines.get(account__code="fee").debit==D("1000")
            assert not refund.journal.lines.filter(account__code__in=("cogs","inv")).exists()
            assert CashFlow.objects.filter(reference=refund.reference).count()==1
            bal.refresh_from_db()
            assert bal.quantity_in_stock==D("9")
            assert StockLedger.objects.filter(reference_id=receipt.pk).count()==1
            assert cashier.get(url+"cash-receipt/").data["status"]=="refunded"
            summary=cashier.get(session_url+"cash-summary/").data
            assert summary["expected_cash"]=="0.00" and summary["cash_refunds"]=="12980.00"
            assert cashier.post(session_url+"close/",{"closing_count":"0","note":""},format="json").status_code==200
        return
    assert cashier.post(session_url+"close/",{"closing_count":"11700","note":""},format="json").status_code==400
    closed=cashier.post(session_url+"close/",{"closing_count":"11700","note":"Count variance verified"},format="json")
    assert closed.status_code==200,closed.data
    assert cashier.get(session_url+"cash-summary/").data["variance"]==("-1280.00" if with_fee else "-100.00")
