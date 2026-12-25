"""Real DRF view and database evidence tests for procurement supplier intelligence."""
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.contrib.auth.models import Group
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.inventory.models import ItemUnitPrice, StockLedger, SupplierItemPrice
from apps.procurement.models import (
    GoodsReceiptNote, PurchaseOrder, PurchaseRequisition, RequisitionItem,
    VendorQuotation, VendorQuotationItem,
)
from apps.reports.procurement_supplier_intelligence import ProcurementSupplierIntelligenceView
from core.constants.choices import POStatus, PRStatus
from tests.test_supplier_intelligence import purchasing  # Reuse actual LPO/branch fixture.


def _response(user, **params):
    request = APIRequestFactory().get("/api/v1/reports/procurement-intelligence/suppliers/", params)
    force_authenticate(request, user=user)
    return ProcurementSupplierIntelligenceView.as_view()(request)


def _role(employee, name):
    employee.user.groups.add(Group.objects.get_or_create(name=name)[0])
    return employee.user


def _request(s, *, currency="UGX", status=PRStatus.APPROVED):
    return PurchaseRequisition.objects.create(
        branch=s["branch"], requester=s["employee"], department=s["department"],
        status=status, reason="Review supplier prices", currency=currency,
    )


def _quote(s, req, *, unit=None, price=D("150"), valid_until=None):
    unit = unit or s["unit"]
    source = RequisitionItem.objects.create(
        requisition=req, item=s["item"], unit=unit,
        quantity=D("2"), destination_store=s["store"],
    )
    quote = VendorQuotation.objects.create(
        requisition=req, supplier=s["supplier"], valid_until=valid_until,
    )
    return VendorQuotationItem.objects.create(
        quotation=quote, requisition_item=source, item=s["item"],
        quantity=D("2"), unit=unit, unit_price=price,
    )


@pytest.mark.django_db
def test_supplier_report_comparable_quotes_and_frozen_lpo_price(purchasing):
    s = purchasing
    user = _role(s["employee"], "Cost Controller")
    today = s["today"]
    # The earlier carton order was 100/kg at original conversion, the latest
    # base order is 120/kg. Today's master conversion is changed later.
    prior, _ = s["order"](25, D("2"), D("1000"), purchase_unit=s["carton"])
    latest, _ = s["order"](5, D("2"), D("120"))
    ItemUnitPrice.objects.filter(item=s["item"], unit=s["carton"]).update(conversion_factor=D("20"))
    s["order"](1, D("2"), D("9999"), site=s["other"],
               destination=s["other_store"], buyer=s["outsider"])
    s["order"](1, D("2"), D("1"), currency="USD")
    s["order"](1, D("2"), D("3000"), destination=s["other_store"])
    req = _request(s)
    quote = _quote(s, req, valid_until=today + timedelta(days=1))
    catalog = SupplierItemPrice.objects.create(
        supplier=s["supplier"], item=s["item"], unit=s["unit"], unit_price=D("150"),
        quotation_valid_until=today+timedelta(days=2), currency="UGX",
    )
    RequisitionItem.objects.filter(pk=quote.requisition_item_id).update(
        procurement_supplier=s["supplier"], procurement_supplier_price=catalog,
        procurement_unit=s["unit"], procurement_quantity=D("2"), procurement_unit_cost=D("144"),
        procurement_allocated_at=timezone.now(),
    )
    pending, pending_line = s["order"](0, D("2"), D("3000"), purchase_unit=s["carton"], status=POStatus.DRAFT)
    # A fixture-issued timestamp isn't appropriate for an editable unsent LPO.
    PurchaseOrder.objects.filter(pk=pending.pk).update(sent_at=None)
    pending_line.refresh_from_db()
    assert pending_line.base_quantity == D("40")
    # Later release must never be a baseline for the earlier quotation.
    later, _ = s["order"](0, D("2"), D("5000"))
    PurchaseOrder.objects.filter(pk=later.pk).update(sent_at=timezone.now()+timedelta(days=1))
    counts = (PurchaseRequisition.objects.count(), PurchaseOrder.objects.count(),
              GoodsReceiptNote.objects.count(), StockLedger.objects.count())
    response = _response(user, date_from=(today-timedelta(days=10)).isoformat(), date_to=today.isoformat())
    assert response.status_code == 200
    report = response.data
    assert report["threshold_pct"] == "10.00"
    changes = [c for c in report["price_changes"] if c["currency"] == "UGX"]
    assert len(changes) == 1
    assert changes[0]["previous_order_number"] == prior.lpo_number
    assert changes[0]["latest_order_number"] == latest.lpo_number
    assert changes[0]["change_pct"] == "20.00"
    assert changes[0]["flagged"] is True
    rows = {r["source_type"]: r for r in report["quote_variances"]}
    assert rows["vendor_quote"]["baseline_order_number"] == latest.lpo_number
    assert rows["vendor_quote"]["baseline_unit_price"] == "120.0000"
    assert rows["vendor_quote"]["quoted_unit_price"] == "150.0000"
    assert rows["vendor_quote"]["change_pct"] == "25.00"
    assert rows["vendor_quote"]["flagged"] is True
    assert rows["allocated_quote"]["change_pct"] == "20.00"
    assert rows["unsent_lpo"]["quoted_unit_price"] == "150.0000"
    assert rows["unsent_lpo"]["change_pct"] == "25.00"
    assert counts == (PurchaseRequisition.objects.count(), PurchaseOrder.objects.count(),
                      GoodsReceiptNote.objects.count(), StockLedger.objects.count())
    advanced = _response(user, threshold_pct="26")
    assert advanced.status_code == 200
    assert not any(r["flagged"] for r in advanced.data["quote_variances"])


