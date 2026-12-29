"""Seed two *synthetic* linked Cost Controller accounts for loopback browser CI."""
import os
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from apps.departments.models import Branch, Department
from apps.employees.models import Employee

if os.environ.get("AXIS_DISPOSABLE_BROWSER_CI") != "1" or settings.SETTINGS_MODULE != "core.settings.browser_ci":
    raise RuntimeError("Refusing fixture seed outside disposable browser CI")

password = os.environ["AXIS_BROWSER_CI_PASSWORD"]
call_command("setup_hotel_roles", verbosity=0)
branch_by_sector = {
    sector: Branch.objects.create(id=branch_id, name=f"Synthetic {'Hotel' if sector == 'hospitality' else 'Market'}")
    for branch_id, sector in settings.AXIS_COMBINED_BRANCH_SECTORS.items()
}
department = Department.objects.create(name="Synthetic Cost Control")
for sector, username in (("hospitality", "qa-hotel-controller"), ("retail", "qa-retail-controller")):
    user = get_user_model().objects.create_user(
        username=username, employee_code=f"QA-{sector}", password=password,
        first_name="Synthetic", last_name="Controller",
    )
    user.groups.add(Group.objects.get(name="Cost Controller"))
    Employee.objects.create(user=user, branch=branch_by_sector[sector],
                            department=department, designation="Cost Controller")
call_command("manager_workspace_link", hotel="qa-hotel-controller",
             retail="qa-retail-controller", confirm_same_person=True)

# Synthetic procurement role and two real scoped purchase requests.
# The already-migrated disposable database is the only write target.
from datetime import timedelta
from decimal import Decimal
from django.utils import timezone
from apps.inventory.models import Category, Item, StoreLocation, SupplierItemPrice, UnitOfMeasure
from apps.procurement.models import PurchaseRequisition, RequisitionItem
from apps.vendors.models import Supplier
from core.constants.choices import PRStatus, ProcurementSource, RequisitionType

buyer_user = get_user_model().objects.create_user(
    username="qa-hotel-procurement", employee_code="QA-BUYER", password=password,
    first_name="Synthetic", last_name="Buyer",
)
buyer_user.groups.add(Group.objects.get(name="Procurement Manager"))
buyer = Employee.objects.create(user=buyer_user, branch=branch_by_sector["hospitality"],
                                department=department, designation="Procurement Manager", is_active=True)
store = StoreLocation.objects.create(branch=buyer.branch, name="Synthetic Purchasing Store", is_active=True)
unit = UnitOfMeasure.objects.create(name="Synthetic procurement unit", abbreviation="qa-unit")
category = Category.objects.create(name="Synthetic procurement category")
article = Item.objects.create(category=category, name="Synthetic procurement article",
                              sku="QA-PR-ARTICLE", unit="qa-unit", base_unit=unit, reorder_level=Decimal("2"))
supplier = Supplier.objects.create(name="Synthetic procurement supplier",
                                   email="supplier@example.invalid", phone="000",
                                   address="Fictional address", tin_number="QA-SUPPLIER")
price = SupplierItemPrice.objects.create(supplier=supplier, item=article, unit=unit,
                                         unit_price=Decimal("2500"), quotation_valid_until=timezone.localdate()+timedelta(days=30))
for suffix, allocated in (("READY", True), ("REVIEW", False)):
    req = PurchaseRequisition.objects.create(
        requisition_number="QA-PR-"+suffix, branch=buyer.branch, department=department, requester=buyer,
        request_type=RequisitionType.HOTEL_PURCHASE, procurement_source=ProcurementSource.STORE_PURCHASE,
        status=PRStatus.APPROVED, reason="Fictional procurement UX acceptance "+suffix,
        submitted_at=timezone.now()-timedelta(days=2), approved_at=timezone.now()-timedelta(days=1),
    )
    kwargs = dict(procurement_supplier_price=price, procurement_supplier=supplier,
                  procurement_quantity=Decimal("8"), procurement_unit=unit,
                  procurement_unit_cost=Decimal("2500"),
                  procurement_allocated_at=timezone.now(), procurement_allocated_by=buyer_user) if allocated else {}
    RequisitionItem.objects.create(requisition=req, item=article, unit=unit, quantity=Decimal("8"),
                                  approved_quantity=Decimal("8"), estimated_unit_cost=Decimal("2500"),
                                  destination_store=store, **kwargs)

