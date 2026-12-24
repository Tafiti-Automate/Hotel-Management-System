"""Replenishment advice must not mutate operational purchasing or stock."""
from datetime import timedelta
from decimal import Decimal as D
from io import StringIO

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.departments.models import Branch, Department
from apps.employees.models import Employee
from apps.inventory.models import (
    Category, InventoryBalance, Item, ReorderRule, StockLedger, StoreKeeperAssignment,
    StoreLocation, SupplierItemPrice, UnitOfMeasure,
)
from apps.inventory.replenishment import forecast, sync_replenishment_notifications_for_employee
from apps.notifications.models import Notification
from apps.procurement.models import PurchaseOrder, PurchaseOrderItem, PurchaseRequisition, RequisitionItem
from apps.vendors.models import Supplier
from core.constants.choices import LedgerReferenceType, POStatus, PRStatus


def test_projection_accounts_for_arrival_timing_and_existing_pipeline():
    today = timezone.localdate()
    base = dict(today=today, available=D("10"), daily=D("15"), minimum=D("5"),
                target=D("20"), lead_days=2)
    assert forecast(**base, arrivals=[(today, D("50"))], pipeline=D("0")) is None
    delayed = forecast(**base, arrivals=[(today + timedelta(days=2), D("50"))], pipeline=D("0"))
    assert delayed.critical
    assert delayed.additional == 0
    short = forecast(**base, arrivals=[], pipeline=D("12"))
    assert short.critical and short.projected == D("-20") and short.additional == D("28")


@pytest.fixture
def scenario():
    department = Department.objects.create(name="Buying")
    branch = Branch.objects.create(name="Hotel")
    other_branch = Branch.objects.create(name="Other hotel")
    store = StoreLocation.objects.create(branch=branch, name="Main Store")
    alternate = StoreLocation.objects.create(branch=branch, name="Alternate Store")
    def staff(name, role, site=branch, active=True):
        user = get_user_model().objects.create_user(username=name, employee_code=name, password="test-pass-123")
        user.groups.add(Group.objects.get_or_create(name=role)[0])
        return Employee.objects.create(user=user, department=department, branch=site,
                                       designation=role, is_active=active)
    keeper = staff("KEEP", "Store Keeper")
    other_keeper = staff("OTHERKEEP", "Store Keeper")
    StoreKeeperAssignment.objects.create(store=store, employee=keeper)
    StoreKeeperAssignment.objects.create(store=alternate, employee=other_keeper)
    controller = staff("COST", "Cost Controller")
    procurement = staff("PROC", "Procurement Manager")
    manager = staff("GM", "General Manager")
    outsider = staff("OUT", "Procurement Manager", other_branch)
    inactive = staff("INACTIVE", "Cost Controller", active=False)
    unit = UnitOfMeasure.objects.create(name="Kilogram", abbreviation="kg")
    category = Category.objects.create(name="Food")
    item = Item.objects.create(category=category, name="Rice", unit="kg", base_unit=unit,
                               reorder_level=D("5"), maximum_level=D("20"))
    balance = InventoryBalance.objects.create(item=item, store=store, quantity_in_stock=D("20"),
                                               quantity_reserved=D("9"), quantity_quarantined=D("1"))
    ReorderRule.objects.create(item=item, store=store, minimum_level=D("5"), reorder_quantity=D("15"))
    supplier = Supplier.objects.create(name="Supplier", email="supplier@example.invalid",
                                       phone="000", address="Test", tin_number="TEST")
    SupplierItemPrice.objects.create(item=item, supplier=supplier, unit=unit, unit_price=D("10"), lead_time_days=2)
    today = timezone.localdate()
    movement = StockLedger.objects.create(item=item, store=store, quantity_out=D("420"),
                                         reference_type=LedgerReferenceType.STOCK_ISSUE,
                                         reference_id=balance.pk, business_date=today-timedelta(days=1))
    return locals()


