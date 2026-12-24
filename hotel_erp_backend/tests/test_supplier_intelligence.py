"""Read-only purchasing intelligence: scope, snapshot prices, receipt evidence."""
from datetime import timedelta
from decimal import Decimal as D
import json

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.departments.models import Branch, Department
from apps.employees.models import Employee
from apps.inventory.models import Category, InventoryBalance, Item, ItemUnitPrice, StockLedger, StoreLocation, UnitOfMeasure
from apps.materials_control.supplier_intelligence import build_supplier_intelligence
from apps.procurement.models import (
    GoodsInspection, GoodsInspectionItem, GoodsReceiptItem, GoodsReceiptNote,
    PurchaseOrder, PurchaseOrderItem, PurchaseRequisition, RequisitionItem,
)
from apps.vendors.models import Supplier
from core.constants.choices import ArticleUnitRole, GoodsReceiptStatus, POStatus, PRStatus


@pytest.fixture
def purchasing():
    today = timezone.localdate()
    branch = Branch.objects.create(name="Hotel A")
    other = Branch.objects.create(name="Hotel B")
    department = Department.objects.create(name="Purchasing")
    employee = Employee.objects.create(
        user=get_user_model().objects.create_user(username="buyer-a", employee_code="BUY-A", password="test-pass"),
        branch=branch, department=department, designation="Purchasing",
    )
    outsider = Employee.objects.create(
        user=get_user_model().objects.create_user(username="buyer-b", employee_code="BUY-B", password="test-pass"),
        branch=other, department=department, designation="Purchasing",
    )
    store = StoreLocation.objects.create(name="Store A", branch=branch)
    other_store = StoreLocation.objects.create(name="Store B", branch=other)
    unit = UnitOfMeasure.objects.create(name="Kilo", abbreviation="kg")
    carton = UnitOfMeasure.objects.create(name="Carton", abbreviation="ctn")
    item = Item.objects.create(category=Category.objects.create(name="Food"), name="Rice",
                               unit="kg", base_unit=unit, reorder_level=D("1"))
    ItemUnitPrice.objects.create(item=item, unit=carton, conversion_factor=D("10"), role=ArticleUnitRole.PURCHASE)
    supplier = Supplier.objects.create(name="Vendor", email="vendor@example.invalid", phone="000",
                                       address="Test", tin_number="T-01")
    def order(days, qty, price, *, purchase_unit=unit, site=branch, destination=store,
              buyer=employee, currency="UGX", expected_days=None, status=POStatus.ISSUED):
        request = PurchaseRequisition.objects.create(
            branch=site, requester=buyer, department=department, reason="Review rice",
            status=PRStatus.APPROVED, currency=currency,
        )
        source = RequisitionItem.objects.create(
            requisition=request, item=item, quantity=qty, unit=purchase_unit,
            destination_store=destination,
        )
        po = PurchaseOrder.objects.create(
            requisition=request, supplier=supplier, ordered_by=buyer, store=destination,
            expected_date=today-timedelta(days=expected_days) if expected_days is not None else None,
        )
        line = PurchaseOrderItem.objects.create(
            purchase_order=po, requisition_item=source, item=item, unit=purchase_unit,
            quantity=qty, unit_cost=price, destination_store=destination,
        )
        PurchaseOrder.objects.filter(pk=po.pk).update(status=status, sent_at=timezone.now()-timedelta(days=days))
        po.refresh_from_db()
        line.refresh_from_db()
        return po, line
    return locals()


def receipt(s, po, line, *, days, quantity, accepted=None, posted=False):
    received_on = s["today"]-timedelta(days=days)
    recorded_at = timezone.now()-timedelta(days=days)
    grn = GoodsReceiptNote.objects.create(purchase_order=po, received_by=s["employee"], received_date=received_on)
    entry = GoodsReceiptItem.objects.create(
        goods_receipt=grn, purchase_order_item=line, item=s["item"], store=s["store"],
        quantity_received=quantity, unit_cost=line.unit_cost,
    )
    if accepted is not None:
        inspection = GoodsInspection.objects.create(
            goods_receipt=grn, inspected_by=s["employee"], inspection_date=received_on,
        )
        evidence = GoodsInspectionItem.objects.create(
            inspection=inspection, goods_receipt_item=entry, item=s["item"],
            quantity_received=entry.base_quantity, quantity_accepted=accepted,
            quantity_rejected=entry.base_quantity-accepted,
            rejection_reason="Damaged" if accepted < entry.base_quantity else "",
        )
        GoodsInspectionItem.objects.filter(pk=evidence.pk).update(created_at=recorded_at, updated_at=recorded_at)
        grn.refresh_from_db()
        if posted:
            grn.post_to_inventory(posted_by=s["employee"])
            GoodsReceiptNote.objects.filter(pk=grn.pk).update(posted_at=recorded_at)
    else:
        GoodsReceiptNote.objects.filter(pk=grn.pk).update(status=GoodsReceiptStatus.RECEIVED)
    GoodsReceiptNote.objects.filter(pk=grn.pk).update(created_at=recorded_at)
    GoodsReceiptItem.objects.filter(pk=entry.pk).update(created_at=recorded_at)
    po.refresh_from_db()
    return grn, entry


