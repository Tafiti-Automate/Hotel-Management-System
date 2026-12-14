"""Query budgets for paginated read paths; no accounting or posting changes."""
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.departments.models import Branch, Department
from apps.employees.models import Employee
from apps.inventory.models import (
    Category, InventoryBalance, Item, StockLedger, StoreLocation,
    StoreRequisition, StoreRequisitionItem,
)
from apps.inventory.serializers import InventoryBalanceSerializer
from core.constants.choices import LedgerReferenceType, StoreRequisitionStatus


@pytest.mark.django_db
def test_balance_page_matches_single_record_evidence_with_constant_query_budget():
    branch = Branch.objects.create(name="Query budget property")
    store_a = StoreLocation.objects.create(branch=branch, name="Budget A")
    store_b = StoreLocation.objects.create(branch=branch, name="Budget B")
    category = Category.objects.create(name="Budget category")
    department = Department.objects.create(name="Budget department")
    user = get_user_model().objects.create_user(username="budget-user", employee_code="QB-01")
    employee = Employee.objects.create(user=user, branch=branch, department=department, designation="Requester")
    request = StoreRequisition.objects.create(
        requisition_no="QB-REQUEST", department=department, store=store_a,
        requested_by=employee, status=StoreRequisitionStatus.APPROVED,
    )
    balances = []
    for i in range(8):
        item = Item.objects.create(category=category, name=f"Budget article {i}", sku=f"QB-{i}", unit="kg", reorder_level=Decimal("0.00"))
        store = store_a if i % 2 == 0 else store_b
        balances.append(InventoryBalance.objects.create(
            item=item, store=store, quantity_in_stock=Decimal("20"),
            quantity_reserved=Decimal("3"), weighted_average_cost=Decimal("15"),
        ))
        if i == 0:
            StoreRequisitionItem.objects.create(
                requisition=request, item=item, quantity_requested=Decimal("5"),
                quantity_approved=Decimal("4"), quantity_issued=Decimal("1"),
            )
        StockLedger.objects.create(item=item, store=store, reference_type=LedgerReferenceType.STOCK_ISSUE,
                                   reference_id=uuid4(), quantity_out=Decimal("2"))
        StockLedger.objects.create(item=item, store=store, reference_type=LedgerReferenceType.SALE,
                                   reference_id=uuid4(), quantity_out=Decimal("7"))
        # Same article, different store must not leak into the page pair.
        StockLedger.objects.create(item=item, store=store_b if store == store_a else store_a,
                                   reference_type=LedgerReferenceType.STOCK_TRANSFER,
                                   reference_id=uuid4(), quantity_out=Decimal("9"))
    rows = list(InventoryBalance.objects.filter(pk__in=[r.pk for r in balances]).select_related(
        "item__category", "item__base_unit", "store__branch",
    ))
    expected = [InventoryBalanceSerializer(row).data for row in rows]
    for sample in (rows[:1], rows):
        with CaptureQueriesContext(connection) as queries:
            actual = list(InventoryBalanceSerializer(
                sample, many=True, context={"view": SimpleNamespace(action="list")},
            ).data)
        assert len(queries) <= 2, [q["sql"] for q in queries.captured_queries]
        assert actual == expected[:len(sample)]
    assert all(Decimal(str(row["issued_transferred_quantity"])) == Decimal("2") for row in expected)
    assert any(Decimal(str(row["calculated_reserved_quantity"])) == Decimal("3") for row in expected)
    assert all(Decimal(str(row["total_value"])) == Decimal("300") for row in expected)
