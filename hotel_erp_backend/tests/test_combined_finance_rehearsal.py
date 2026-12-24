"""Synthetic combined AXIS acceptance: actual till receipt -> posted property GL -> statements."""
from datetime import timedelta
from decimal import Decimal as D
from uuid import uuid4

import pytest
from django.test import override_settings
from django.utils import timezone

from apps.departments.models import Branch
from apps.finance.ledger_models import LedgerJournal, LedgerLine, OperationalAccountMapping
from apps.finance.models import CashFlow, PaymentMethod
from apps.hospitality.models import POSCashReceipt
from apps.inventory.models import Category, InventoryBalance, InventoryBatch, Item, StoreLocation, StockLedger, UnitOfMeasure
from apps.materials_control.models import FiscalPeriod, OutletAssignment, Recipe, RecipeIngredient
from apps.sales.models import RetailCashSale
from .test_combined_workspace import MODULES, token_client
from .test_hospitality_api import operational_context

FIN = "/api/v1/financial-reports/"
HOTEL = "/api/v1/hospitality-pos-checks/"
H_TILL = "/api/v1/hospitality-cashier-sessions/"
RETAIL = "/api/v1/retail-checkout/"


def post(client, url, data=None, expected=200):
    response = client.post(url, data or {}, format="json")
    assert response.status_code == expected, (url, response.data)
    return response.data


def get(client, url, params=None, expected=200):
    response = client.get(url, params or {})
    assert response.status_code == expected, (url, response.data)
    return response.data


def setup_finance(branch, day, fm, gm, cash, stock):
    FiscalPeriod.objects.create(branch=branch, name="Synthetic rehearsal period",
                                start_date=day-timedelta(days=1), end_date=day+timedelta(days=1))
    for code, kind in (("cash", "asset"), ("inventory", "asset"), ("capital", "equity"),
                       ("revenue", "revenue"), ("tax", "liability"), ("cogs", "expense")):
        post(fm, FIN+"accounts/", {"code": code, "name": code, "kind": kind,
                                 "report_group": code, "is_cash": code == "cash"}, 201)
    opening = post(fm, FIN+"journals/", {"source_key": "verified-synthetic-opening",
                   "business_date": str(day-timedelta(days=1)), "is_opening": True,
                   "evidence": "Synthetic cash count and valued physical stock",
                   "lines": [{"account": "cash", "debit": str(cash), "credit": "0.00"},
                             {"account": "inventory", "debit": str(stock), "credit": "0.00"},
                             {"account": "capital", "debit": "0.00", "credit": str(cash+stock)}]}, 201)
    url = FIN+"journals/"+opening["id"]+"/"
    post(gm, url+"approve/")
    post(fm, url+"post/")


def amounts(data, report):
    return {r["label"]: D(r["amount"]) for r in data[report]}


def check_report(fm, day, *, revenue, cogs, opening_cash, gross, inventory, liabilities, equity):
    report = get(fm, FIN+"statements/", {"start": str(day), "end": str(day)})
    profit = amounts(report, "profit_and_loss")
    balance = amounts(report, "balance_sheet")
    flow = amounts(report, "cash_flow")
    trial = {r["label"]: (D(r["debit"]), D(r["credit"])) for r in report["trial_balance"]}
    assert profit["revenue"] == revenue and profit["cogs"] == cogs
    assert profit["Net profit / loss"] == revenue-cogs
    assert balance["inventory"] == inventory
    assert balance["Total assets"] == opening_cash+gross+inventory
    assert balance["Total liabilities"] == liabilities
    assert balance["Total equity"] == equity
    assert balance["Unreconciled difference"] == 0
    assert flow["Opening Cash"] == opening_cash and flow["Closing Cash"] == opening_cash+gross
    assert flow["Operating"] == gross and flow["Difference"] == 0
    indirect = amounts(report, "cash_flow_indirect")
    assert indirect["Difference from direct operating cash"] == 0
    assert indirect["Cash reconciliation difference"] == 0
    assert sum(d for d,c in trial.values()) == sum(c for d,c in trial.values())
    return report