# Historical purchase commitments for the intelligence browser exercise. The
# article and supplier above are synthetic and only exist in disposable CI.
from apps.procurement.models import PurchaseOrder, PurchaseOrderItem
from core.constants.choices import POStatus

for suffix, days, cost in (("OLD", 14, "1000"), ("RECENT", 5, "2000")):
    history_request = PurchaseRequisition.objects.create(
        requisition_number="QA-INTEL-"+suffix, branch=buyer.branch,
        department=department, requester=buyer, request_type=RequisitionType.HOTEL_PURCHASE,
        procurement_source=ProcurementSource.STORE_PURCHASE,
        status=PRStatus.APPROVED, reason="Fictional historical purchasing commitment",
        currency="UGX", submitted_at=timezone.now()-timedelta(days=days+2),
        approved_at=timezone.now()-timedelta(days=days+1),
    )
    history_line = RequisitionItem.objects.create(
        requisition=history_request, item=article, unit=unit, quantity=Decimal("8"),
        approved_quantity=Decimal("8"), destination_store=store, estimated_unit_cost=Decimal(cost),
    )
    order = PurchaseOrder.objects.create(
        requisition=history_request, supplier=supplier, ordered_by=buyer, store=store,
        expected_date=timezone.localdate()-timedelta(days=days-2),
    )
    PurchaseOrderItem.objects.create(
        purchase_order=order, requisition_item=history_line, item=article, unit=unit,
        quantity=Decimal("8"), unit_cost=Decimal(cost), destination_store=store,
    )
    # Match historical issued evidence from the synthetic supplier-report test.
    PurchaseOrder.objects.filter(pk=order.pk).update(status=POStatus.ISSUED, sent_at=timezone.now()-timedelta(days=days))
    PurchaseRequisition.objects.filter(pk=history_request.pk).update(status=PRStatus.ORDERED)

# Disposable inventory UX acceptance: scoped store balances, two expiry records,
# and an unsubmitted blind count. No production data or stock posting is used.
from apps.inventory.models import InventoryBalance, InventoryBatch, StockCount, StockCountItem, StoreKeeperAssignment
from core.constants.choices import StockCountStatus

keeper_user = get_user_model().objects.create_user(
    username="qa-hotel-storekeeper", employee_code="QA-STOCK-KEEPER", password=password,
    first_name="Synthetic", last_name="Keeper",
)
keeper_user.groups.add(Group.objects.get(name="Store Keeper"))
keeper = Employee.objects.create(user=keeper_user, branch=buyer.branch, department=department,
                                 designation="Store Keeper", is_active=True)
StoreKeeperAssignment.objects.create(employee=keeper, store=store, is_active=True)
controller = Employee.objects.get(user__username="qa-hotel-controller")
InventoryBalance.objects.create(item=article, store=store, quantity_in_stock=Decimal("20"),
                                quantity_reserved=Decimal("4"), quantity_quarantined=Decimal("2"),
                                weighted_average_cost=Decimal("1000"), reorder_level=Decimal("5"))
InventoryBatch.objects.create(item=article, store=store, quantity=Decimal("18"),
                              remaining_quantity=Decimal("18"), unit_cost=Decimal("1000"),
                              expiry_date=timezone.localdate()+timedelta(days=10), batch_number="QA-EXPIRING")
InventoryBatch.objects.create(item=article, store=store, quantity=Decimal("2"),
                              remaining_quantity=Decimal("2"), unit_cost=Decimal("1000"),
                              expiry_date=timezone.localdate()-timedelta(days=1), batch_number="QA-EXPIRED")
count = StockCount.objects.create(store=store, conducted_by=controller, created_by=controller.user,
                                   count_no="QA-STOCK-COUNT", status=StockCountStatus.DRAFT,
                                   note="Synthetic blind count acceptance")
StockCountItem.objects.create(stock_count=count, item=article, system_quantity=Decimal("20"),
                              physical_quantity=None, unit_cost_snapshot=Decimal("1000"))

