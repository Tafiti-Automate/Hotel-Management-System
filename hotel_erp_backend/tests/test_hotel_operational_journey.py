"""One synthetic hotel day across real desk APIs, with no provider or live data."""
from datetime import datetime, time, timedelta
from decimal import Decimal as D

import pytest
from django.test import override_settings
from django.utils import timezone

from apps.finance.ledger_models import LedgerAccount, LedgerJournal
from apps.finance.models import CashFlow
from apps.hospitality.models import (
    AccommodationNight, FolioSettlement, GuestCheckout, GuestFolio, HotelNightAudit,
    POSAccountCharge, POSCashReceipt, POSCheck, POSDayClosure, POSTable, Reservation,
)
from apps.inventory.models import Category, InventoryBalance, InventoryBatch, Item, StockLedger
from apps.materials_control.models import FiscalPeriod, OutletAssignment, Recipe, RecipeIngredient
from .test_front_office_booking import ENDPOINT as BOOKING, configure, request_payload, send
from .test_hospitality_api import operational_context


@pytest.mark.django_db
def test_hotel_guest_restaurant_room_charge_checkout_and_sequential_night_audit(operational_context, monkeypatch):
    c = operational_context
    # A midday local timestamp avoids crossing a timezone boundary; a day in
    # the middle of the month isolates this test from month-end accrual gates.
    day = timezone.localdate().replace(day=15)
    now = [datetime.combine(day, time(12, 0), tzinfo=timezone.get_current_timezone())]
    monkeypatch.setattr(timezone, "now", lambda: now[0])
    branch, outlet = c["a"], c["outlet_a"]
    conf = configure(c)
    finance, manager = conf["finance"], conf["manager"]
    gm, gm_employee = c["staff"]("General Manager", "journey-gm", branch)
    waiter, waiter_employee = c["staff"]("Waiter", "journey-waiter", branch)
    chef, chef_employee = c["staff"]("Chef", "journey-chef", branch)
    cashier, cashier_employee = c["staff"]("Cashier", "journey-cashier", branch)
    for employee in (waiter_employee, chef_employee, cashier_employee):
        OutletAssignment.objects.create(employee=employee, outlet=outlet, is_active=True)

    def post_ok(client, path, values=None, code=201):
        response = client.post(path, values or {}, format="json")
        assert response.status_code == code, (path, response.data)
        return response.data

    def post_journal(journal_id):
        base = f"/api/v1/financial-reports/journals/{journal_id}/"
        assert post_ok(gm, base+"approve/", code=200)["status"] == "approved"
        assert post_ok(finance, base+"post/", code=200)["status"] == "posted"

    period = FiscalPeriod.objects.create(branch=branch, name="Journey period",
        start_date=day-timedelta(days=5), end_date=day+timedelta(days=5))
    LedgerJournal.objects.create(branch=branch, period=period, source_key="journey-opening",
        business_date=day-timedelta(days=1), evidence="Synthetic opening balance",
        status="posted", is_opening=True, prepared_by=conf["finance_person"].user)
    for code, kind, is_cash in (("ar","asset",False),("bank","asset",True),("room","revenue",False),
                                  ("restaurant","revenue",False),("tax","liability",False),
                                  ("inv","asset",False),("cogs","expense",False)):
        LedgerAccount.objects.create(branch=branch, code=code, name=code, kind=kind, is_cash=is_cash, report_group=code)

    values = dict(conf["values"], departure=(day+timedelta(days=1)).isoformat(),
                  rooms=conf["values"]["rooms"][:1])
    booking, quote = request_payload(c, values)
    assert D(quote["total"]) == D("118000")
    group = send(c["front"], "book-group", **booking)
    assert group.status_code == 201, group.data
    reservation_id = group.data["members"][0]["reservation_id"]
    checked = send(c["front"], "check-in", reservation_id=reservation_id)
    assert checked.status_code == 200, checked.data
    folio_id = checked.data["folio_id"]
    assert GuestFolio.objects.get(pk=folio_id).reservation_id == Reservation.objects.get(pk=reservation_id).pk

    table = POSTable.objects.create(branch=branch, outlet=outlet, code="J01", name="Journey Restaurant", seats=4)
    item = Item.objects.create(category=Category.objects.create(name="Journey food ingredients"),
        name="Synthetic ingredient", unit="piece", reorder_level=0)
    balance = InventoryBalance.objects.create(item=item, store=outlet, quantity_in_stock=10, weighted_average_cost=2000)
    batch = InventoryBatch.objects.create(item=item, store=outlet, quantity=10, remaining_quantity=10, unit_cost=2000)
    recipe = Recipe.objects.create(name="Journey restaurant meal", outlet=outlet, yield_quantity=1,
        target_food_cost_percent=30, selling_price=11800)
    RecipeIngredient.objects.create(recipe=recipe, item=item, quantity=D("1"))
    recipe.publish(cashier_employee.user)

    config = {str(outlet.pk): {"enabled":True, "native_only":True, "tax_inclusive":True,
        "recipe_tax_rates":{str(recipe.pk):"18"}, "accounts":{"cash":"bank","revenue":"restaurant","tax":"tax","inventory":"inv","cogs":"cogs"},
        "room_charge":{"enabled":True,"limits":{folio_id:"100000"},"receivable_account":"ar"},
        "day_close":{"enabled":True}}}
    billing = "/api/v1/hospitality-accommodation-billing/"
    audit = "/api/v1/hospitality-night-audit/"
    tills = "/api/v1/hospitality-cashier-sessions/"
    checks = "/api/v1/hospitality-pos-checks/"
    close_day = "/api/v1/financial-reports/day-close/"

    with override_settings(POS_CASH_SETTLEMENT_CONFIG=config):
        session = post_ok(cashier, tills+"open/", {"outlet":str(outlet.pk),"opening_float":"1000"})
        check = post_ok(waiter, checks, {"branch":str(branch.pk),"outlet":str(outlet.pk),
                        "table":str(table.pk),"reference":"JOURNEY-RESTAURANT","pax":1})
        check_url = checks+check["id"]+"/"
        post_ok(waiter, check_url+"add-line/", {"recipe":str(recipe.pk),"quantity":"1","client_reference":"journey-meal"})
        kot = post_ok(waiter, check_url+"send-kot/")
        ticket = f"/api/v1/hospitality-kitchen-tickets/{kot['id']}/"
        for action in ("seen","start","ready"):
            post_ok(chef, ticket+action+"/", code=200)
        preview = cashier.get(check_url+"bill-preview/")
        assert preview.status_code == 200, preview.data
        fp = preview.data["bill_fingerprint"]
        targets = cashier.get(check_url+"account-targets/")
        assert targets.status_code == 200 and any(t["method"]=="room_charge" and t["id"]==folio_id for t in targets.data)
        payload = {"method":"room_charge","target":folio_id,"bill_fingerprint":fp}
        assert waiter.post(check_url+"account-charge/",payload,format="json").status_code == 403
        validated = post_ok(cashier,check_url+"account-charge/",dict(payload,validate_only=True),code=200)
        assert validated["settlement_enabled"] and not POSAccountCharge.objects.exists()
        charge_result = post_ok(cashier, check_url+"account-charge/", payload)
        assert charge_result["journal_status"] == "draft" and D(charge_result["gross"]) == D("11800")
        assert post_ok(cashier, check_url+"account-charge/",payload,code=200)["reference"] == charge_result["reference"]
        charge = POSAccountCharge.objects.get(reference=charge_result["reference"])
        assert str(charge.folio_id) == folio_id
        assert not POSCashReceipt.objects.exists() and not CashFlow.objects.filter(reference=charge.reference).exists()
        balance.refresh_from_db(); batch.refresh_from_db()
        assert balance.quantity_in_stock == batch.remaining_quantity == D("9")
        assert StockLedger.objects.filter(reference_id=charge.pk, quantity_out=1).count() == 1
        assert POSCheck.objects.get(pk=check["id"]).status == "settled"
        pending = finance.get(billing).data["folios"][0]
        assert D(pending["pending_charges"]) == D("11800") and D(pending["posted_balance"]) == 0
        post_journal(charge.journal_id)
        posted = finance.get(billing).data["folios"][0]
        assert D(posted["posted_balance"]) == D("11800")
        session_url = tills+session["id"]+"/"
        summary = cashier.get(session_url+"cash-summary/")
        assert summary.status_code == 200 and D(summary.data["expected_cash"]) == D("1000")
        post_ok(cashier,session_url+"close/",{"closing_count":"1000","note":""},code=200)
        register = gm.get(close_day)
        assert register.status_code == 200, register.data
        outlet_report = next(r for r in register.data if r["outlet_id"]==str(outlet.pk))
        assert outlet_report["can_close"], outlet_report
        assert D(outlet_report["cash_sales"]) == 0 and D(outlet_report["account_sales"]) == D("11800")
        post_ok(gm,close_day+str(outlet.pk)+"/close/",{"fingerprint":outlet_report["fingerprint"],"note":"Reviewed restaurant source and physical till"})
        assert POSDayClosure.objects.filter(outlet=outlet,business_date=day).count() == 1

    now[0] += timedelta(days=1)
    post_ok(finance,billing,dict(action="night",folio=folio_id,through=day.isoformat(),
        receivable="ar",revenue="room",tax_account="tax"))
    night = AccommodationNight.objects.get(folio_id=folio_id,night=day)
    assert night.gross == D("118000") and night.tax == D("18000")
    post_journal(night.journal_id)
    assert D(finance.get(billing).data["folios"][0]["posted_balance"]) == D("129800")
    checkout = dict(action="checkout",folio=folio_id,note="Guest scheduled departure verified")
    assert c["front"].post(billing,checkout,format="json").status_code == 400
    for kind,row in (("night",night),("pos",charge)):
        settled = post_ok(finance,billing,dict(action="settle",folio=folio_id,target=str(row.pk),target_kind=kind,
            amount=str(row.gross),reference=f"JOURNEY-BANK-{kind}",bank_account="bank",verified=True,
            evidence="Synthetic verified bank statement receipt"))
        payment = FolioSettlement.objects.get(pk=settled["id"])
        # A draft or second pending charge still blocks departure.
        assert c["front"].post(billing,checkout,format="json").status_code == 400
        post_journal(payment.journal_id)
    result = post_ok(c["front"],billing,checkout)
    assert D(result["statement"]["posted_balance"]) == 0
    assert post_ok(c["front"],billing,checkout)["id"] == result["id"]
    assert GuestCheckout.objects.filter(folio_id=folio_id).count() == 1
    c["room_a"].refresh_from_db()
    assert c["room_a"].status == "vacant" and c["room_a"].housekeeping_status == "dirty"

    # Even after today's checkout, yesterday's audit retains its real cutoff
    # occupancy and still-outstanding receivable. It must not double-count
    # room-charge POS revenue when the folio receipt clears the balance.
    def close_audit(expected_day):
        response = finance.get(audit)
        assert response.status_code == 200, response.data
        report = response.data["report"]
        assert report["business_date"] == expected_day.isoformat()
        assert report["can_submit"], report["blockers"]
        assert D(report["gl_debit"]) == D(report["gl_credit"])
        submission = post_ok(finance,audit,dict(action="submit",business_date=expected_day.isoformat(),
                        fingerprint=report["fingerprint"],evidence="Reviewed synthetic daily sources"))
        assert finance.post(audit,dict(action="close",id=submission["id"],note="Attempt self approval"),format="json").status_code == 403
        closed = post_ok(gm,audit,dict(action="close",id=submission["id"],note="Independent reconciliation reviewed"),code=200)
        assert closed["status"] == "closed"
        return report

    first = close_audit(day)
    assert first["arrivals"] == 1 and first["inhouse_count"] == 1
    assert D(first["guest_receivables_at_cutoff"]) == D("129800")
    assert D(first["accommodation_net"]) == D("100000") and D(first["pos_net"]) == D("10000")
    assert D(first["room_charge_subset"]) == D(first["pos_account_sales"]) == D("11800")
    assert D(first["gl_revenue"]) == D("110000") and D(first["output_tax"]) == D("19800")
    now[0] += timedelta(days=1)
    second = close_audit(day+timedelta(days=1))
    assert second["departures"] == 1 and second["inhouse_count"] == 0
    assert D(second["guest_receivables_at_cutoff"]) == D("0")
    assert D(second["bank_folio_receipts"]) == D("129800")
    assert D(second["gl_revenue"]) == D("0") and D(second["pos_net"]) == D("0")
    assert HotelNightAudit.objects.filter(branch=branch,status="closed").count() == 2
