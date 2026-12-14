from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError

from apps.customers.models import Customer, CustomerLedger
from apps.departments.models import Branch, Department
from apps.employees.models import Employee
from apps.finance.models import CashFlow, PaymentMethod
from apps.inventory.models import (
    Category,
    InventoryBalance,
    InventoryBatch,
    Item,
    ItemUnitPrice,
    StockLedger,
    StoreLocation,
    UnitOfMeasure,
)
from apps.sales.models import Sale, SaleItem
from core.constants.choices import CustomerLedgerType, SaleStatus


@pytest.mark.django_db
def test_sale_completion_posts_stock_cashflow_and_customer_ledger_once():
    user = get_user_model().objects.create_user(
        username="cashier",
        employee_code="EMP-SALE",
        password="test-pass-123",
    )
    department = Department.objects.create(name="Restaurant")
    employee = Employee.objects.create(
        user=user,
        department=department,
        designation="Cashier",
    )
    branch = Branch.objects.create(name="Main Hotel")
    store = StoreLocation.objects.create(branch=branch, name="Restaurant Store")
    category = Category.objects.create(name="Restaurant Stock")
    base_unit = UnitOfMeasure.objects.create(name="Bottle", abbreviation="btl")
    crate_unit = UnitOfMeasure.objects.create(name="Crate", abbreviation="crt")
    item = Item.objects.create(
        category=category,
        name="Mineral Water",
        unit="bottle",
        base_unit=base_unit,
        reorder_level=Decimal("10.00"),
    )
    ItemUnitPrice.objects.create(
        item=item,
        unit=crate_unit,
        conversion_factor=Decimal("12.0000"),
        selling_price=Decimal("84000.00"),
    )
    InventoryBalance.objects.create(
        item=item,
        store=store,
        quantity_in_stock=Decimal("30.00"),
    )
    customer = Customer.objects.create(name="Room 204 Guest")
    payment_method = PaymentMethod.objects.create(name="Cash")
    sale = Sale.objects.create(
        customer=customer,
        store=store,
        recorded_by=employee,
        payment_method=payment_method,
        amount_paid=Decimal("12000.00"),
    )
    sale_item = SaleItem.objects.create(
        sale=sale,
        item=item,
        unit=crate_unit,
        quantity=Decimal("2.00"),
        unit_price=Decimal("7000.00"),
    )

    sale.complete_sale()

    sale.refresh_from_db()
    customer.refresh_from_db()
    sale_item.refresh_from_db()
    assert sale_item.base_quantity == Decimal("24.0000")
    assert sale.total_amount == Decimal("14000.00")
    assert sale.balance == Decimal("2000.00")
    assert sale.status == SaleStatus.PARTIALLY_PAID
    assert sale.inventory_changes_applied is True
    assert InventoryBalance.objects.get(item=item, store=store).quantity_in_stock == Decimal("6.00")
    assert StockLedger.objects.get(reference_id=sale.id).quantity_out == Decimal("24.00")
    assert CashFlow.objects.get(reference=sale.receipt_no).amount == Decimal("12000.00")
    assert customer.balance == Decimal("2000.00")
    assert CustomerLedger.objects.filter(
        customer=customer,
        transaction_type=CustomerLedgerType.INVOICE,
    ).count() == 1
    assert CustomerLedger.objects.filter(
        customer=customer,
        transaction_type=CustomerLedgerType.PAYMENT,
    ).count() == 1

    with pytest.raises(ValidationError):
        sale.complete_sale()


@pytest.mark.django_db
def test_combined_retail_demand_and_reserved_stock_are_atomic():
    branch=Branch.objects.create(name="Retail integrity branch")
    store=StoreLocation.objects.create(branch=branch,name="Retail stock")
    item=Item.objects.create(category=Category.objects.create(name="Retail items"),name="Water",unit="bottle",reorder_level=Decimal("0"))
    bal=InventoryBalance.objects.create(item=item,store=store,quantity_in_stock=Decimal("10"),weighted_average_cost=Decimal("50"))
    batch=InventoryBatch.objects.create(item=item,store=store,quantity=Decimal("5"),remaining_quantity=Decimal("5"),unit_cost=Decimal("50"))
    customer=Customer.objects.create(name="Retail customer")
    sale=Sale.objects.create(store=store,customer=customer)
    # NULL unit is not unique on PostgreSQL; both lines must be aggregated.
    a=SaleItem.objects.create(sale=sale,item=item,quantity=Decimal("6"),unit_price=Decimal("100"))
    b=SaleItem.objects.create(sale=sale,item=item,quantity=Decimal("6"),unit_price=Decimal("100"))
    with pytest.raises(ValidationError,match="combined sale quantity"):
        sale.complete_sale()
    bal.refresh_from_db();sale.refresh_from_db();batch.refresh_from_db()
    assert bal.quantity_in_stock==10 and not sale.inventory_changes_applied
    assert batch.remaining_quantity==5
    assert not StockLedger.objects.filter(reference_id=sale.pk).exists()
    b.quantity=Decimal("3");b.save()
    bal.quantity_reserved=Decimal("2");bal.save()
    with pytest.raises(ValidationError,match="combined sale quantity"):
        sale.complete_sale()
    bal.quantity_reserved=Decimal("0");bal.save()
    sale.complete_sale()
    bal.refresh_from_db()
    movement=StockLedger.objects.get(reference_id=sale.pk)
    assert bal.quantity_in_stock==1
    assert movement.quantity_out==9 and movement.total_cost_snapshot==450
    assert movement.unit_cost_snapshot==50
    batch.refresh_from_db()
    assert batch.remaining_quantity==0

