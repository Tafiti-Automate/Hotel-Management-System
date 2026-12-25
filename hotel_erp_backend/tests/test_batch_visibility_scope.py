"""Read-only expiry evidence cannot cross active branch or assigned stores."""
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.departments.models import Branch, Department
from apps.employees.models import Employee
from apps.inventory.models import Category, Item, InventoryBatch, StoreLocation, StoreKeeperAssignment


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["Cost Controller", "Store Keeper"])
def test_batch_visibility_read_only_scoped(role, settings):
    call_command("setup_hotel_roles", verbosity=0)
    branch = Branch.objects.create(name="Batch scope A")
    other_branch = Branch.objects.create(name="Batch scope B")
    department = Department.objects.create(name="Batch audit")
    user = get_user_model().objects.create_user(
        username="batch-scope-operator", employee_code="BATCH-SCOPE-1", password="test-pass-123",
    )
    user.groups.add(Group.objects.get(name=role))
    employee = Employee.objects.create(user=user, branch=branch, department=department, designation=role)
    store = StoreLocation.objects.create(branch=branch, name="Assigned batches")
    second_store = StoreLocation.objects.create(branch=branch, name="Unassigned batches")
    other_store = StoreLocation.objects.create(branch=other_branch, name="Another branch")
    if role == "Store Keeper":
        StoreKeeperAssignment.objects.create(employee=employee, store=store)
        # Stale cross-workspace assignments must not expose another sector.
        StoreKeeperAssignment.objects.bulk_create([StoreKeeperAssignment(employee=employee, store=other_store)])
    article = Item.objects.create(
        category=Category.objects.create(name="Batch scope category"),
        name="Batch rice", sku="BATCH-RICE", unit="kg", reorder_level=Decimal("0"),
    )
    records = [
        InventoryBatch.objects.create(item=article, store=location, quantity=Decimal("10"),
                                      remaining_quantity=Decimal("8"), unit_cost=Decimal("3"))
        for location in (store, second_store, other_store)
    ]
    settings.AXIS_DEPLOYMENT_PROFILE = "combined"
    settings.AXIS_COMBINED_BRANCH_SECTORS = {str(branch.pk): "hospitality", str(other_branch.pk): "retail"}
    client = APIClient()
    client.force_authenticate(user=user)
    response = client.get("/api/v1/inventory-batches/")
    assert response.status_code == 200
    rows = response.data.get("results", response.data) if isinstance(response.data, dict) else response.data
    assert str(records[0].pk) in {str(row["id"]) for row in rows}
    assert (str(records[1].pk) in {str(row["id"]) for row in rows}) == (role == "Cost Controller")
    assert str(records[2].pk) not in {str(row["id"]) for row in rows}
    assert all(row["base_unit_name"] == "kg" for row in rows)
    assert client.get(f"/api/v1/inventory-batches/{records[2].pk}/").status_code == 404
    assert client.patch(f"/api/v1/inventory-batches/{records[0].pk}/", {"remaining_quantity": "1"}).status_code == 403
