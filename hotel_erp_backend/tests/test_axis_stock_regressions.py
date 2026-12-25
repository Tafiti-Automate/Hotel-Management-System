"""Synthetic AXIS operational stock boundary regressions using real role/token access."""
from decimal import Decimal
from uuid import uuid4

import pytest
from django.test import override_settings

from apps.departments.models import Department
from apps.inventory.models import (
    Category, InventoryBalance, Item, StockLedger, StoreLocation,
    StoreRequisition, StoreRequisitionItem, UnitOfMeasure,
)
from apps.materials_control.models import OutletAssignment, UsageGroup, WasteRecord
from .test_combined_workspace import MODULES, token_client
from .test_hospitality_api import operational_context


WASTE = "/api/v1/waste-records/"


@pytest.fixture
def stock_context(operational_context):
    c = operational_context
    branch, other_branch = c["a"], c["b"]
    _, supervisor = c["staff"]("Department Supervisor", "stock-supervisor", branch)
    _, second = c["staff"]("Department Supervisor", "another-supervisor", branch)
    _, other = c["staff"]("Department Supervisor", "retail-supervisor", other_branch)
    _, reviewer = c["staff"]("Department Head", "stock-reviewer", branch)
    outlet = c["outlet_a"]
    unassigned = StoreLocation.objects.create(branch=branch, name="Unassigned Kitchen")
    other_outlet = c["outlet_b"]
    for employee, location in ((supervisor, outlet), (second, outlet), (other, other_outlet)):
        OutletAssignment.objects.create(employee=employee, outlet=location, is_active=True)
    unit = UnitOfMeasure.objects.create(name="Waste unit", abbreviation="wunit")
    category = Category.objects.create(name="Waste category")
    item = Item.objects.create(category=category, name="Waste item", sku="WASTE-001", unit="unit",
                               base_unit=unit, reorder_level=Decimal("1"))
    for location in (outlet, unassigned, other_outlet):
        InventoryBalance.objects.create(item=item, store=location, quantity_in_stock=Decimal("10"))
    group = UsageGroup.objects.create(branch=branch, name="Spoilage")
    foreign_group = UsageGroup.objects.create(branch=other_branch, name="Other spoilage")
    payload = {"outlet": str(outlet.pk), "item": str(item.pk), "unit": str(unit.pk),
               "reason_code": "usage_group", "usage_group": str(group.pk),
               "quantity": "2.0000", "note": "Synthetic spoilage"}
    with override_settings(AXIS_DEPLOYMENT_PROFILE="combined", AXIS_INDUSTRY_MODULES=MODULES,
                           AXIS_COMBINED_BRANCH_SECTORS={str(branch.pk): "hospitality", str(other_branch.pk): "retail"}):
        yield locals()


@pytest.mark.django_db
def test_waste_edit_delete_and_review_are_scoped_and_posted_records_immutable(stock_context):
    c = stock_context
    client = token_client(c["supervisor"])
    payload = c["payload"]
    spoof = Department.objects.create(name="Spoofed waste department")
    created = client.post(WASTE, dict(payload, department=str(spoof.pk)), format="json")
    assert created.status_code == 201, created.data
    key = created.data["id"]
    waste = WasteRecord.objects.get(pk=key)
    assert waste.department_id == c["supervisor"].department_id
    assert waste.reported_by_id == c["supervisor"].pk

    for outlet in (c["unassigned"], c["other_outlet"]):
        denied = client.patch(WASTE + f"{key}/", {"outlet": str(outlet.pk), "reason_code": "expired",
                                                "usage_group": None}, format="json")
        assert denied.status_code == 403, denied.data
        waste.refresh_from_db()
        assert waste.outlet_id == c["outlet"].pk
    assert token_client(c["second"]).delete(WASTE + f"{key}/").status_code == 403
    assert token_client(c["other"]).get(WASTE + f"{key}/").status_code == 404
    edited = client.patch(WASTE + f"{key}/", {"quantity": "3.0000"}, format="json")
    assert edited.status_code == 200, edited.data
    submitted = client.post(WASTE + f"{key}/submit/", {}, format="json")
    assert submitted.status_code == 200, submitted.data
    assert client.post(WASTE + f"{key}/submit/", {}, format="json").status_code == 400
    assert client.delete(WASTE + f"{key}/").status_code == 400
    assert client.patch(WASTE + f"{key}/", {"quantity": "4"}, format="json").status_code == 400
    review = token_client(c["reviewer"]).post(WASTE + f"{key}/review/", {"flagged": False, "note": "Accepted"}, format="json")
    assert review.status_code == 200, review.data
    waste.refresh_from_db()
    assert waste.status == WasteRecord.STATUS_REVIEWED
    assert StockLedger.objects.filter(reference_id=waste.pk, reference_type="waste").count() == 1
    assert InventoryBalance.objects.get(item=c["item"], store=c["outlet"]).quantity_in_stock == Decimal("7")
    assert InventoryBalance.objects.get(item=c["item"], store=c["unassigned"]).quantity_in_stock == Decimal("10")
    assert InventoryBalance.objects.get(item=c["item"], store=c["other_outlet"]).quantity_in_stock == Decimal("10")


