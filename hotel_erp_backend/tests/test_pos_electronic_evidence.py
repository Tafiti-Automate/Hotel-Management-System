from decimal import Decimal
import pytest
from django.test import override_settings
from django.utils import timezone
from apps.hospitality.models import POSCheck, POSOrderLine, CashierSession, POSElectronicEvidence
from apps.materials_control.models import OutletAssignment, Recipe
from apps.finance.models import CashFlow
from apps.finance.ledger_models import LedgerJournal
from .test_hospitality_api import operational_context


@pytest.mark.django_db
def test_electronic_evidence_holds_bill_and_requires_independent_finance_review(operational_context):
    c = operational_context
    cashier, employee = c["staff"]("Cashier", "evidence-cashier", c["a"])
    finance, _ = c["staff"]("Financial Manager", "evidence-finance", c["a"])
    outside, _ = c["staff"]("Financial Manager", "evidence-outside", c["b"])
    OutletAssignment.objects.create(employee=employee, outlet=c["outlet_a"], is_active=True)
    CashierSession.objects.create(branch=c["a"], outlet=c["outlet_a"], cashier=employee,
                                  opened_at=timezone.now(), opening_float=0)
    recipe = Recipe.objects.create(name="Electronic drink", outlet=c["outlet_a"], yield_quantity=1,
        target_food_cost_percent=30, selling_price=35000, status=Recipe.STATUS_PUBLISHED)
    check = POSCheck.objects.create(branch=c["a"], outlet=c["outlet_a"],
                                    reference="EVIDENCE-1", opened_by=c["bar_person"])
    POSOrderLine.objects.create(pos_check=check, recipe=recipe, client_reference="evidence-line",
        item_name_snapshot=recipe.name, quantity=1, unit_price_snapshot=35000, line_total=35000,
        entered_by=c["bar_person"])
    url=f"/api/v1/hospitality-pos-checks/{check.pk}/"
    bill=cashier.get(url+"bill-preview/")
    assert bill.status_code==200, bill.data
    payload={"channel":"mobile_money","reference":"abc-123","amount":"35000",
             "bill_fingerprint":bill.data["bill_fingerprint"]}
    assert cashier.post(url+"electronic-evidence/",payload,format="json").status_code==400
    before=(CashFlow.objects.count(), LedgerJournal.objects.count())
    with override_settings(POS_ELECTRONIC_EVIDENCE_OUTLETS=str(c["outlet_a"].pk)):
        first=cashier.post(url+"electronic-evidence/",payload,format="json")
        assert first.status_code==201,first.data
        repeat=cashier.post(url+"electronic-evidence/",dict(payload,reference="ABC-123"),format="json")
        assert repeat.status_code==200
        assert first.data["id"]==repeat.data["id"]
        assert cashier.get(url+"bill-preview/").data["electronic_hold"] is True
        assert c["bartender"].post(url+"add-line/",{"recipe":str(recipe.pk),"quantity":"1",
            "client_reference":"held-line"},format="json").status_code==400
        review=f"/api/v1/financial-reports/electronic-evidence/{first.data['id']}/review/"
        assert outside.post(review,{"decision":"matched","note":"Bank statement ref 123"},format="json").status_code==404
        assert cashier.post(review,{"decision":"matched","note":"Bank statement ref 123"},format="json").status_code==403
        matched=finance.post(review,{"decision":"matched","note":"Bank statement ref 123"},format="json")
        assert matched.status_code==200,matched.data
        assert matched.data["status"]=="matched"
        assert matched.data["settlement_enabled"] is False
        assert finance.post(review,{"decision":"rejected","note":"Bank statement ref 123"},format="json").status_code==400
        assert cashier.get(url+"electronic-evidence-status/").data[0]["status"]=="matched"
    assert POSElectronicEvidence.objects.count()==1
    check.refresh_from_db()
    assert check.status=="open"
    assert before==(CashFlow.objects.count(), LedgerJournal.objects.count())
