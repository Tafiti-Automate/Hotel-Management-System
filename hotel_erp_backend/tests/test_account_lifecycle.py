import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient
from .test_employee_access_boundaries import hr_security

@pytest.mark.django_db
def test_staff_registration_provisioning_suspension_and_reactivation(hr_security):
    c=hr_security
    root="/api/v1/employees/"
    payload={"first_name":"New","last_name":"Operator","department":str(c["dept"].pk),"branch":str(c["home"].pk),"designation":"Waiter"}
    assert c["hr_client"].post(root,dict(payload,password="Unsafe-shared-123"),format="json").status_code==400
    created=c["hr_client"].post(root,payload,format="json")
    assert created.status_code==201,created.data
    user=get_user_model().objects.get(pk=created.data["user"])
    assert not user.is_active and not user.has_usable_password()
    url="/api/v1/users/"+str(user.pk)+"/"
    role=Group.objects.get(name="Waiter")
    assert c["admin_client"].patch(url,{"role":role.pk,"is_active":True},format="json").status_code==400
    assert c["admin_client"].patch(url,{"role":role.pk,"is_active":True,"password":"123"},format="json").status_code==400
    provision=c["admin_client"].patch(url,{"role":role.pk,"is_active":True,"password":"Unique-long-credential-986"},format="json")
    assert provision.status_code==200,provision.data
    login=APIClient().post("/api/v1/auth/login/",{"username":user.username,"password":"Unique-long-credential-986"},format="json")
    assert login.status_code==200,login.data
    assert c["admin_client"].delete(url).status_code==405
    employee_url=root+created.data["id"]+"/"
    assert c["hr_client"].patch(employee_url,{"email":"changed@example.com"},format="json").status_code==400
    assert c["hr_client"].patch(employee_url,{"is_active":False},format="json").status_code==200
    assert not Token.objects.filter(user=user).exists()
    assert c["hr_client"].patch(employee_url,{"is_active":True},format="json").status_code==200
    user.refresh_from_db()
    assert not user.is_active
    assert c["admin_client"].patch(url,{"is_active":True},format="json").status_code==200

@pytest.mark.django_db
def test_privileged_role_escalation_and_unapproved_group_blocked(hr_security):
    c=hr_security
    url="/api/v1/users/"+str(c["local"].pk)+"/"
    group=Group.objects.create(name="Unapproved role")
    assert c["admin_client"].patch(url,{"role":group.pk},format="json").status_code==400
    role=Group.objects.get(name="System Administrator")
    assert c["admin_client"].patch(url,{"role":role.pk},format="json").status_code==400

@pytest.mark.django_db
def test_inactive_employment_denies_existing_token_and_login(hr_security):
    c=hr_security;user=c["local"]
    token=Token.objects.create(user=user)
    profile=c["local_employee"];profile.is_active=False;profile.save(update_fields=["is_active"])
    client=APIClient();client.credentials(HTTP_AUTHORIZATION="Token "+token.key)
    assert client.get("/api/v1/auth/me/").status_code==401
    assert not Token.objects.filter(user=user).exists()
    assert APIClient().post("/api/v1/auth/login/",{"username":user.username,"password":"test-pass-123"},format="json").status_code==403