# Synthetic Chef and F&B onboarding: two hotel outlets, one assigned. No
# payment, stock movement or provider operation occurs in these fixtures.
from apps.hospitality.models import POSCheck, POSOrderLine, KitchenOrderTicket, KitchenOrderTicketLine, POSTable
from apps.materials_control.models import OutletAssignment, Recipe
restaurant = StoreLocation.objects.create(branch=buyer.branch, name="Synthetic QA Restaurant", is_active=True)
other_restaurant = StoreLocation.objects.create(branch=buyer.branch, name="Synthetic Unassigned Restaurant", is_active=True)
def role_person(role, username, code, outlets):
    user = get_user_model().objects.create_user(
        username=username, employee_code=code, password=password, first_name="Synthetic", last_name=role,
    )
    user.groups.add(Group.objects.get(name=role))
    person = Employee.objects.create(user=user, branch=buyer.branch, department=department, designation=role, is_active=True)
    for outlet in outlets:
        OutletAssignment.objects.create(employee=person, outlet=outlet, is_active=True)
    return person

chef = role_person("Chef", "qa-hotel-chef", "QA-CHEF", [restaurant])
fb_manager = role_person("F&B Manager", "qa-hotel-fb", "QA-FB", [restaurant])
waiter = role_person("Waiter", "qa-hotel-waiter", "QA-WAITER", [restaurant, other_restaurant])
role_person("Cashier", "qa-hotel-fb-cashier", "QA-FB-CASHIER", [restaurant])
role_person("Bar Supervisor", "qa-hotel-fb-supervisor", "QA-FB-SUPERVISOR", [restaurant])
for suffix, outlet in (("ASSIGNED",restaurant),("UNASSIGNED",other_restaurant)):
    table = POSTable.objects.create(branch=buyer.branch, outlet=outlet, code="QA-"+suffix, name="QA table "+suffix, seats=4)
    recipe = Recipe.objects.create(name="QA meal "+suffix, outlet=outlet, yield_quantity=1, target_food_cost_percent=30, selling_price=4500)
    check = POSCheck.objects.create(branch=buyer.branch, outlet=outlet, table=table, reference="QA-CHECK-"+suffix, opened_by=waiter)
    ticket = KitchenOrderTicket.objects.create(branch=buyer.branch, outlet=outlet, pos_check=check,
        ticket_number="QA-KOT-"+suffix, sequence=1, sent_by=waiter)
    line = POSOrderLine.objects.create(pos_check=check, recipe=recipe, client_reference="QA-LINE-"+suffix,
        item_name_snapshot="QA meal "+suffix, quantity=1, unit_price_snapshot=4500, line_total=4500,
        entered_by=waiter, kitchen_ticket=ticket, order_note="Synthetic no onions")
    KitchenOrderTicketLine.objects.create(ticket=ticket,pos_order_line=line,item_name_snapshot=line.item_name_snapshot,
        quantity=line.quantity,order_note=line.order_note)

# Real F&B catalogue/floor test uses an additional menu record and an available
# table, solely in the disposable browser database.
from apps.hospitality.models import POSMenuProfile
photo_recipe=Recipe.objects.create(name="QA catalogue grilled chicken",outlet=restaurant,yield_quantity=1,
                                  target_food_cost_percent=30,selling_price=12500,status=Recipe.STATUS_PUBLISHED)
POSMenuProfile.objects.create(recipe=photo_recipe,category="Mains")
POSTable.objects.create(branch=buyer.branch,outlet=restaurant,code="QA-AVAILABLE",name="Available test table",seats=2)
# An occupied fictional room permits exercising the real room-service popup.
from datetime import timedelta
from django.utils import timezone
from apps.customers.models import Customer
from apps.hospitality.models import RoomType, Room, Reservation, PropertyGuest, GuestFolio
rs_type = RoomType.objects.create(branch=buyer.branch, code="QA-RS", name="Synthetic room service type")
rs_room = Room.objects.create(branch=buyer.branch, room_type=rs_type, number="QA-RS-01",
                              status=Room.STATUS_OCCUPIED, housekeeping_status="inspected")
