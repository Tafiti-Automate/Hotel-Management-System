from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.utils import timezone
from rest_framework.test import APIClient

from apps.departments.models import Branch, Department
from apps.employees.models import Employee
from apps.inventory.models import (
    Category, InventoryBalance, Item, StockCount, StockCountItem, StockLedger,
    StoreLocation, UnitOfMeasure,
)
from apps.materials_control.models import WasteRecord
from apps.materials_control.consumption_intelligence import build_consumption_intelligence, build_loss_exceptions
from core.constants.choices import LedgerReferenceType


@pytest.fixture
def context():
    today = timezone.localdate()
    branch = Branch.objects.create(name="Hotel one")
    other_branch = Branch.objects.create(name="Hotel two")
    department = Department.objects.create(name="Cost control")
    def staff(code, role, site):
        user = get_user_model().objects.create_user(username=code, employee_code=code, password="fictional-test")
        user.groups.add(Group.objects.get_or_create(name=role)[0])
        return Employee.objects.create(user=user, branch=site, department=department, designation=role)
    controller = staff("COST", "Cost Controller", branch)
    keeper = staff("KEEP", "Store Keeper", branch)
    outsider = staff("OUT", "Cost Controller", other_branch)
    cashier = staff("CASH", "Cashier", branch)
    location = StoreLocation.objects.create(branch=branch, name="Kitchen")
    other_store = StoreLocation.objects.create(branch=other_branch, name="Other Kitchen")
    unit = UnitOfMeasure.objects.create(name="Kilogram", abbreviation="kg")
    item = Item.objects.create(category=Category.objects.create(name="Food"), name="Rice", unit="kg",
                               base_unit=unit, reorder_level=D("5"))
    balance = InventoryBalance.objects.create(store=location, item=item, quantity_in_stock=D("100"),
                                               weighted_average_cost=D("2"))
    def count(day, system, physical):
        document = StockCount.objects.create(store=location, conducted_by=keeper, count_date=day)
        StockCountItem.objects.create(stock_count=document, item=item, physical_quantity=D(physical),
                                      system_quantity=D(system), unit_cost_snapshot=D("2"))
        document.submit()
        document.approve(controller)
        document.apply_variances()
        return document
    return locals()


def scope(c):
    return dict(branch_ids=[c["branch"].pk], start_date=c["today"], end_date=c["today"])


@pytest.mark.django_db
def test_actual_usage_is_count_reconciled_and_never_repriced(context):
    c = context
    c["count"](c["today"] - timedelta(days=1), "100", "100")
    # Synthetic posted POS movement and authorized stock receipt, in base units.
    StockLedger.objects.create(store=c["location"], item=c["item"], quantity_out=D("20"),
                               reference_type=LedgerReferenceType.POS_DEPLETION, reference_id=c["item"].pk)
    InventoryBalance.objects.filter(pk=c["balance"].pk).update(quantity_in_stock=D("80"))
    waste = WasteRecord.objects.create(outlet=c["location"], item=c["item"], unit=c["unit"],
                                        quantity=D("5"), reason_code="prep_spoilage", reported_by=c["keeper"])
    waste.submit(c["keeper"].user)
    StockLedger.objects.create(store=c["location"], item=c["item"], quantity_in=D("10"),
                               reference_type=LedgerReferenceType.GOODS_RECEIPT, reference_id=c["balance"].pk)
    InventoryBalance.objects.filter(pk=c["balance"].pk).update(quantity_in_stock=D("85"))
    closing = c["count"](c["today"], "85", "82")
    before = StockLedger.objects.count()
    InventoryBalance.objects.filter(pk=c["balance"].pk).update(weighted_average_cost=D("999"))
    report = build_consumption_intelligence(**scope(c))
    row = report["rows"][0]
    assert row["closing_reference"] == closing.count_no
    assert row["theoretical_pos"] == "20.0000"
    assert row["recorded_waste"] == "5.0000"
    assert row["other_net_movement"] == "10.0000"
    assert row["actual_consumption"] == "28.0000"
    assert row["unexplained_variance"] == "3.0000"
    assert row["variance_percent"] == "15.0000"
    assert row["variance_value"] == "6.0000"
    losses = build_loss_exceptions(**scope(c))["rows"]
    assert {r["exception"] for r in losses} == {"Unexplained shortage", "Documented waste"}
    assert any(r["value"] == "10.0000" for r in losses)
    assert StockLedger.objects.count() == before
    assert InventoryBalance.objects.get(pk=c["balance"].pk).quantity_in_stock == 82


