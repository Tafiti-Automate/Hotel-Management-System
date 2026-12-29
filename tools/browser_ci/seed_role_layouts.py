"""Populate only the existing disposable browser CI database for layout QA."""
import os
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.utils import timezone
from apps.accounts.management.commands.provision_hotel_staff import ROLES
from apps.departments.models import Branch, Department
from apps.employees.models import Employee
from apps.inventory.models import StoreLocation, StoreKeeperAssignment
from apps.materials_control.models import OutletAssignment
from apps.hospitality.models import Room, RoomType, HousekeepingTask, MaintenanceWorkOrder, LaundryBatch

if os.environ.get("AXIS_DISPOSABLE_BROWSER_CI") != "1" or settings.SETTINGS_MODULE != "core.settings.browser_ci":
    raise RuntimeError("Layout fixtures require the disposable browser database")

password = os.environ["AXIS_BROWSER_CI_PASSWORD"]
branches = {sector: Branch.objects.get(pk=branch_id) for branch_id, sector in settings.AXIS_COMBINED_BRANCH_SECTORS.items()}
department = Department.objects.get(name="Synthetic Cost Control")
hotel = branches["hospitality"]
market = branches["retail"]
restaurant = StoreLocation.objects.get(branch=hotel, name="Synthetic QA Restaurant")
store = StoreLocation.objects.get(branch=hotel, name="Synthetic Purchasing Store")
floor = StoreLocation.objects.get(branch=market, name="Synthetic till sales floor")
staff = {}

for i, (key, (role, _department)) in enumerate({**ROLES, "admin": ("System Administrator", "IT")}.items()):
    user = get_user_model().objects.create_user(
        username=f"qa-layout-{key}", employee_code=f"QA-L-{i:02}",
        password=password, first_name="Synthetic", last_name=role,
    )
    user.groups.add(Group.objects.get(name=role))
    emp = Employee.objects.create(user=user, branch=hotel, department=department, designation=role, is_active=True)
    staff[key] = emp
    if key in ("fbmanager", "waiter", "bartender", "barsupervisor", "cashier", "chef"):
        OutletAssignment.objects.create(employee=emp, outlet=restaurant, is_active=True)
    if key == "storekeeper":
        StoreKeeperAssignment.objects.create(employee=emp, store=store, is_active=True)

for i, (key, role) in enumerate({"retailcashier": "Cashier", "retailmanager": "General Manager", "retailcost": "Cost Controller", "retailstores": "Store Keeper", "retailfinance": "Financial Manager", "retailreceiving": "Receiving Clerk", "retailprocurement": "Procurement Manager"}.items()):
    user = get_user_model().objects.create_user(
        username=f"qa-layout-{key}", employee_code=f"QA-R-{i:02}",
        password=password, first_name="Synthetic", last_name=role,
    )
    user.groups.add(Group.objects.get(name=role))
    emp = Employee.objects.create(user=user, branch=market, department=department, designation=role, is_active=True)
    if key == "retailcashier":
        OutletAssignment.objects.create(employee=emp, outlet=floor, is_active=True)
    if key == "retailstores":
        StoreKeeperAssignment.objects.create(employee=emp, store=floor, is_active=True)

# Meaningful housekeeping and supporting-department queues. These records are
# fictional and only used for read-only navigation/confirmation cancellation.
rt = RoomType.objects.create(branch=hotel, code="QA-LAYOUT", name="Synthetic standard room", capacity=2)
for n, condition in ((201, "dirty"), (202, "dirty"), (203, "inspected"), (204, "inspected")):
    room = Room.objects.create(branch=hotel, room_type=rt, number=str(n), floor="2", housekeeping_status=condition)
    if n in (201, 202):
        HousekeepingTask.objects.create(
            room=room, kind="turnover", priority="normal", status="awaiting_inspection" if n == 201 else "assigned",
            assigned_to=staff["housekeeper"], created_by=staff["housekeeping"].user, history=[],
        )
MaintenanceWorkOrder.objects.create(branch=hotel, created_by=staff["engineering"].user,
    status="reported", location="Synthetic east corridor", category="plumbing",
    description="Synthetic tap inspection", priority="normal", due_date=timezone.localdate())
LaundryBatch.objects.create(branch=hotel, created_by=staff["laundry"].user,
    status="received", linen_type="Synthetic bed linen", source="Room 201", quantity=12)
print("Synthetic role visual fixtures created")

# Front Office lifecycle fixture: an approved rate and a legacy checked-in
# reservation awaiting Finance agreement, strictly confined to disposable QA.
from datetime import timedelta
from apps.customers.models import Customer
from apps.hospitality.models import RoomRatePlan, Reservation, PropertyGuest, GuestFolio
today = timezone.localdate()
RoomRatePlan.objects.create(room_type=rt, name="QA Approved room rate", gross="118000.00",
    tax_rate="18.00", valid_from=today-timedelta(days=5), valid_to=today+timedelta(days=30),
    created_by=staff["finance"])
pending_room = Room.objects.create(branch=hotel, room_type=rt, number="QA-PENDING", floor="2",
    status=Room.STATUS_OCCUPIED, housekeeping_status="inspected")
pending_guest = Customer.objects.create(name="QA Pending rate guest")
PropertyGuest.objects.create(branch=hotel, customer=pending_guest, registered_by=staff["frontoffice"])
pending_stay = Reservation.objects.create(branch=hotel, room=pending_room, customer=pending_guest,
    reference="QA-PENDING-RATE", arrival_date=today, departure_date=today+timedelta(days=1),
    status=Reservation.STATUS_CHECKED_IN, checked_in_at=timezone.now(), checked_in_by=staff["frontoffice"])
GuestFolio.objects.create(branch=hotel, reservation=pending_stay, opened_by=staff["frontoffice"])