@pytest.mark.django_db
def test_atomic_waste_browser_submission_replay_never_deducts_twice(stock_context):
    c = stock_context
    client = token_client(c["supervisor"])
    key = str(uuid4())
    body = dict(c["payload"], request_id=key)
    first = client.post(WASTE + "record/", body, format="json")
    assert first.status_code == 201, first.data
    assert str(first.data["id"]) == key
    assert first.data["inventory_changes_applied"] is True
    # Replay after a lost success response and later master-data deactivation.
    c["group"].is_active = False
    c["group"].save()
    repeat = client.post(WASTE + "record/", body, format="json")
    assert repeat.status_code == 200, repeat.data
    assert str(repeat.data["id"]) == key
    changed = client.post(WASTE + "record/", dict(body, quantity="4.0000"), format="json")
    assert changed.status_code == 400, changed.data
    spoof = token_client(c["second"]).post(WASTE + "record/", body, format="json")
    assert spoof.status_code == 400, spoof.data
    # A failed posting does not leave a stranded draft or partial stock entry.
    bad_key = str(uuid4())
    invalid = client.post(WASTE + "record/", dict(body, request_id=bad_key, quantity="999",
                                                 reason_code="expired", usage_group=None), format="json")
    assert invalid.status_code == 400, invalid.data
    assert not WasteRecord.objects.filter(pk=bad_key).exists()
    assert not StockLedger.objects.filter(reference_id=bad_key).exists()
    assert WasteRecord.objects.count() == 1
    assert StockLedger.objects.filter(reference_id=key, reference_type="waste").count() == 1
    assert InventoryBalance.objects.get(item=c["item"], store=c["outlet"]).quantity_in_stock == Decimal("8")
    # Retail supervisor can record only in retail property; hotel usage group rejected.
    retail = token_client(c["other"])
    retail_body = dict(body, request_id=str(uuid4()), outlet=str(c["other_outlet"].pk))
    assert retail.post(WASTE + "record/", retail_body, format="json").status_code == 400
    retail_body["usage_group"] = str(c["foreign_group"].pk)
    posted = retail.post(WASTE + "record/", retail_body, format="json")
    assert posted.status_code == 201, posted.data
    assert retail.post(WASTE + "record/", retail_body, format="json").status_code == 200
    assert InventoryBalance.objects.get(item=c["item"], store=c["other_outlet"]).quantity_in_stock == Decimal("8")


@pytest.mark.django_db
def test_actual_supervisor_can_edit_own_draft_line_but_cannot_move_or_claim_posting(stock_context):
    c = stock_context
    employee = c["supervisor"]
    foreign = c["other"]
    request = StoreRequisition.objects.create(department=employee.department, requested_by=employee,
                                               store=c["outlet"], purpose="Synthetic request")
    other_request = StoreRequisition.objects.create(department=foreign.department, requested_by=foreign,
                                                     store=c["other_outlet"], purpose="Other property request")
    client = token_client(employee)
    endpoint = "/api/v1/store-requisition-items/"
    response = client.post(endpoint, {"requisition": str(request.pk), "item": str(c["item"].pk),
                                     "unit": str(c["unit"].pk), "quantity_requested": "3"}, format="json")
    assert response.status_code == 201, response.data
    line_id = response.data["id"]
    url = endpoint + f"{line_id}/"
    increase = client.patch(url, {"quantity_requested": "4"}, format="json")
    assert increase.status_code == 400, increase.data
    good = client.patch(url, {"quantity_requested": "2"}, format="json")
    assert good.status_code == 200, good.data
    rejected = client.patch(url, {"requisition": str(other_request.pk)}, format="json")
    assert rejected.status_code == 400, rejected.data
    claimed = client.patch(url, {"quantity_approved": "2", "quantity_issued": "2"}, format="json")
    assert claimed.status_code == 400, claimed.data
    # The legacy issued-data field is now read-only even when sent alone.
    response = client.patch(url, {"quantity_issued": "1"}, format="json")
    assert response.status_code == 200, response.data
    line = StoreRequisitionItem.objects.get(pk=line_id)
    assert line.requisition_id == request.pk
    assert line.quantity_requested == Decimal("2")
    assert line.quantity_approved == line.quantity_issued == Decimal("0")
    assert token_client(foreign).get(url).status_code == 404
