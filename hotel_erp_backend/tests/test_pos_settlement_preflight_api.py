"""REST preflight checks; use the existing operational fixture."""
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.hospitality.models import POSCheck, POSOrderLine, CashierSession
from apps.materials_control.models import OutletAssignment, Recipe
from apps.finance.ledger_models import LedgerJournal
from apps.finance.models import CashFlow
from apps.inventory.models import StockLedger
from .test_hospitality_api import operational_context


@pytest.mark.django_db
def test_cashier_preflight_is_scoped_and_never_posts(operational_context):
    c = operational_context
    cashier, employee = c["staff"]("Cashier", "cashier-preflight", c["a"])
    OutletAssignment.objects.create(employee=employee, outlet=c["outlet_a"], is_active=True)
    check = POSCheck.objects.create(branch=c["a"], outlet=c["outlet_a"], reference="PREFLIGHT-1",
                                    opened_by=c["bar_person"])
    recipe = Recipe.objects.create(name="Preflight drink", outlet=c["outlet_a"], yield_quantity=1,
                                   target_food_cost_percent=30, selling_price=35000, status=Recipe.STATUS_PUBLISHED)
    POSOrderLine.objects.create(pos_check=check, recipe=recipe, client_reference="line-1",
        item_name_snapshot=recipe.name, quantity=1, unit_price_snapshot=35000, line_total=35000,
        entered_by=c["bar_person"])
    url = f"/api/v1/hospitality-pos-checks/{check.pk}/"
    bill = cashier.get(url + "bill-preview/")
    assert bill.status_code == 200, bill.data
    payload = {"method": "cash", "amount": "50000", "bill_fingerprint": bill.data["bill_fingerprint"]}
    assert c["bartender"].post(url + "settlement-preflight/", payload, format="json").status_code == 403
    assert c["other"].get(url + "bill-preview/").status_code in (403, 404)
    assert cashier.post(url + "settlement-preflight/", payload, format="json").status_code == 400
    CashierSession.objects.create(branch=c["a"], outlet=c["outlet_a"], cashier=employee,
                                  opened_at=timezone.now(), opening_float=Decimal("10000"))
    before = (CashFlow.objects.count(), LedgerJournal.objects.count(), StockLedger.objects.count())
    result = cashier.post(url + "settlement-preflight/", payload, format="json")
    assert result.status_code == 200, result.data
    assert result.data["change"] == "15000.00"
    assert result.data["settlement_enabled"] is False
    assert result.data["blockers"]
    assert before == (CashFlow.objects.count(), LedgerJournal.objects.count(), StockLedger.objects.count())
    check.refresh_from_db()
    assert check.status == POSCheck.STATUS_OPEN
    assert cashier.post(url + "settlement-preflight/", dict(payload, bill_fingerprint="stale"),
                        format="json").status_code == 400