@pytest.mark.django_db
def test_legacy_sale_rejects_batch_goods_and_overpayment():
    branch=Branch.objects.create(name="Retail batch branch")
    store=StoreLocation.objects.create(branch=branch,name="Retail batch store")
    item=Item.objects.create(category=Category.objects.create(name="Retail expiry"),name="Milk",unit="piece",expiry_tracking=True,reorder_level=Decimal("0"))
    bal=InventoryBalance.objects.create(item=item,store=store,quantity_in_stock=5)
    customer=Customer.objects.create(name="Batch customer")
    method=PaymentMethod.objects.create(name="Batch test cash")
    sale=Sale.objects.create(store=store,customer=customer,payment_method=method,amount_paid=200)
    SaleItem.objects.create(sale=sale,item=item,quantity=1,unit_price=100)
    with pytest.raises(ValidationError,match="Payment cannot exceed"):
        sale.complete_sale()
    sale.amount_paid=100;sale.save()
    with pytest.raises(ValidationError,match="FEFO"):
        sale.complete_sale()
    bal.refresh_from_db()
    assert bal.quantity_in_stock==5
    assert not StockLedger.objects.filter(reference_id=sale.pk).exists()


@pytest.mark.django_db
def test_legacy_sale_api_property_scope_and_completed_document_lock():
    from django.contrib.auth.models import Permission
    from rest_framework.test import APIClient
    from apps.materials_control.models import OutletAssignment
    user=get_user_model().objects.create_user(username="retail-scope",employee_code="RETAIL-SCOPE",password="test-pass-123")
    department=Department.objects.create(name="Retail Operations")
    branch=Branch.objects.create(name="Retail scope A")
    other=Branch.objects.create(name="Retail scope B")
    employee=Employee.objects.create(user=user,department=department,branch=branch,designation="Cashier")
    user.user_permissions.add(*Permission.objects.filter(content_type__app_label="sales"))
    store=StoreLocation.objects.create(branch=branch,name="Retail A")
    other_store=StoreLocation.objects.create(branch=other,name="Retail B")
    OutletAssignment.objects.create(employee=employee,outlet=store,is_active=True)
    local=Sale.objects.create(store=store,inventory_changes_applied=True)
    remote=Sale.objects.create(store=other_store)
    client=APIClient();client.force_authenticate(user=user)
    endpoint="/api/v1/sales/"
    result=client.get(endpoint)
    assert result.status_code==200,result.data
    assert result.data["count"]==1
    assert client.get(endpoint+str(remote.pk)+"/").status_code==404
    assert client.patch(endpoint+str(local.pk)+"/",{"note":"changed"},format="json").status_code==400
    assert client.delete(endpoint+str(local.pk)+"/").status_code==400
    assert client.post(endpoint,{"store":str(other_store.pk)},format="json").status_code==403
    local.refresh_from_db()
    assert local.note=="" and local.inventory_changes_applied


@pytest.mark.django_db
def test_legacy_sale_blocks_named_lot_without_tracking_flag():
    branch=Branch.objects.create(name="Named lot branch")
    store=StoreLocation.objects.create(branch=branch,name="Named lot store")
    item=Item.objects.create(category=Category.objects.create(name="Named lot"),name="Juice",unit="piece",reorder_level=0)
    balance=InventoryBalance.objects.create(item=item,store=store,quantity_in_stock=5,weighted_average_cost=20)
    batch=InventoryBatch.objects.create(item=item,store=store,quantity=5,remaining_quantity=5,unit_cost=20,batch_number="LOT-001")
    sale=Sale.objects.create(store=store,customer=Customer.objects.create(name="Lot customer"))
    SaleItem.objects.create(sale=sale,item=item,quantity=1,unit_price=100)
    with pytest.raises(ValidationError,match="FEFO"):
        sale.complete_sale()
    balance.refresh_from_db();batch.refresh_from_db()
    assert balance.quantity_in_stock==5 and batch.remaining_quantity==5
    assert not StockLedger.objects.filter(reference_id=sale.pk).exists()