@pytest.mark.django_db
def test_missing_anchor_and_incomplete_evidence_are_not_actual_usage(context):
    c = context
    c["count"](c["today"], "100", "97")
    rows = build_consumption_intelligence(**scope(c))["rows"]
    assert len(rows) == 1
    assert rows[0]["actual_consumption"] is None
    assert rows[0]["observed_shortage"] == "3.0000"
    assert rows[0]["evidence_status"] == "Opening physical count unavailable"
    assert not build_consumption_intelligence(branch_ids=[c["other_branch"].pk],
                                              start_date=c["today"], end_date=c["today"])["rows"]


@pytest.mark.django_db
def test_actual_usage_suppressed_if_ledger_does_not_reconcile(context):
    c = context
    c["count"](c["today"]-timedelta(days=1), "100", "100")
    # Unexplained book mutation: never claim that this is recipe usage.
    InventoryBalance.objects.filter(pk=c["balance"].pk).update(quantity_in_stock=D("80"))
    c["count"](c["today"], "80", "78")
    row = build_consumption_intelligence(**scope(c))["rows"][0]
    assert row["actual_consumption"] is None
    assert "does not reconcile" in row["evidence_status"]


@pytest.mark.django_db
def test_report_endpoint_roles_dates_and_branch_scope(context):
    c = context
    c["count"](c["today"], "100", "98")
    client = APIClient()
    client.force_authenticate(user=c["controller"].user)
    query = {"date_from": c["today"].isoformat(), "date_to": c["today"].isoformat()}
    base = "/api/v1/reports/analysis/"
    for report_id in ("consumptionVariance", "menuCostIntelligence", "supplierDeliveryPerformance", "supplierOrderPriceTrend"):
        response = client.get(base+report_id+"/", query)
        assert response.status_code == 200
        assert "columns" in response.data and "results" in response.data
    response = client.get(base+"stockLossExceptions/", query)
    assert response.status_code == 200 and response.data["count"] == 1
    assert client.get(base+"stockLossExceptions/", {**query, "branch": str(c["other_branch"].pk)}).data["count"] == 0
    assert client.get(base+"stockLossExceptions/", {**query, "date_from":"bad-date"}).status_code == 400
    client.force_authenticate(user=c["outsider"].user)
    assert client.get(base+"stockLossExceptions/", query).data["count"] == 0
    client.force_authenticate(user=c["cashier"].user)
    assert client.get(base+"stockLossExceptions/", query).status_code == 403

@pytest.mark.django_db
def test_loss_notifications_are_opt_in_and_deduplicated(context, settings):
    from io import StringIO
    from django.core.management import call_command
    from apps.notifications.models import Notification
    from apps.materials_control.cost_loss_notifications import sync_cost_loss_notifications
    c = context
    c["count"](c["today"], "100", "97")
    settings.INVENTORY_LOSS_ALERTS_ENABLED = False
    assert sync_cost_loss_notifications(c["controller"]) == []
    settings.INVENTORY_LOSS_ALERTS_ENABLED = True
    waste = WasteRecord.objects.create(outlet=c["location"], item=c["item"], unit=c["unit"],
                                        quantity=D("2"), reason_code="prep_spoilage", reported_by=c["keeper"])
    waste.submit(c["keeper"].user)
    operational_counts = (StockLedger.objects.count(), WasteRecord.objects.count(), StockCount.objects.count())
    client = APIClient()
    client.force_authenticate(user=c["controller"].user)
    assert client.get("/api/v1/notifications/").status_code == 200
    for _ in range(2):
        call_command("sync_cost_loss_notifications", stdout=StringIO())
    assert Notification.objects.filter(employee=c["controller"], deduplication_key__startswith="cost-count-loss:").count() == 1
    assert Notification.objects.filter(employee=c["controller"], deduplication_key__startswith="cost-waste:").count() == 1
    assert not Notification.objects.filter(employee__in=[c["keeper"], c["outsider"], c["cashier"]], deduplication_key__startswith="cost-").exists()
    assert operational_counts == (StockLedger.objects.count(), WasteRecord.objects.count(), StockCount.objects.count())
