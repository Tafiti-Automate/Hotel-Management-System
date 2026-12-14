"""Cash, stock and GL invariants for concurrent and interrupted settlements."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal as D
from threading import Barrier
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import close_old_connections, connections
from django.test import override_settings
from django.utils import timezone

from apps.finance.ledger_models import LedgerAccount, LedgerJournal, LedgerLine
from apps.finance.ledger_service import approve_journal, post_journal
from apps.finance.models import CashFlow, PaymentMethod
from apps.hospitality.models import CashierSession, POSCashReceipt, POSCheck, POSOrderLine
from apps.inventory.models import Category, InventoryBalance, InventoryBatch, Item, StockLedger
from apps.materials_control.models import FiscalPeriod, OutletAssignment, Recipe, RecipeIngredient
from .test_hospitality_api import operational_context
from .test_transaction_concurrency import parallel_posts, require_row_locks


def settlement_fixture(c, count=1):
    cashier, employee = c["staff"]("Cashier", "integrity-cashier", c["a"])
    OutletAssignment.objects.create(employee=employee, outlet=c["outlet_a"], is_active=True)
    item = Item.objects.create(category=Category.objects.create(name="Integrity ingredients"),
                               name="Final ingredient", unit="piece", reorder_level=0)
    balance = InventoryBalance.objects.create(item=item, store=c["outlet_a"],
                                               quantity_in_stock=1, weighted_average_cost=2000)
    batch = InventoryBatch.objects.create(item=item, store=c["outlet_a"], quantity=1,
                                          remaining_quantity=1, unit_cost=2000)
    recipe = Recipe.objects.create(name="Integrity menu", outlet=c["outlet_a"], yield_quantity=1,
                                   target_food_cost_percent=30, selling_price=11800)
    RecipeIngredient.objects.create(recipe=recipe, item=item, quantity=D("1"))
    recipe.publish(employee.user)
    today = timezone.localdate()
    CashierSession.objects.create(branch=c["a"], outlet=c["outlet_a"], cashier=employee,
                                  opened_at=timezone.now(), opening_float=0)
    period = FiscalPeriod.objects.create(branch=c["a"], name="Integrity test period",
                                         start_date=today-timedelta(days=2), end_date=today+timedelta(days=5))
    LedgerJournal.objects.create(branch=c["a"], period=period, source_key="integrity-opening",
                                 business_date=today-timedelta(days=1), evidence="Synthetic opening",
                                 is_opening=True, status="posted", prepared_by=employee.user)
    for code, kind, cash in [("cash","asset",True), ("rev","revenue",False), ("tax","liability",False),
                             ("inv","asset",False), ("cogs","expense",False)]:
        LedgerAccount.objects.create(branch=c["a"], code=code, name=code, kind=kind,
                                     is_cash=cash, report_group=code)
    PaymentMethod.objects.create(name="Integrity cash")
    cfg = {str(c["outlet_a"].pk): {
        "enabled": True, "native_only": True, "tax_inclusive": True,
        "cash_payment_method": "Integrity cash", "recipe_tax_rates": {str(recipe.pk): "18"},
        "accounts": {"cash":"cash", "revenue":"rev", "tax":"tax", "inventory":"inv", "cogs":"cogs"},
    }}
    checks, urls, payloads = [], [], []
    for index in range(count):
        check = POSCheck.objects.create(branch=c["a"], outlet=c["outlet_a"],
                                        reference=f"INTEGRITY-{index}", opened_by=c["bar_person"])
        POSOrderLine.objects.create(pos_check=check, recipe=recipe, client_reference=f"line-{index}",
                                    item_name_snapshot=recipe.name, quantity=1, unit_price_snapshot=11800,
                                    line_total=11800, entered_by=c["bar_person"])
        root = f"/api/v1/hospitality-pos-checks/{check.pk}/"
        preview = cashier.get(root+"bill-preview/")
        assert preview.status_code == 200, preview.data
        checks.append(check)
        urls.append(root+"settle-cash/")
        payloads.append({"amount":"20000", "bill_fingerprint":preview.data["bill_fingerprint"]})
    return cashier, employee, balance, batch, cfg, checks, urls, payloads


def assert_one_sale(c, balance, batch, checks):
    receipts = POSCashReceipt.objects.filter(pos_check__in=checks)
    assert receipts.count() == 1
    receipt = receipts.get()
    balance.refresh_from_db()
    batch.refresh_from_db()
    assert balance.quantity_in_stock == D("0")
    assert batch.remaining_quantity == D("0")
    assert receipt.gross == D("11800")
    assert receipt.net == D("10000")
    assert receipt.tax == D("1800")
    assert receipt.change == D("8200")
    assert receipt.cogs == D("2000")
    assert CashFlow.objects.filter(reference=receipt.receipt_number).count() == 1
    assert receipt.cashflow.amount == receipt.gross
    movement = StockLedger.objects.get(reference_id=receipt.pk)
    assert movement.quantity_out == D("1")
    assert movement.store_id == c["outlet_a"].pk
    assert movement.reference_type == "pos_depletion"
    assert StockLedger.objects.filter(item=balance.item, store=balance.store).count() == 1
    assert LedgerJournal.objects.filter(branch=c["a"], source_key__startswith="native-pos-cash:").count() == 1
    assert receipt.journal.status == "draft"
    rows = list(receipt.journal.lines.select_related("account"))
    assert all(row.account.branch_id == c["a"].pk for row in rows)
    assert sum(row.debit for row in rows) == sum(row.credit for row in rows) == D("13800")
    assert len(rows) == 5
    assert POSCheck.objects.filter(pk__in=[check.pk for check in checks], status="settled").count() == 1
    return receipt


@pytest.mark.django_db(transaction=True)
def test_concurrent_cash_retries_record_exactly_one_sale(operational_context):
    require_row_locks()
    c = operational_context
    _, employee, balance, batch, cfg, checks, urls, payloads = settlement_fixture(c)
    with override_settings(POS_CASH_SETTLEMENT_CONFIG=cfg):
        results = parallel_posts(employee.user_id, urls[0], [payloads[0], dict(payloads[0])])
    assert sorted(status for status, _ in results) == [200, 201], results
    assert results[0][1]["receipt_number"] == results[1][1]["receipt_number"]
    receipt = assert_one_sale(c, balance, batch, checks)
    assert receipt.receipt_number == results[0][1]["receipt_number"]


@pytest.mark.django_db(transaction=True)
def test_competing_sales_cannot_consume_same_final_stock(operational_context):
    require_row_locks()
    c = operational_context
    _, employee, balance, batch, cfg, checks, urls, payloads = settlement_fixture(c, count=2)
    with override_settings(POS_CASH_SETTLEMENT_CONFIG=cfg):
        results = parallel_posts(employee.user_id, urls, payloads)
    assert sorted(status for status, _ in results) == [201, 400], results
    receipt = assert_one_sale(c, balance, batch, checks)
    loser = next(check for check in checks if check.pk != receipt.pos_check_id)
    loser.refresh_from_db()
    assert loser.status == "open"


@pytest.mark.django_db
def test_failure_after_journal_and_receipt_rolls_back_entire_sale(operational_context):
    c = operational_context
    cashier, _, balance, batch, cfg, checks, urls, payloads = settlement_fixture(c)
    with override_settings(POS_CASH_SETTLEMENT_CONFIG=cfg):
        with patch("apps.hospitality.cash_settlement.StockLedger.objects.create",
                   side_effect=RuntimeError("synthetic failure before stock ledger")):
            with pytest.raises(RuntimeError, match="synthetic failure"):
                cashier.post(urls[0], payloads[0], format="json")
        balance.refresh_from_db()
        batch.refresh_from_db()
        checks[0].refresh_from_db()
        assert balance.quantity_in_stock == batch.remaining_quantity == D("1")
        assert checks[0].status == "open"
        assert not POSCashReceipt.objects.filter(pos_check__in=checks).exists()
        assert not CashFlow.objects.filter(store=c["outlet_a"]).exists()
        assert not LedgerJournal.objects.filter(branch=c["a"], source_key__startswith="native-pos-cash:").exists()
        assert not LedgerLine.objects.filter(journal__branch=c["a"]).exists()
        assert not StockLedger.objects.filter(item=balance.item, store=balance.store).exists()
        result = cashier.post(urls[0], payloads[0], format="json")
        assert result.status_code == 201, result.data
    assert_one_sale(c, balance, batch, checks)


@pytest.mark.django_db(transaction=True)
def test_concurrent_finance_posting_has_one_success_and_keeps_lines(operational_context):
    require_row_locks()
    c = operational_context
    cashier, _, balance, batch, cfg, checks, urls, payloads = settlement_fixture(c)
    with override_settings(POS_CASH_SETTLEMENT_CONFIG=cfg):
        result = cashier.post(urls[0], payloads[0], format="json")
        assert result.status_code == 201, result.data
    receipt = assert_one_sale(c, balance, batch, checks)
    _, gm = c["staff"]("General Manager", "integrity-gm", c["a"])
    _, fm = c["staff"]("Financial Manager", "integrity-fm", c["a"])
    approve_journal(actor=gm.user, branch_id=c["a"].pk, journal_id=receipt.journal_id)
    barrier = Barrier(2, timeout=15)
    actor_id, branch_id, journal_id = fm.user_id, c["a"].pk, receipt.journal_id

    def post():
        close_old_connections()
        try:
            user = get_user_model().objects.get(pk=actor_id)
            barrier.wait()
            try:
                post_journal(actor=user, branch_id=branch_id, journal_id=journal_id)
            except DjangoValidationError:
                return "rejected"
            return "posted"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(post) for _ in range(2)]
        assert sorted(f.result(timeout=45) for f in futures) == ["posted", "rejected"]
    journal = LedgerJournal.objects.get(pk=journal_id)
    assert journal.status == "posted"
    assert journal.posted_by_id == actor_id
    assert journal.approved_by_id == gm.user_id
    assert journal.posted_at is not None
    assert journal.lines.count() == 5
    assert sum(row.debit for row in journal.lines.all()) == sum(row.credit for row in journal.lines.all()) == D("13800")
