import pytest
from django.contrib.auth.models import Group
from apps.accounts.models import EmployeeAccessRequest
from apps.inventory.models import StoreLocation
from apps.materials_control.models import OutletAssignment
from rest_framework.authtoken.models import Token
from .test_employee_access_boundaries import hr_security

@pytest.mark.django_db
def test_hr_request_independent_review_and_secure_fulfillment(hr_security):
    c=hr_security
    hr=c["hr_client"];it=c["admin_client"];employee=c["local_employee"];user=c["local"]
    user.is_active=False;user.set_unusable_password();user.save()
    outlet=StoreLocation.objects.create(branch=c["sibling"],name="Restaurant")
    root="/api/v1/employee-access-requests/"
    payload={"employee":str(employee.pk),"requested_role":"Waiter","reason":"Requires restaurant order access"}
    assert it.post(root,payload,format="json").status_code==403
    assert hr.post(root,dict(payload,employee=str(c["remote_employee"].pk)),format="json").status_code==404
    assert hr.post(root,dict(payload,requested_role="System Administrator"),format="json").status_code==400
    created=hr.post(root,payload,format="json")
    assert created.status_code==201,created.data
    url=root+created.data["id"]+"/"
    assert hr.post(root,payload,format="json").status_code==400
    assert hr.post(url+"review/",{"decision":"approved","note":"Invalid HR self approval"},format="json").status_code==403
    assert c["remote_client"].get(root).status_code==403
    account="/api/v1/users/"+str(user.pk)+"/"
    data={"role":Group.objects.get(name="Waiter").pk,"is_active":True,"password":"Unique-initial-password-581","outlet_ids":[str(outlet.pk)],"primary_outlet_id":str(outlet.pk)}
    assert it.patch(account,data,format="json").status_code==400
    assert it.post(url+"fulfill/",{"password":data["password"]},format="json").status_code==400
    approved=it.post(url+"review/",{"decision":"approved","note":"Verified employment and business need"},format="json")
    assert approved.status_code==200,approved.data
    user.refresh_from_db();assert not user.is_active and not user.has_usable_password()
    assert it.patch(account,data,format="json").status_code==400
    assert it.post(url+"fulfill/",{"password":data["password"]},format="json").status_code==400
    result=it.post(url+"fulfill/",{k:data[k] for k in ("password","outlet_ids","primary_outlet_id")},format="json")
    assert result.status_code==200,result.data
    user.refresh_from_db()
    assert user.is_active and user.must_change_password and user.groups.filter(name="Waiter").exists()
    assert OutletAssignment.objects.filter(employee=employee,outlet=outlet,is_active=True,is_primary=True).exists()
    assert not Token.objects.filter(user=user).exists()
    assert EmployeeAccessRequest.objects.get(pk=created.data["id"]).status=="fulfilled"
    assert it.post(url+"fulfill/",{"password":data["password"]},format="json").status_code==400

@pytest.mark.django_db
def test_rejected_or_stale_request_cannot_activate(hr_security):
    c=hr_security;user=c["local"];user.is_active=False;user.save(update_fields=["is_active"])
    hr=c["hr_client"];it=c["admin_client"];root="/api/v1/employee-access-requests/"
    payload={"employee":str(c["local_employee"].pk),"requested_role":"Receptionist","reason":"Front office access is required"}
    first=hr.post(root,payload,format="json");assert first.status_code==201,first.data
    url=root+first.data["id"]+"/"
    assert it.post(url+"review/",{"decision":"rejected","note":"Insufficient access justification"},format="json").status_code==200
    assert it.post(url+"fulfill/",{"password":"Unique-long-password-843"},format="json").status_code==400
    second=hr.post(root,payload,format="json");assert second.status_code==201,second.data
    url=root+second.data["id"]+"/"
    assert it.post(url+"review/",{"decision":"approved","note":"Employment scope was reviewed"},format="json").status_code==200
    e=c["local_employee"];e.branch=c["home"];e.save(update_fields=["branch"])
    assert it.post(url+"fulfill/",{"password":"Unique-long-password-843"},format="json").status_code==400
    assert hr.post(url+"review/",{"decision":"cancelled","note":"Employee property has changed"},format="json").status_code==200
