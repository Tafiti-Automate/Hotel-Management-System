import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient
from .test_employee_access_boundaries import hr_security
from django.core.cache import cache
from apps.inventory.models import StoreLocation
from apps.materials_control.models import OutletAssignment

@pytest.fixture(autouse=True)
def isolate_login_throttle():
    cache.clear()
    yield
    cache.clear()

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
    outlet=StoreLocation.objects.create(branch=c["home"],name="Restaurant")
    assignment={"outlet_ids":[str(outlet.pk)],"primary_outlet_id":str(outlet.pk)}
    assert c["admin_client"].patch(url,{"role":role.pk,"is_active":True},format="json").status_code==400
    assert c["admin_client"].patch(url,{"role":role.pk,"is_active":True,"password":"123"},format="json").status_code==400
    provision=c["admin_client"].patch(url,{"role":role.pk,"is_active":True,"password":"Unique-long-credential-986",**assignment},format="json")
    assert provision.status_code==200,provision.data
    login=APIClient().post("/api/v1/auth/login/",{"username":user.username,"password":"Unique-long-credential-986"},format="json")
    assert login.status_code==409 and login.data["code"]=="password_setup_required"
    assert not Token.objects.filter(user=user).exists()
    setup=APIClient().post("/api/v1/auth/login/",{"username":user.username,"password":"Unique-long-credential-986","new_password":"Personal-long-credential-341","confirmation":"Personal-long-credential-341"},format="json")
    assert setup.status_code==200 and "token" not in setup.data
    assert APIClient().post("/api/v1/auth/login/",{"username":user.username,"password":"Personal-long-credential-341"},format="json").status_code==200
    assert c["admin_client"].delete(url).status_code==405
    employee_url=root+created.data["id"]+"/"
    assert c["hr_client"].patch(employee_url,{"email":"changed@example.com"},format="json").status_code==400
    from django.utils import timezone
    assert c["hr_client"].patch(employee_url,{"is_active":False},format="json").status_code==400
    separated=c["hr_client"].post(employee_url+"employment-transition/",{"action":"resignation","effective_date":timezone.localdate().isoformat(),"reason":"Voluntary resignation recorded","expected_event":None},format="json")
    assert separated.status_code==200,separated.data
    assert not Token.objects.filter(user=user).exists()
    rehired=c["hr_client"].post(employee_url+"employment-transition/",{"action":"rehire","effective_date":timezone.localdate().isoformat(),"reason":"Employment renewed by management","expected_event":separated.data["id"]},format="json")
    assert rehired.status_code==200,rehired.data
    user.refresh_from_db()
    assert not user.is_active and not user.has_usable_password()
    assert c["admin_client"].patch(url,{"is_active":True},format="json").status_code==400
    assert c["admin_client"].patch(url,{"is_active":True,"role":role.pk,"password":"Rehired-temporary-123",**assignment},format="json").status_code==200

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


@pytest.mark.django_db
def test_temporary_password_expiry_rotation_and_session_blocking(hr_security):
    from datetime import timedelta
    from django.utils import timezone
    c=hr_security;user=c["local"]
    url="/api/v1/users/"+str(user.pk)+"/"
    first="Temporary-credential-824"
    second="Private-credential-745"
    old=Token.objects.create(user=user)
    response=c["admin_client"].patch(url,{"password":first},format="json")
    assert response.status_code==200,response.data
    assert response.data["must_change_password"] is True
    assert not Token.objects.filter(pk=old.pk).exists()
    token=Token.objects.create(user=user)
    client=APIClient();client.credentials(HTTP_AUTHORIZATION="Token "+token.key)
    assert client.get("/api/v1/auth/me/").status_code==401
    path="/api/v1/auth/login/"
    credentials={"username":user.username,"password":first}
    client=APIClient()
    assert client.post(path,credentials,format="json").status_code==409
    for new,confirm in [(first,first),("123","123"),(second,"mismatch")]:
        assert client.post(path,dict(credentials,new_password=new,confirmation=confirm),format="json").status_code==400
    get_user_model().objects.filter(pk=user.pk).update(temporary_password_expires_at=timezone.now()-timedelta(seconds=1))
    expired=client.post(path,dict(credentials,new_password=second,confirmation=second),format="json")
    assert expired.status_code==403 and expired.data["code"]=="temporary_password_expired"
    assert c["admin_client"].patch(url,{"password":first},format="json").status_code==200
    complete=client.post(path,dict(credentials,new_password=second,confirmation=second),format="json")
    assert complete.status_code==200 and "token" not in complete.data
    assert client.post(path,credentials,format="json").status_code==401
    assert client.post(path,{"username":user.username,"password":second},format="json").status_code==200
    user.refresh_from_db()
    assert not user.must_change_password and user.temporary_password_expires_at is None and user.last_login is not None