@pytest.mark.django_db
@override_settings(INVENTORY_REPLENISHMENT_ALERTS_ENABLED=True)
def test_inbox_and_command_scope_deduplicate_and_never_purchase(scenario):
    s = scenario
    before = (PurchaseRequisition.objects.count(), PurchaseOrder.objects.count(), StockLedger.objects.count())
    client = APIClient()
    client.force_authenticate(user=s["keeper"].user)
    first = client.get("/api/v1/notifications/")
    second = client.get("/api/v1/notifications/")
    assert first.status_code == second.status_code == 200
    assert first.data["count"] == second.data["count"] == 1
    assert "Critical shortage" in first.data["results"][0]["title"]
    assert "Suggested additional quantity: 40" in first.data["results"][0]["message"]
    for _ in range(2):
        call_command("sync_replenishment_notifications", stdout=StringIO())
    for key in ("keeper", "controller", "procurement", "manager"):
        assert Notification.objects.filter(employee=s[key], deduplication_key__startswith="purchase-needed:").count() == 1
    for key in ("other_keeper", "outsider", "inactive"):
        assert not Notification.objects.filter(employee=s[key]).exists()
    assert before == (PurchaseRequisition.objects.count(), PurchaseOrder.objects.count(), StockLedger.objects.count())
    s["balance"].refresh_from_db()
    assert s["balance"].quantity_in_stock == 20
    assert s["balance"].quantity_reserved == 9


@pytest.mark.django_db
@override_settings(INVENTORY_REPLENISHMENT_ALERTS_ENABLED=True)
def test_issued_quantity_covers_shortage_and_existing_request_reduces_new_advice(scenario):
    s = scenario
    req = PurchaseRequisition.objects.create(branch=s["branch"], requester=s["procurement"],
                                             department=s["department"], reason="Review rice", status=PRStatus.APPROVED)
    item_line = RequisitionItem.objects.create(requisition=req, item=s["item"], quantity=D("50"),
                                               unit=s["unit"], destination_store=s["store"])
    pending = sync_replenishment_notifications_for_employee(s["keeper"])
    assert len(pending) == 1 and "pending requisitions 50" in pending[0].message
    assert "Suggested additional quantity: 0" in pending[0].message
    order = PurchaseOrder.objects.create(requisition=req, supplier=s["supplier"], ordered_by=s["procurement"],
                                        store=s["store"], expected_date=timezone.localdate())
    PurchaseOrderItem.objects.create(purchase_order=order, requisition_item=item_line, item=s["item"],
                                     unit=s["unit"], quantity=D("50"), unit_cost=D("10"),
                                     destination_store=s["store"])
    PurchaseOrder.objects.filter(pk=order.pk).update(status=POStatus.ISSUED)
    assert sync_replenishment_notifications_for_employee(s["controller"]) == []
    assert not Notification.objects.filter(employee=s["controller"]).exists()
    PurchaseOrder.objects.filter(pk=order.pk).update(status=POStatus.CANCELLED)
    assert len(sync_replenishment_notifications_for_employee(s["controller"])) == 1


@pytest.mark.django_db
@override_settings(INVENTORY_REPLENISHMENT_ALERTS_ENABLED=False)
def test_flag_off(scenario):
    assert sync_replenishment_notifications_for_employee(scenario["keeper"]) == []
    assert not Notification.objects.exists()

@pytest.mark.django_db
@override_settings(INVENTORY_REPLENISHMENT_ALERTS_ENABLED=True)
def test_warning_only_for_responsible_staff_and_weekly_dedup(scenario):
    s = scenario
    # Remaining stock is projected below minimum but above zero.
    InventoryBalance.objects.filter(pk=s["balance"].pk).update(quantity_in_stock=D("42"))
    first = sync_replenishment_notifications_for_employee(s["keeper"])
    second = sync_replenishment_notifications_for_employee(s["keeper"])
    assert len(first) == len(second) == 1
    assert first[0].pk == second[0].pk
    assert first[0].title.startswith("Purchase needed")
    assert "Projected stock at lead time 2" in first[0].message
    assert sync_replenishment_notifications_for_employee(s["manager"]) == []


@pytest.mark.django_db
@override_settings(INVENTORY_REPLENISHMENT_ALERTS_ENABLED=True)
def test_store_rule_without_balance_and_virtual_transit_excluded(scenario):
    s = scenario
    new_item = Item.objects.create(category=s["category"], name="Flour", unit="kg",
                                   base_unit=s["unit"], reorder_level=D("5"))
    ReorderRule.objects.create(item=new_item, store=s["store"], minimum_level=D("5"),
                               reorder_quantity=D("10"))
    virtual = StoreLocation.objects.create(branch=s["branch"], name="Transit",
                                           is_active=False, is_virtual_transit=True)
    ReorderRule.objects.create(item=new_item, store=virtual, minimum_level=D("5"),
                               reorder_quantity=D("10"))
    notices = sync_replenishment_notifications_for_employee(s["controller"])
    assert len(notices) == 2
    assert any("Flour" in notice.title and "Main Store" in notice.message for notice in notices)
    assert all("Transit" not in notice.message for notice in notices)