@pytest.mark.django_db
def test_unknown_quotes_expiry_and_currency_evidence(purchasing):
    s = purchasing
    user = _role(s["employee"], "Procurement Manager")
    today = s["today"]
    s["order"](5, D("2"), D("100"))
    # Non-base quote unit has no immutable conversion factor.
    alt = _request(s)
    _quote(s, alt, unit=s["carton"], valid_until=today+timedelta(days=1))
    no_date = _request(s)
    _quote(s, no_date)
    foreign = _request(s, currency="USD")
    _quote(s, foreign, valid_until=today+timedelta(days=2))
    expired = _request(s)
    _quote(s, expired, valid_until=today-timedelta(days=1))
    closed = _request(s, status=PRStatus.CLOSED)
    _quote(s, closed, valid_until=today+timedelta(days=1))
    result = _response(user)
    assert result.status_code == 200
    rows = {r["reference"]:r for r in result.data["quote_variances"]}
    assert set(rows) == {alt.requisition_number, no_date.requisition_number, foreign.requisition_number}
    for row in rows.values():
        assert row["evidence_status"] == "unknown"
        assert row["change_pct"] is None and row["flagged"] is None
        assert row["baseline_unit_price"] is None
    assert "conversion" in rows[alt.requisition_number]["note"]
    assert "validity" in rows[no_date.requisition_number]["note"]
    assert "currency" in rows[foreign.requisition_number]["note"]


@pytest.mark.django_db
def test_supplier_view_scope_roles_dates_and_combined_entitlement(purchasing):
    s = purchasing
    user = s["employee"].user
    today = s["today"]
    assert _response(user).status_code == 403
    _role(s["employee"], "Cost Controller")
    assert _response(user, branch=str(s["other"].pk)).status_code == 403
    assert _response(user, branch="not-a-uuid").status_code == 400
    assert _response(user, date_to=(today+timedelta(days=1)).isoformat()).status_code == 400
    assert _response(user, date_from=(today-timedelta(days=366)).isoformat()).status_code == 400
    assert _response(user, date_from="invalid").status_code == 400
    for invalid in ("NaN", "Infinity", "-1", "100.01", "1.234"):
        assert _response(user, threshold_pct=invalid).status_code == 400
    for valid in ("0", "100", "9.99"):
        assert _response(user, threshold_pct=valid).status_code == 200
    with override_settings(
        AXIS_DEPLOYMENT_PROFILE="combined",
        AXIS_INDUSTRY_MODULES=("core", "hospitality", "retail_catalogue"),
        AXIS_COMBINED_BRANCH_SECTORS={str(s["branch"].pk):"hospitality", str(s["other"].pk):"retail"},
    ):
        assert _response(user).status_code == 200
        other_user = _role(s["outsider"], "Procurement Manager")
        assert _response(other_user).status_code == 200
        assert _response(other_user, branch=str(s["branch"].pk)).status_code == 403
    with override_settings(AXIS_DEPLOYMENT_PROFILE="combined", AXIS_COMBINED_BRANCH_SECTORS={}):
        assert _response(user).status_code == 403
    tech = Group.objects.get_or_create(name="System Administrator")[0]
    user.groups.add(tech)
    assert _response(user).status_code == 403
    user.groups.remove(tech)
    user.is_superuser = True
    user.save(update_fields=["is_superuser"])
    assert _response(user).status_code == 403
    user.is_superuser = False
    user.save(update_fields=["is_superuser"])
    s["employee"].is_active = False
    s["employee"].save(update_fields=["is_active"])
    assert _response(user).status_code == 403
