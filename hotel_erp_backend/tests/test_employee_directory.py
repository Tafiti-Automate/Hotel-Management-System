import pytest
from django.utils import timezone
from datetime import timedelta
from apps.accounts.models import EmployeeAccessRequest
from apps.employees.models import Employee
from django.contrib.auth import get_user_model
from .test_employee_access_boundaries import hr_security

@pytest.mark.django_db
def test_employee_directory_profile_scope_filters_and_readiness(hr_security):
    c=hr_security;hr=c["hr_client"];it=c["admin_client"]
    root="/api/v1/employees/"
    assert c["remote_client"].get(root+"directory/").status_code==403
    request=hr.get(root+"directory/")
    assert request.status_code==200,request.data
    assert request.data["summary"][0]["total"]==3
    assert {x["id"] for x in request.data["employees"]}=={str(c["manager_employee"].pk),str(c["local_employee"].pk),str(c["finance_employee"].pk)}
    assert it.get(root+"directory/").data["summary"][0]["total"]==4
    assert hr.get(root+"directory/",{"property":str(c["outsider"].pk)}).data["summary"][0]["total"]==0
    assert hr.get(root+"directory/",{"search":"local Employee"}).data["summary"][0]["total"]==1
    assert hr.get(root+str(c["remote_employee"].pk)+"/profile/").status_code==404
    assert c["remote_client"].get(root+str(c["remote_employee"].pk)+"/profile/").status_code==403
    user=c["local"];user.must_change_password=True;user.temporary_password_expires_at=timezone.now()+timedelta(hours=1);user.save()
    assert hr.get(root+"directory/",{"access":"password_setup_pending"}).data["summary"][0]["total"]==1
    user.temporary_password_expires_at=timezone.now()-timedelta(seconds=1);user.save()
    assert hr.get(root+"directory/",{"access":"temporary_password_expired"}).data["summary"][0]["total"]==1
    user.is_active=False;user.save()
    EmployeeAccessRequest.objects.create(employee=c["local_employee"],property=c["sibling"],department=c["dept"],requested_role="Waiter",reason="Needs restaurant access",requested_by=c["manager"])
    assert hr.get(root+"directory/",{"access":"requested"}).data["summary"][0]["total"]==1
    profile=hr.get(root+str(c["local_employee"].pk)+"/profile/")
    assert profile.status_code==200,profile.data
    assert profile.data["employee"][0]["access_state"]=="requested"
    assert profile.data["employee"][0]["username"]==""
    assert profile.data["access_history"][0]["requested_role"]=="Waiter"
    assert "password" not in profile.data["employee"][0]
    assert it.get(root+str(c["local_employee"].pk)+"/profile/").data["employee"][0]["username"]==user.username
    c["local_employee"].is_active=False;c["local_employee"].save()
    assert hr.get(root+"directory/",{"employment":"inactive","access":"employment_inactive"}).data["summary"][0]["total"]==1

@pytest.mark.django_db
def test_directory_server_pagination(hr_security):
    c=hr_security
    for i in range(28):
        user=get_user_model().objects.create_user(username=f"directory-{i}",employee_code=f"DIR-{i}",is_active=False)
        Employee.objects.create(user=user,branch=c["home"],department=c["dept"],designation="Grounds")
    url="/api/v1/employees/directory/"
    first=c["hr_client"].get(url,{"search":"Grounds"})
    second=c["hr_client"].get(url,{"search":"Grounds","page":2})
    assert first.status_code==200 and second.status_code==200
    assert first.data["summary"][0]["total"]==28 and len(first.data["employees"])==25 and len(second.data["employees"])==3
    assert not ({e["id"] for e in first.data["employees"]}&{e["id"] for e in second.data["employees"]})
