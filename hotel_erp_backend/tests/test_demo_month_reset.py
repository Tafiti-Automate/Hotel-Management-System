from io import StringIO
import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone
from apps.organization.models import Hotel
from apps.departments.models import Branch, Department
from apps.employees.models import Employee, AttendanceRecord
from apps.hospitality.models import Room, Reservation, POSCheck
from apps.procurement.models import GoodsReceiptNote
from apps.sales.models import Sale
from apps.vendors.models import Supplier

@pytest.mark.django_db(transaction=True)
def test_demo_month_reset_preserves_accounts_and_generates_linked_records():
    users=get_user_model().objects
    admin=users.create_superuser(username="demo-root",employee_code="DEMOROOT",password="Demo-test-password-1")
    hotel=Hotel.objects.create(name="Preserve Hotel")
    branch=Branch.objects.create(hotel=hotel,name="Old property",branch_code="OLD")
    department=Department.objects.create(name="Operations")
    for i in range(3):
        user=users.create_user(username=f"demo-employee-{i}",employee_code=f"DEMOEMP{i}",password="Demo-test-password-1")
        Employee.objects.create(user=user,branch=branch,department=department,designation="Operations")
    snapshot=dict(users.values_list("pk","password"))
    out=StringIO()
    call_command("reset_demo_month",days=21,stdout=out)
    assert Hotel.objects.get().pk==hotel.pk
    assert "Dry run" in out.getvalue()
    with pytest.raises(CommandError):
        call_command("reset_demo_month",execute=True,confirm="RESET-DEMO-MONTH",target_hotel="Wrong")
    opts=dict(execute=True,confirm="RESET-DEMO-MONTH",target_hotel="Preserve Hotel",days=21,once_key="demo-test",allow_non_production=True,accept_permanent_data_loss=True,verbosity=0)
    call_command("reset_demo_month",**opts)
    assert dict(users.values_list("pk","password"))==snapshot
    assert Hotel.objects.get().name=="Preserve Hotel"
    assert Sale.objects.count()==28
    assert Room.objects.count()==24
    assert Reservation.objects.count()==36
    assert POSCheck.objects.count()==4
    assert AttendanceRecord.objects.exists()
    assert not GoodsReceiptNote.objects.filter(received_date__gt=timezone.localdate()).exists()
    assert not Supplier.objects.exclude(email__endswith="@example.invalid").exists()
    count=Sale.objects.count()
    call_command("reset_demo_month",**opts)
    assert Sale.objects.count()==count