@pytest.mark.django_db
def test_combined_native_sales_reconcile_to_posted_property_statements(operational_context):
    c = operational_context
    hotel = c["a"]
    market = Branch.objects.create(name="Synthetic AXIS Market")
    market_store = StoreLocation.objects.create(branch=market, name="Synthetic retail till")
    hotel_store = c["outlet_a"]
    day = timezone.localdate()

    def client_for(role, label, branch):
        _, employee = c["staff"](role, label, branch)
        return token_client(employee), employee

    hotel_cashier, hc = client_for("Cashier", "rehearsal-h-cashier", hotel)
    hotel_fm, hf = client_for("Financial Manager", "rehearsal-h-finance", hotel)
    hotel_gm, hg = client_for("General Manager", "rehearsal-h-manager", hotel)
    retail_cashier, rc = client_for("Cashier", "rehearsal-r-cashier", market)
    retail_fm, rf = client_for("Financial Manager", "rehearsal-r-finance", market)
    retail_gm, rg = client_for("General Manager", "rehearsal-r-manager", market)
    retail_cc, _ = client_for("Cost Controller", "rehearsal-r-controller", market)
    bartender = token_client(c["bar_person"])
    OutletAssignment.objects.create(employee=hc, outlet=hotel_store, is_active=True)
    OutletAssignment.objects.create(employee=rc, outlet=market_store, is_active=True)

    hotel_item = Item.objects.create(category=Category.objects.create(name="Synthetic ingredients"),
                                     name="Synthetic menu ingredient", unit="piece", reorder_level=0)
    hotel_balance = InventoryBalance.objects.create(item=hotel_item,store=hotel_store,
                                                     quantity_in_stock=2,weighted_average_cost=2000)
    batch = InventoryBatch.objects.create(item=hotel_item,store=hotel_store,quantity=2,
                                           remaining_quantity=2,unit_cost=2000)
    recipe = Recipe.objects.create(name="Synthetic meal", outlet=hotel_store, yield_quantity=1,
                                   target_food_cost_percent=30,selling_price=11800)
    RecipeIngredient.objects.create(recipe=recipe,item=hotel_item,quantity=D("1"))
    recipe.publish(hc.user)
    unit = UnitOfMeasure.objects.create(name="Synthetic retail piece",abbreviation="SRP")
    retail_item = Item.objects.create(category=Category.objects.create(name="Synthetic products"),
                                      name="Synthetic retail product",sku="AXIS-REHEARSAL",unit="piece",base_unit=unit,
                                      reorder_level=0,business_type="resale_revenue")
    retail_balance = InventoryBalance.objects.create(item=retail_item,store=market_store,
                                                      quantity_in_stock=4,weighted_average_cost=100)

    PaymentMethod.objects.create(name="Synthetic cash receipt only")
    codes = {k:k for k in ("cash","inventory","revenue","tax","cogs")}
    cfg = {str(hotel_store.pk): {"enabled": True, "native_only": True, "tax_inclusive": True,
                                "cash_payment_method": "Synthetic cash receipt only",
                                "recipe_tax_rates": {str(recipe.pk): "18"}, "accounts": codes}}
    with override_settings(AXIS_DEPLOYMENT_PROFILE="combined", AXIS_INDUSTRY_MODULES=MODULES,
                           AXIS_COMBINED_BRANCH_SECTORS={str(hotel.pk): "hospitality",str(market.pk): "retail"},
                           AXIS_RETAIL_CASH_PILOT=True, AXIS_RETAIL_FISCAL_POLICY="internal_test",
                           AXIS_RETAIL_CASH_PAYMENT_METHOD="Synthetic cash receipt only", POS_CASH_SETTLEMENT_CONFIG=cfg):
        setup_finance(hotel, day, hotel_fm, hotel_gm, D("500"), D("4000"))
        setup_finance(market, day, retail_fm, retail_gm, D("50"), D("400"))
        OperationalAccountMapping.objects.create(branch=market,outlet=market_store,profile="pos_cash",
            accounts=codes,status="approved",prepared_by=rf.user,reviewed_by=rg.user,
            evidence="Synthetic account mapping",review_note="Verified synthetic policy",reviewed_at=timezone.now())

        # Native hotel check and real cash-settlement endpoint, no external provider.
        h_till = post(hotel_cashier,H_TILL+"open/",{"outlet":str(hotel_store.pk),"opening_float":"500"},201)
        h_check = post(bartender,HOTEL,{"branch":str(hotel.pk),"outlet":str(hotel_store.pk),"reference":"REHEARSAL-HOTEL"},201)
        h_url = HOTEL+h_check["id"]+"/"
        post(bartender,h_url+"add-line/",{"recipe":str(recipe.pk),"quantity":"1","client_reference":"rehearsal-meal"},201)
        bill = get(hotel_cashier,h_url+"bill-preview/")
        payment = {"amount":"20000","bill_fingerprint":bill["bill_fingerprint"]}
        h_receipt = post(hotel_cashier,h_url+"settle-cash/",payment,201)
        assert post(hotel_cashier,h_url+"settle-cash/",payment)["receipt_number"] == h_receipt["receipt_number"]
        h = POSCashReceipt.objects.get(receipt_number=h_receipt["receipt_number"])
        assert h.gross == D("11800") and h.net == D("10000") and h.tax == D("1800") and h.cogs == D("2000")
        assert h.change == D("8200") and h.journal.status == "draft"
        hotel_balance.refresh_from_db(); batch.refresh_from_db()
        assert hotel_balance.quantity_in_stock == batch.remaining_quantity == 1

        # Native retail catalogue/basket quote, receipt and idempotent retry.
        offer = post(retail_cc,"/api/v1/retail-catalogue/",{
            "store":str(market_store.pk),"item":str(retail_item.pk),"unit":str(unit.pk),"barcodes":["00982"],
            "price":{"effective_date":str(day),"retail_price":"177.00","tax_category":"standard","tax_rate":"18",
                     "evidence":"Synthetic authorized price"}},201)
        r_till = post(retail_cashier,RETAIL+"tills/",{"store":str(market_store.pk),"opening_float":"50"},201)
        basket = {"store":str(market_store.pk),"lines":[{"offer":offer["id"],"quantity":"2"}]}
        quote = post(retail_cashier,RETAIL+"quote/",basket)
        request = dict(basket,till=r_till["id"],request_key=str(uuid4()),fingerprint=quote["fingerprint"],tendered="400",confirmed=True)
        rr = post(retail_cashier,RETAIL+"cash/",request,201)
        assert post(retail_cashier,RETAIL+"cash/",request)["receipt_number"] == rr["receipt_number"]
        r = RetailCashSale.objects.get(receipt_number=rr["receipt_number"])
        assert r.gross == D("354") and r.net == D("300") and r.tax == D("54") and r.cogs == D("200")
        assert r.change == D("46") and r.journal.status == "draft"
        retail_balance.refresh_from_db()
        assert retail_balance.quantity_in_stock == 2

        # Physical counts and journal review remain distinct; draft sales never
        # silently flow into posted GL. Receipts and stock movements are single-use.
        for receipt, store, branch in ((h,hotel_store,hotel),(r,market_store,market)):
            assert CashFlow.objects.filter(store=store,reference=receipt.receipt_number).count() == 1
            assert StockLedger.objects.filter(store=store,reference_id=receipt.pk).count() == 1
            lines = list(receipt.journal.lines.select_related("account"))
            assert all(row.account.branch_id==branch.pk for row in lines)
            assert sum(row.debit for row in lines)==sum(row.credit for row in lines)==receipt.gross+receipt.cogs
        before_h = check_report(hotel_fm,day,revenue=D(0),cogs=D(0),opening_cash=D(500),gross=D(0),inventory=D(4000),liabilities=D(0),equity=D(4500))
        before_r = check_report(retail_fm,day,revenue=D(0),cogs=D(0),opening_cash=D(50),gross=D(0),inventory=D(400),liabilities=D(0),equity=D(450))
        assert before_h != before_r
        stale = post(hotel_fm,FIN+"reconciliations/",{"account_code":"inventory","as_of":str(day),"source_type":"inventory",
                      "source_balance":"2000","evidence":"Synthetic physical remaining inventory; draft GL not posted"},201)
        assert get(hotel_fm,FIN+"reconciliations/",{"start":str(day),"end":str(day)})[0]["status"] == "variance"
        post(hotel_gm,FIN+"reconciliations/"+stale["id"]+"/confirm/",expected=400)

        # Property boundary applies to financial posting, not merely menu hiding.
        journal_url = FIN+"journals/"+str(h.journal_id)+"/"
        post(retail_gm,journal_url+"approve/",expected=400)
        post(hotel_fm,journal_url+"post/",expected=400)
        for receipt, gm, fm in ((h,hotel_gm,hotel_fm),(r,retail_gm,retail_fm)):
            url = FIN+"journals/"+str(receipt.journal_id)+"/"
            post(gm,url+"approve/"); post(fm,url+"post/")
            post(fm,url+"post/",expected=400)
        post(hotel_gm,FIN+"reconciliations/"+stale["id"]+"/confirm/",expected=400)
        assert get(hotel_fm,FIN+"reconciliations/",{"start":str(day),"end":str(day)})[0]["status"] == "stale"

        # Cash custody at close and independently verified account reconciliations.
        post(hotel_cashier,H_TILL+h_till["id"]+"/close/",{"closing_count":"12300","note":"Synthetic count"})
        ht = get(hotel_cashier,H_TILL+h_till["id"]+"/cash-summary/")
        assert D(ht["expected_cash"]) == D("12300") and D(ht["variance"])==0 and ht["receipt_count"]==1
        rt = post(retail_cashier,RETAIL+"tills/"+r_till["id"]+"/close/",{"closing_count":"404"})
        assert D(rt["variance"]) == 0
        for fm, gm, cash_count, physical_inventory in ((hotel_fm,hotel_gm,"12300","2000"),(retail_fm,retail_gm,"404","200")):
            for code, balance in (("cash",cash_count),("inventory",physical_inventory)):
                rec = post(fm,FIN+"reconciliations/",{"account_code":code,"as_of":str(day),"source_type":code,
                           "source_balance":balance,"evidence":"Synthetic independent physical count"},201)
                confirm = FIN+"reconciliations/"+rec["id"]+"/confirm/"
                post(fm,confirm,expected=400)
                post(gm,confirm)
                row = next(v for v in get(fm,FIN+"reconciliations/",{"start":str(day),"end":str(day)}) if v["id"]==rec["id"])
                assert row["status"]=="confirmed" and D(row["difference"])==0

        check_report(hotel_fm,day,revenue=D(10000),cogs=D(2000),opening_cash=D(500),gross=D(11800),inventory=D(2000),liabilities=D(1800),equity=D(12500))
        check_report(retail_fm,day,revenue=D(300),cogs=D(200),opening_cash=D(50),gross=D(354),inventory=D(200),liabilities=D(54),equity=D(550))
        get(hotel_fm,FIN+"statements/",{"start":str(day),"end":str(day),"branch":str(market.pk)},expected=403)
        get(retail_fm,FIN+"statements/",{"start":str(day),"end":str(day),"branch":str(hotel.pk)},expected=403)
        get(hotel_cashier,FIN+"statements/",{"start":str(day),"end":str(day)},expected=403)
        assert LedgerJournal.objects.filter(branch=hotel).count() == LedgerJournal.objects.filter(branch=market).count() == 2
        for branch in (hotel,market):
            assert LedgerLine.objects.filter(journal__branch=branch).count()==8
