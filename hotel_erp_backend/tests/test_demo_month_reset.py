from io import StringIO
import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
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
        user.groups.add(Group.objects.get_or_create(name=("Cost Controller","Financial Manager","General Manager")[i])[0])
    for i,role in enumerate(("Procurement Manager","Receiving Clerk","Store Keeper","Department Supervisor","Department Head","Accounts Payable Clerk")):
        user=users.create_user(username=f"role-demo-{i}",employee_code=f"ROLEDEMO{i}",password="Demo-test-password-1")
        user.groups.add(Group.objects.get_or_create(name=role)[0])
        Employee.objects.create(user=user,branch=branch,department=department,designation=role)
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

    from apps.finance.ledger_models import LedgerJournal
    from apps.finance.ledger_service import posted_statements
    from apps.audit_logs.models import AuditLog
    from datetime import date
    call_command("enrich_demo_month",verbosity=0)
    assert not LedgerJournal.objects.exists()
    call_command("enrich_demo_month",execute=True,confirm="ENRICH-SYNTHETIC-DEMO",target_hotel="Preserve Hotel",verbosity=0)
    assert Sale.objects.count()==28+21*12
    assert LedgerJournal.objects.filter(status="posted",is_opening=True).count()==1
    marker=AuditLog.objects.get(action="demo_month_seeded")
    actor=users.get(username="demo-employee-0")
    results=posted_statements(actor=actor,branch_id=Branch.objects.get().pk,start=date.fromisoformat(marker.metadata["start"]),end=date.fromisoformat(marker.metadata["end"]))
    assert results["balance_sheet"]["difference"]==0
    assert results["cash_flow_direct"]["difference"]==0
    assert results["profit_and_loss"]["groups"]
    count=Sale.objects.count()
    call_command("enrich_demo_month",execute=True,confirm="ENRICH-SYNTHETIC-DEMO",target_hotel="Preserve Hotel",verbosity=0)
    assert Sale.objects.count()==count

    from apps.procurement.models import PurchaseOrder,SupplierReturnRequest
    from apps.procurement.views import scope_purchase_orders_for_user,scope_grn_evidence_for_user
    clerk=users.get(username="role-demo-1")
    old_count=PurchaseOrder.objects.count()
    journal_count=LedgerJournal.objects.count()
    call_command("populate_role_demo",verbosity=0)
    assert PurchaseOrder.objects.count()==old_count
    call_command("populate_role_demo",execute=True,confirm="POPULATE-SYNTHETIC-ROLES",target_hotel="Preserve Hotel",verbosity=0)
    assert PurchaseOrder.objects.count()==old_count+19
    assert scope_purchase_orders_for_user(PurchaseOrder.objects.all(),clerk).exists()
    assert scope_grn_evidence_for_user(GoodsReceiptNote.objects.all(),clerk,branch_path="purchase_order__requisition__branch",receiving_owner_path="received_by").count()>=15
    assert SupplierReturnRequest.objects.filter(reported_by=clerk.employee_profile).count()==3
    assert LedgerJournal.objects.count()==journal_count
    assert dict(users.values_list("pk","password"))==snapshot
    call_command("populate_role_demo",execute=True,confirm="POPULATE-SYNTHETIC-ROLES",target_hotel="Preserve Hotel",verbosity=0)
    assert PurchaseOrder.objects.count()==old_count+19
