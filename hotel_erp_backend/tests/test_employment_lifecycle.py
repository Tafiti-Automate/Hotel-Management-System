import pytest
from datetime import timedelta
from django.utils import timezone
from rest_framework.authtoken.models import Token
from apps.employees.models import EmploymentEvent,PayrollProfile
from apps.accounts.models import EmployeeAccessRequest
from apps.inventory.models import StoreLocation,StoreKeeperAssignment
from apps.materials_control.models import OutletAssignment
from apps.hospitality.models import CashierSession
from .test_employee_access_boundaries import hr_security

def payload(action,expected=None,**kw):
    return {"action":action,"effective_date":timezone.localdate().isoformat(),"reason":"Documented employment decision","expected_event":expected,**kw}

@pytest.mark.django_db
def test_employment_transfer_separation_and_rehire(hr_security):
    c=hr_security;e=c["local_employee"];user=c["local"];hr=c["hr_client"]
    root="/api/v1/employees/"+str(e.pk)+"/";url=root+"employment-transition/"
    outlet=StoreLocation.objects.create(branch=c["sibling"],name="Lifecycle bar")
    assignment=OutletAssignment.objects.create(employee=e,outlet=outlet,is_primary=True)
    store=StoreKeeperAssignment.objects.create(employee=e,store=outlet)
    token=Token.objects.create(user=user)
    assert hr.patch(root,{"branch":str(c["home"].pk)},format="json").status_code==400
    assert hr.delete(root).status_code==400
    assert hr.post(url,payload("transfer",property=str(c["outsider"].pk),department=str(c["dept"].pk),designation="Waiter"),format="json").status_code==403
    assert hr.post(url,payload("resignation",effective_date=(timezone.localdate()+timedelta(days=1)).isoformat()),format="json").status_code==400
    assert c["remote_client"].post(url,payload("resignation"),format="json").status_code in (403,404)
    r=hr.post(url,payload("transfer",property=str(c["home"].pk),department=str(c["dept"].pk),designation="Waiter"),format="json")
    assert r.status_code==200,r.data
    e.refresh_from_db();user.refresh_from_db();assignment.refresh_from_db();store.refresh_from_db()
    assert e.branch==c["home"] and e.is_active and e.designation=="Waiter"
    assert not user.is_active and not user.has_usable_password() and not user.groups.exists()
    assert not assignment.is_active and not store.is_active and not Token.objects.filter(pk=token.pk).exists()
    assert hr.post(url,payload("resignation"),format="json").status_code==400
    request=EmployeeAccessRequest.objects.create(employee=e,property=e.branch,department=e.department,requested_role="Waiter",reason="Requires operational access",requested_by=c["manager"])
    separated=hr.post(url,payload("resignation",r.data["id"]),format="json")
    assert separated.status_code==200,separated.data
    e.refresh_from_db();request.refresh_from_db();assert not e.is_active and request.status=="cancelled"
    rehired=hr.post(url,payload("rehire",separated.data["id"]),format="json")
    assert rehired.status_code==200,rehired.data
    e.refresh_from_db();user.refresh_from_db()
    assert e.is_active and not user.is_active and not user.has_usable_password()
    assert EmploymentEvent.objects.filter(employee=e).count()==3
    assert len(hr.get(root+"profile/").data["employment_history"])==3

@pytest.mark.django_db
def test_clearance_blocks_separation_but_not_urgent_login_suspension(hr_security):
    c=hr_security;e=c["local_employee"];user=c["local"];hr=c["hr_client"]
    url="/api/v1/employees/"+str(e.pk)+"/employment-transition/"
    outlet=StoreLocation.objects.create(branch=c["sibling"],name="Lifecycle till")
    session=CashierSession.objects.create(branch=c["sibling"],outlet=outlet,cashier=e,opened_at=timezone.now(),opening_float=1000)
    assert hr.post(url,payload("termination"),format="json").status_code==400
    session.status="closed";session.save(update_fields=["status"])
    PayrollProfile.objects.create(employee=e,basic_salary=500000)
    assert hr.post(url,payload("retirement"),format="json").status_code==400
    session.status="open";session.save(update_fields=["status"])
    r=hr.post(url,payload("suspend_access"),format="json")
    assert r.status_code==200,r.data
    e.refresh_from_db();user.refresh_from_db();session.refresh_from_db()
    assert e.is_active and not user.is_active and not user.has_usable_password()
    assert session.status=="open" and PayrollProfile.objects.get(employee=e).is_active
    assert hr.post("/api/v1/employees/"+str(c["finance_employee"].pk)+"/employment-transition/",payload("termination"),format="json").status_code==403
