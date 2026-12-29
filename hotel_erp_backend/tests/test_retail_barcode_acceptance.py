"""Actual REST path from exact barcode scans through pack sales, return and cash custody."""
from datetime import timedelta
from decimal import Decimal as D
import uuid

import pytest
from django.test import override_settings
from django.utils import timezone

from apps.finance.ledger_models import LedgerAccount, LedgerJournal, OperationalAccountMapping
from apps.finance.ledger_service import approve_journal, post_journal
from apps.finance.models import CashFlow, PaymentMethod
from apps.inventory.models import Category, InventoryBalance, Item, ItemUnitPrice, StockLedger, UnitOfMeasure
from apps.materials_control.models import FiscalPeriod, OutletAssignment
from apps.sales.models import RetailCashReturn, RetailCashSale
from .test_hospitality_api import operational_context


@pytest.mark.django_db
def test_barcode_to_multipack_cash_sale_return_and_till_reconciliation(operational_context):
    """All stock and cash figures come from actual API responses and immutable sale evidence."""
    c = operational_context
    cc, _ = c["staff"]("Cost Controller", "scan-e2e-cc", c["a"])
    cashier, employee = c["staff"]("Cashier", "scan-e2e-cashier", c["a"])
    gm, manager = c["staff"]("General Manager", "scan-e2e-gm", c["a"])
    finance_api, finance = c["staff"]("Financial Manager", "scan-e2e-fm", c["a"])
    outsider, outsider_emp = c["staff"]("Cashier", "scan-e2e-other", c["b"])
    OutletAssignment.objects.create(employee=employee, outlet=c["outlet_a"], is_active=True)
    OutletAssignment.objects.create(employee=outsider_emp, outlet=c["outlet_b"], is_active=True)
    piece = UnitOfMeasure.objects.create(name="Scan test piece", abbreviation="STP")
    pack = UnitOfMeasure.objects.create(name="Scan test six-pack", abbreviation="ST6")
    item = Item.objects.create(
        category=Category.objects.create(name="Scan test packaged products"),
        name="Synthetic six-pack merchandise", sku="SCAN-E2E-01", unit="piece",
        base_unit=piece, business_type="resale_revenue", reorder_level=0,
    )
    ItemUnitPrice.objects.create(item=item, unit=pack, conversion_factor=D("6"))
    balance = InventoryBalance.objects.create(
        item=item, store=c["outlet_a"], quantity_in_stock=D("20"),
        quantity_reserved=D("2"), quantity_quarantined=D("1"), weighted_average_cost=D("60"),
    )
    day = timezone.localdate()
    period = FiscalPeriod.objects.create(
        branch=c["a"], name="Barcode acceptance period",
        start_date=day-timedelta(days=1), end_date=day+timedelta(days=1), status="open",
    )
    LedgerJournal.objects.create(
        branch=c["a"], period=period, source_key="scan-e2e-opening",
        business_date=day-timedelta(days=1), is_opening=True, status="posted",
        evidence="Synthetic opening only", prepared_by=finance.user,
    )
    accounts = {"cash": ("asset", True), "revenue": ("revenue", False),
                "tax": ("liability", False), "inventory": ("asset", False), "cogs": ("expense", False)}
    for code, (kind, is_cash) in accounts.items():
        LedgerAccount.objects.create(branch=c["a"], code=code, name=code, kind=kind, is_cash=is_cash,
                                     report_group="Synthetic acceptance")
    OperationalAccountMapping.objects.create(
        branch=c["a"], outlet=c["outlet_a"], profile="pos_cash", accounts={code: code for code in accounts},
        status="approved", prepared_by=finance.user, reviewed_by=manager.user,
        reviewed_at=timezone.now(), evidence="Synthetic independent mapping",
    )
    PaymentMethod.objects.create(name="Acceptance test cash")
    store = str(c["outlet_a"].pk)
    catalogue = "/api/v1/retail-catalogue/"
    checkout = "/api/v1/retail-checkout/"
    returns = "/api/v1/retail-returns/"

    def approve_post(journal_id):
        approve_journal(actor=manager.user, branch_id=c["a"].pk, journal_id=journal_id)
        post_journal(actor=finance.user, branch_id=c["a"].pk, journal_id=journal_id)

    with override_settings(
        AXIS_DEPLOYMENT_PROFILE="retail_preview", AXIS_RETAIL_CASH_PILOT=True,
        AXIS_RETAIL_CASH_PAYMENT_METHOD="Acceptance test cash",
        AXIS_RETAIL_REFUND_PILOT=True, AXIS_RETAIL_STOCK_RECOVERY=True,
    ):
        price = dict(effective_date=str(day), tax_category="standard", tax_rate="18",
                     evidence="Synthetic tax-inclusive test pricing")
        for unit, code, pricing in (
            (piece, "0000123457", dict(retail_price="118.00")),
            (pack, "0000123456", dict(retail_price="590.00", wholesale_price="531.00", wholesale_minimum="2")),
        ):
            configured = cc.post(catalogue, dict(
                store=store, item=str(item.pk), unit=str(unit.pk), barcodes=[code],
                price={**price, **pricing},
            ), format="json")
            assert configured.status_code == 201, configured.data

        def scan(code):
            response = cashier.get(catalogue, {"store": store, "barcode": code})
            assert response.status_code == 200 and response.data["count"] == 1, response.data
            return response.data["results"][0]

        scanned_pack, scanned_piece = scan("0000123456"), scan("0000123457")
        assert scanned_pack["id"] != scanned_piece["id"]
        assert scanned_pack["item_id"] == scanned_piece["item_id"] == str(item.pk)
        assert D(scanned_pack["factor"]) == 6 and D(scanned_piece["factor"]) == 1
        assert D(scanned_pack["available_packs"]) == 2
        assert D(scanned_piece["available_packs"]) == 17
        assert cashier.get(catalogue, {"store": store, "barcode": "123456"}).data["count"] == 0
        assert outsider.get(catalogue, {"store": store, "barcode": "0000123456"}).status_code == 404
        internal = cc.post(catalogue+"internal-barcodes/", {"store":store, "offer_ids":[scanned_pack["id"]]},
                           format="json")
        assert internal.status_code == 200, internal.data
        assert scan(internal.data["results"][0]["code"])["id"] == scanned_pack["id"]

        # Exactly 17 pieces available; three six-packs cannot consume reserved/quarantined units.
        overflow = cashier.post(checkout+"quote/", {"store":store, "lines":[{"offer":scanned_pack["id"],"quantity":"3"}]}, format="json")
        assert overflow.status_code == 400
        mixed_overflow = cashier.post(checkout+"quote/", {"store":store,"lines":[
            {"offer":scanned_pack["id"],"quantity":"2"},
            {"offer":scanned_piece["id"],"quantity":"6"},
        ]}, format="json")
        assert mixed_overflow.status_code == 400, mixed_overflow.data
        basket = {"store": store, "lines": [
            {"offer": scanned_pack["id"], "quantity": "1"},  # manufacturer scan
            {"offer": scan(internal.data["results"][0]["code"])["id"], "quantity": "1"},
            {"offer": scanned_piece["id"], "quantity": "2"},
        ]}
        quote = cashier.post(checkout+"quote/", basket, format="json")
        assert quote.status_code == 200, quote.data
        quoted = {line["offer"]: line for line in quote.data["lines"]}
        assert D(quoted[scanned_pack["id"]]["base_quantity"]) == 12
        assert D(quoted[scanned_pack["id"]]["unit_price"]) == 531
        assert D(quoted[scanned_piece["id"]]["base_quantity"]) == 2
        assert D(quote.data["gross"]) == 1298 and D(quote.data["tax"]) == 198 and D(quote.data["net"]) == 1100
        till = cashier.post(checkout+"tills/", {"store":store,"opening_float":"100"}, format="json")
        assert till.status_code == 201, till.data
        request_key = str(uuid.uuid4())
        settle = {**basket, "till": till.data["id"], "fingerprint": quote.data["fingerprint"],
                  "request_key": request_key, "tendered":"1500", "confirmed":True}
        result = cashier.post(checkout+"cash/", settle, format="json")
        assert result.status_code == 201, result.data
        assert cashier.post(checkout+"cash/", settle, format="json").status_code == 200
        assert cashier.post(checkout+"cash/", {**settle, "tendered":"1600"}, format="json").status_code == 400
        sale = RetailCashSale.objects.get(pk=result.data["id"])
        assert sale.gross == 1298 and sale.cogs == 840 and sale.change == 202
        assert sale.journal.status == "draft"
        assert RetailCashSale.objects.filter(till_id=till.data["id"]).count() == 1
        assert CashFlow.objects.filter(reference=sale.receipt_number, amount=D("1298")).count() == 1
        movement = StockLedger.objects.get(reference_id=sale.pk, item=item)
        assert movement.quantity_out == D("14") and movement.unit_cost_snapshot == 60
        balance.refresh_from_db()
        assert (balance.quantity_in_stock, balance.quantity_reserved, balance.quantity_quarantined) == (6,2,1)
        assert D(scan("0000123456")["available_packs"]) == 0
        assert D(scan("0000123457")["available_packs"]) == 3
        for invalid_quantity in ("0.5", "1"):
            unavailable = cashier.post(checkout+"quote/", {"store": store, "lines": [
                {"offer": scanned_pack["id"], "quantity": invalid_quantity}
            ]}, format="json")
            assert unavailable.status_code == 400, unavailable.data
        approve_post(sale.journal_id)
        recovered = cashier.get(checkout+f"tills/{till.data['id']}/receipts/{request_key}/")
        assert recovered.status_code == 200 and recovered.data["receipt_number"] == sale.receipt_number
        original = cashier.get(returns, {"receipt":sale.receipt_number})
        assert original.status_code == 200 and original.data["sale"] == str(sale.pk)
        assert {line["offer"] for line in original.data["lines"]} == {scanned_pack["id"],scanned_piece["id"]}
        assert outsider.get(returns, {"receipt":sale.receipt_number}).data["sale"] is None

        def refund(offer, disposition, amount, expected_tax):
            req = cashier.post(returns, {"sale":str(sale.pk), "offer":offer["id"], "quantity":"1",
                "disposition":disposition,"request_key":str(uuid.uuid4()),"reason":"Synthetic acceptance return"},format="json")
            assert req.status_code == 201, req.data
            assert D(req.data["gross"]) == amount and D(req.data["tax"]) == expected_tax
            target=returns+req.data["id"]+"/"
            assert gm.post(target+"decision/",{"decision":"approved","note":"Synthetic independent refund approval"},format="json").status_code == 200
            paid = {"confirmed":True,"note":"Synthetic confirmed payout; no external funds"}
            assert cashier.post(target+"payout/",paid,format="json").status_code == 201
            assert cashier.post(target+"payout/",paid,format="json").status_code == 200
            row = RetailCashReturn.objects.get(pk=req.data["id"])
            approve_post(row.journal_id)
            return row, target

        # Return prices are captured at sale (wholesale case), not current guesses.
        pack_refund, pack_target = refund(scanned_pack, "received", D("531"), D("81"))
        damaged, _ = refund(scanned_piece, "damaged", D("118"), D("18"))
        balance.refresh_from_db()
        assert balance.quantity_in_stock == 6
        inspected = cc.post(pack_target+"inspection/", {"condition":"resellable","evidence":"Synthetic sealed whole pack inspection"}, format="json")
        assert inspected.status_code == 201, inspected.data
        assert cc.post(pack_target+"restore/", {}, format="json").status_code == 400
        approved = gm.post(pack_target+"inspection-decision/",{"decision":"approved","note":"Synthetic independently verified pack condition"},format="json")
        assert approved.status_code == 200, approved.data
        restored = cc.post(pack_target+"restore/",{},format="json")
        assert restored.status_code == 201, restored.data
        assert cc.post(pack_target+"restore/",{},format="json").status_code == 200
        pack_refund.refresh_from_db()
        inspection = pack_refund.inspection
        assert inspection.base_quantity == 6 and inspection.recovered_cost == 360
        assert inspection.movement.quantity_in == 6 and inspection.movement.unit_cost_snapshot == 60
        approve_post(inspection.journal_id)
        balance.refresh_from_db()
        assert (balance.quantity_in_stock, balance.quantity_reserved, balance.quantity_quarantined) == (12,2,1)
        assert StockLedger.objects.filter(reference_id=inspection.pk).count() == 1
        assert not hasattr(damaged, "inspection")

        close = cashier.post(checkout+f"tills/{till.data['id']}/close/", {"closing_count":"749"}, format="json")
        assert close.status_code == 200, close.data
        assert close.data["status"] == "closed"
        assert D(close.data["registered_cash_sales"]) == 1298 and D(close.data["registered_cash_refunds"]) == 649
        assert D(close.data["expected_cash"]) == 749 and D(close.data["variance"]) == 0
        performance = gm.get("/api/v1/retail-performance/", {"start":str(day), "end":str(day)})
        assert performance.status_code == 200, performance.data
        assert D(performance.data["gross"]) == 1298 and D(performance.data["refunds"]) == 649
        assert D(performance.data["gross_profit"]) == 70  # net 550 minus retained ingredient/product cost 480