@pytest.mark.django_db
def test_normalized_price_comparison_and_scoped_performance(purchasing):
    s = purchasing
    today = s["today"]
    prior, _ = s["order"](25, D("2"), D("1000"), purchase_unit=s["carton"], expected_days=20)
    po, line = s["order"](5, D("10"), D("120"), expected_days=2)
    # Four gross physical units on time, only three accepted and posted.
    receipt(s, po, line, days=3, quantity=D("4"), accepted=D("3"), posted=True)
    receipt(s, po, line, days=1, quantity=D("6"))
    # Different branch has the same supplier and article but a different price.
    s["order"](1, D("10"), D("9999"), site=s["other"],
               destination=s["other_store"], buyer=s["outsider"], expected_days=0)
    # Draft/cancelled orders must not alter snapshots or supplier commitment.
    s["order"](0, D("10"), D("50"), status=POStatus.CANCELLED)
    counts = (PurchaseOrder.objects.count(), StockLedger.objects.count(), InventoryBalance.objects.count(),
              GoodsReceiptNote.objects.count(), PurchaseRequisition.objects.count())
    report = build_supplier_intelligence(branch_ids=[s["branch"].pk], start_date=today-timedelta(days=10), end_date=today)
    json.dumps(report)
    assert counts == (PurchaseOrder.objects.count(), StockLedger.objects.count(), InventoryBalance.objects.count(),
                      GoodsReceiptNote.objects.count(), PurchaseRequisition.objects.count())
    assert len(report["suppliers"]) == 1
    row = report["suppliers"][0]
    assert row["branch_name"] == "Hotel A"
    assert row["issued_orders"] == row["ordered_lines"] == row["due_lines"] == 1
    assert row["on_time_lines"] == 0 and row["late_or_overdue_lines"] == 1
    assert row["ordered_value"] == "1200.00"
    assert row["physically_received_value"] == "1200.00"
    assert row["posted_value"] == "360.00"
    assert row["unposted_value"] == "720.00"
    assert row["rejected_value"] == "120.00"
    assert row["open_value"] == "840.00"
    assert row["posted_fill_pct"] == "30.00"
    assert len(report["price_changes"]) == 1
    change = report["price_changes"][0]
    assert change["previous_order_number"] == prior.lpo_number
    assert change["latest_order_number"] == po.lpo_number
    assert change["previous_unit_price"] == "100.0000"
    assert change["latest_unit_price"] == "120.0000"
    assert change["change_pct"] == "20.00"
    assert "9999" not in json.dumps(report)


@pytest.mark.django_db
def test_no_due_date_and_different_currencies_and_empty_scope(purchasing):
    s = purchasing
    s["order"](2, D("2"), D("100"))
    s["order"](1, D("2"), D("3"), currency="USD", expected_days=0)
    # Even a same-branch PO whose destination is another branch is excluded.
    s["order"](1, D("100"), D("5000"), destination=s["other_store"])
    report = build_supplier_intelligence(branch_ids=[s["branch"].pk], start_date=s["today"]-timedelta(days=2), end_date=s["today"])
    assert {row["currency"] for row in report["suppliers"]} == {"UGX", "USD"}
    assert report["summary"]["issued_orders"] == 2
    assert report["summary"]["no_due_date_lines"] == 1
    assert report["summary"]["late_or_overdue_lines"] == 1
    assert "ordered_value" not in report["summary"]
    assert not report["price_changes"]
    assert build_supplier_intelligence(
        branch_ids=[], start_date=s["today"], end_date=s["today"],
    )["suppliers"] == []


@pytest.mark.django_db
def test_cutoff_excludes_later_receipt_and_posting(purchasing):
    s = purchasing
    po, line = s["order"](4, D("10"), D("5"), expected_days=1)
    receipt(s, po, line, days=0, quantity=D("10"), accepted=D("10"), posted=True)
    earlier = build_supplier_intelligence(
        branch_ids=[s["branch"].pk], start_date=s["today"]-timedelta(days=5),
        end_date=s["today"]-timedelta(days=1),
    )["suppliers"][0]
    assert earlier["physically_received_value"] == earlier["posted_value"] == "0.00"
    assert earlier["open_value"] == "50.00" and earlier["late_or_overdue_lines"] == 1
    current = build_supplier_intelligence(
        branch_ids=[s["branch"].pk], start_date=s["today"]-timedelta(days=5), end_date=s["today"],
    )["suppliers"][0]
    assert current["posted_value"] == "50.00"
    assert current["late_or_overdue_lines"] == 1
