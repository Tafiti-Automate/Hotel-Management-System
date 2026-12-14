"""Payment recovery regressions. Provider network calls are always mocked."""
from decimal import Decimal as D
from unittest.mock import Mock, patch

import pytest
from django.test import override_settings
from rest_framework.exceptions import ValidationError
from apps.finance.ledger_models import LedgerJournal
from apps.finance.ledger_service import approve_journal, post_journal
from apps.finance.models import CashFlow
from apps.hospitality.cash_reversal import request_reversal, decide_reversal
from apps.hospitality.electronic_evidence import review_evidence
from apps.hospitality.models import POSCashReceipt, POSCashReversal, POSElectronicReceipt, POSProviderAttempt
from apps.hospitality.momo_client import ProviderError
from apps.hospitality.provider_payments import start, refresh
from apps.inventory.models import StockLedger
from .test_hospitality_api import operational_context
from .test_financial_transaction_integrity import settlement_fixture, assert_one_sale
from .test_transaction_concurrency import parallel_posts, require_row_locks


@pytest.mark.django_db(transaction=True)
def test_uncertain_collection_is_held_and_never_dispatched_twice(operational_context):
    c = operational_context
    cashier, employee, balance, batch, cfg, checks, urls, payloads = settlement_fixture(c)
    check = checks[0]
    fingerprint = payloads[0]["bill_fingerprint"]
    client = Mock()
    client.request.side_effect = ProviderError("synthetic timeout after dispatch")
    with override_settings(POS_CASH_SETTLEMENT_CONFIG=cfg,
                           POS_ELECTRONIC_EVIDENCE_OUTLETS=str(c["outlet_a"].pk)):
        with patch("apps.hospitality.provider_payments.config", return_value=(client, "fixture-merchant")), \
                patch("apps.hospitality.provider_payments.enabled", return_value=True):
            attempt = start(employee.user, check, "0700000000", fingerprint, True)
            assert attempt.status == "unknown"
            assert attempt.evidence.status == "pending"
            with pytest.raises(ValidationError):
                start(employee.user, check, "0700000000", fingerprint, True)
            assert client.request.call_count == 1
            assert POSProviderAttempt.objects.filter(evidence__pos_check=check).count() == 1
            assert cashier.post(urls[0], payloads[0], format="json").status_code == 400
            _, fm = c["staff"]("Financial Manager", "payment-recovery-fm", c["a"])
            with pytest.raises(ValidationError):
                review_evidence(fm.user, c["a"].pk, attempt.evidence_id,
                                decision="matched", note="Synthetic statement evidence")
            response = {"externalId": str(attempt.pk), "currency": "UGX", "amount": "11800",
                        "payer": {"partyIdType": "MSISDN", "partyId": "256700000000"},
                        "status": "SUCCESSFUL", "financialTransactionId": "SYNTHETIC-REF-001"}
            client.status.return_value = dict(response, amount="11801")
            bad = refresh(employee.user, check, attempt.pk)
            assert bad.status == "mismatch"
            bad.evidence.refresh_from_db()
            assert bad.evidence.status == "pending"
            POSProviderAttempt.objects.filter(pk=attempt.pk).update(last_checked_at=None)
            client.status.return_value = response
            verified = refresh(employee.user, check, attempt.pk)
            assert verified.status == "successful"
            assert verified.financial_reference == "SYNTHETIC-REF-001"
            # Repeated terminal status does not re-query or dispatch payment.
            assert refresh(employee.user, check, attempt.pk).status == "successful"
            assert client.status.call_count == 2
            assert client.request.call_count == 1
            matched = review_evidence(fm.user, c["a"].pk, attempt.evidence_id,
                                      decision="matched", note="Synthetic statement evidence")
            assert matched.status == "matched"
    balance.refresh_from_db()
    batch.refresh_from_db()
    assert balance.quantity_in_stock == batch.remaining_quantity == D("1")
    assert not POSCashReceipt.objects.filter(pos_check=check).exists()
    assert not POSElectronicReceipt.objects.filter(pos_check=check).exists()
    assert not CashFlow.objects.filter(store=c["outlet_a"]).exists()
    assert not LedgerJournal.objects.filter(branch=c["a"], source_key__startswith="native-pos-").exists()


@pytest.mark.django_db(transaction=True)
def test_concurrent_refund_retry_records_single_payout(operational_context):
    require_row_locks()
    c = operational_context
    cashier, employee, balance, batch, cfg, checks, urls, payloads = settlement_fixture(c)
    cfg[str(c["outlet_a"].pk)]["refunds"] = {
        "enabled": True, "full_cash_no_stock_recovery_approved": True, "tax_reversal_approved": True,
    }
    check = checks[0]
    with override_settings(POS_CASH_SETTLEMENT_CONFIG=cfg):
        response = cashier.post(urls[0], payloads[0], format="json")
        assert response.status_code == 201, response.data
        receipt = assert_one_sale(c, balance, batch, checks)
        _, gm = c["staff"]("General Manager", "recovery-refund-gm", c["a"])
        _, fm = c["staff"]("Financial Manager", "recovery-refund-fm", c["a"])
        approve_journal(actor=gm.user, branch_id=c["a"].pk, journal_id=receipt.journal_id)
        post_journal(actor=fm.user, branch_id=c["a"].pk, journal_id=receipt.journal_id)
        reversal, created = request_reversal(employee.user, check, "Synthetic refund request")
        assert created
        decide_reversal(gm.user, c["a"].pk, reversal.pk, "approve", "Verified original receipt")
        url = f"/api/v1/hospitality-pos-checks/{check.pk}/record-cash-refund/"
        payload = {"confirmed": True, "note": "Synthetic physical cash payout"}
        results = parallel_posts(employee.user_id, url, [payload, dict(payload)])
        assert sorted(status for status, _ in results) == [200, 201], results
        assert results[0][1]["reference"] == results[1][1]["reference"]
    reversal.refresh_from_db()
    assert reversal.status == "paid"
    assert POSCashReversal.objects.filter(receipt=receipt).count() == 1
    assert CashFlow.objects.filter(reference=reversal.reference).count() == 1
    assert reversal.cashflow.amount == D("11800")
    assert LedgerJournal.objects.filter(branch=c["a"], source_key__startswith="native-pos-refund:").count() == 1
    rows = list(reversal.journal.lines.select_related("account"))
    assert sum(row.debit for row in rows) == sum(row.credit for row in rows) == D("11800")
    assert not any(row.account.code in ("inv", "cogs") for row in rows)
    balance.refresh_from_db()
    batch.refresh_from_db()
    assert balance.quantity_in_stock == batch.remaining_quantity == D("0")
    assert StockLedger.objects.filter(item=balance.item, store=balance.store).count() == 1
