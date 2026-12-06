import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import CommandError
from apps.organization.models import Hotel
from apps.departments.models import Branch,Department
from apps.employees.models import Employee
from apps.customers.models import Customer
from apps.inventory.models import StoreLocation
from apps.materials_control.models import OutletAssignment

@pytest.mark.django_db(transaction=True)
def test_clear_hotel_operations_preserves_access_without_demo_seed():
    U=get_user_model()
    root=U.objects.create_superuser(username="clear-root",employee_code="CLEAR1",password="Test-password-123")
    user=U.objects.create_user(username="clear-waiter",employee_code="CLEAR2",password="Test-password-123")
    user.groups.add(Group.objects.get_or_create(name="Waiter")[0])
    hotel=Hotel.objects.create(name="Demo Hotel")
    branch=Branch.objects.create(hotel=hotel,name="Main Property",branch_code="MAIN")
    dept=Department.objects.create(name="Restaurant")
    employee=Employee.objects.create(user=user,department=dept,branch=branch,designation="Waiter")
    store=StoreLocation.objects.create(branch=branch,name="Restaurant")
    OutletAssignment.objects.create(employee=employee,outlet=store,is_primary=True)
    Customer.objects.create(name="Old guest")
    snapshot=dict(U.objects.values_list("pk","password"))
    call_command("clear_hotel_operations")
    assert Customer.objects.exists()
    with pytest.raises(CommandError):
        call_command("clear_hotel_operations",execute=True,target_hotel="Demo Hotel",confirm="CLEAR-HOTEL-OPERATIONS")
    call_command("clear_hotel_operations",execute=True,target_hotel="Demo Hotel",confirm="CLEAR-HOTEL-OPERATIONS",accept_permanent_data_loss=True)
    assert dict(U.objects.values_list("pk","password"))==snapshot
    assert Hotel.objects.get().name=="Demo Hotel"
    assert not Customer.objects.exists()
    assert OutletAssignment.objects.filter(employee_id=employee.pk,outlet_id=store.pk,is_primary=True).exists()
    assert U.objects.get(pk=user.pk).groups.filter(name="Waiter").exists()