rs_guest = Customer.objects.create(name="Synthetic QA room guest")
PropertyGuest.objects.create(branch=buyer.branch, customer=rs_guest, registered_by=fb_manager)
rs_stay = Reservation.objects.create(branch=buyer.branch, customer=rs_guest, room=rs_room,
                                     reference="QA-ROOM-SERVICE-STAY", arrival_date=timezone.localdate(),
                                     departure_date=timezone.localdate()+timedelta(days=2),
                                     status=Reservation.STATUS_CHECKED_IN)
GuestFolio.objects.create(branch=buyer.branch, reservation=rs_stay, opened_by=fb_manager)


# Retail till closing and manager review: a five-day-old open synthetic till.
# The cash pilot stays disabled for this browser fixture, so no real checkout
# or stock/accounting transaction can occur.
from apps.sales.models import RetailTill
market = StoreLocation.objects.create(branch=branch_by_sector["retail"],name="Synthetic till sales floor",is_active=True)
def retail_till_person(role, username, code):
    user=get_user_model().objects.create_user(username=username,employee_code=code,password=password,
        first_name="Synthetic",last_name=role)
    user.groups.add(Group.objects.get(name=role))
    return Employee.objects.create(user=user,branch=branch_by_sector["retail"],department=department,designation=role,is_active=True)
till_cashier=retail_till_person("Cashier","qa-retail-till-cashier","QA-TILL-CASHIER")
till_manager=retail_till_person("General Manager","qa-retail-till-manager","QA-TILL-MANAGER")
OutletAssignment.objects.create(employee=till_cashier,outlet=market,is_active=True)
RetailTill.objects.create(store=market,cashier=till_cashier,business_date=timezone.localdate()-timedelta(days=5),opening_float=Decimal("2000000"))

# Same stock pool, loose selling unit and six-pack offer. Three available loose
# items must not enable the six-pack. No payment or stock posting is performed.
from apps.inventory.models import ItemUnitPrice, RetailOffer, RetailBarcode, RetailPrice
controller_user=get_user_model().objects.get(username="qa-retail-controller")
qa_piece=UnitOfMeasure.objects.create(name="QA checkout piece",abbreviation="QA-PCS")
qa_pack=UnitOfMeasure.objects.create(name="QA checkout six-pack",abbreviation="QA-SIX")
qa_item=Item.objects.create(category=category,name="QA checkout packaged merchandise",sku="QA-PACK",
    base_unit=qa_piece,unit="QA-PCS",business_type="resale_revenue",reorder_level=0)
ItemUnitPrice.objects.create(item=qa_item,unit=qa_pack,conversion_factor=6)
InventoryBalance.objects.create(item=qa_item,store=market,quantity_in_stock=6,quantity_reserved=2,
    quantity_quarantined=1,weighted_average_cost=100)
for qa_unit,factor,barcode in [(qa_piece,1,"0000611"),(qa_pack,6,"0000612")]:
    offer=RetailOffer.objects.create(store=market,item=qa_item,unit=qa_unit,conversion_factor=factor,created_by=controller_user)
    RetailBarcode.objects.create(store=market,offer=offer,code=barcode)
    RetailPrice.objects.create(offer=offer,effective_date=timezone.localdate(),retail_price=100*factor,
        tax_category="standard",tax_rate=18,evidence="Fictional checkout validation",created_by=controller_user)

# Fractional weighed offer with less than one kilogram available.
qa_kg=UnitOfMeasure.objects.create(name="QA checkout kilogram",abbreviation="QA-KG")
qa_weighted=Item.objects.create(category=category,name="QA checkout measured produce",sku="QA-WEIGH",
    base_unit=qa_kg,unit="QA-KG",business_type="resale_revenue",reorder_level=0)
InventoryBalance.objects.create(item=qa_weighted,store=market,quantity_in_stock=Decimal("0.375"),
    weighted_average_cost=Decimal("50"))
qa_weight_offer=RetailOffer.objects.create(store=market,item=qa_weighted,unit=qa_kg,
    weighted=True,conversion_factor=1,created_by=controller_user)
RetailBarcode.objects.create(store=market,offer=qa_weight_offer,code="0000613")
RetailPrice.objects.create(offer=qa_weight_offer,effective_date=timezone.localdate(),retail_price=100,
    tax_category="standard",tax_rate=18,evidence="Fictional weighed checkout validation",created_by=controller_user)
