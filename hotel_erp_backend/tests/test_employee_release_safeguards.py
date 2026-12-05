import uuid
import pytest
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import RequestFactory
from apps.employees.models import Employee,EmployeeRegistrationReceipt
from apps.materials_control.models import OutletAssignment
from apps.inventory.models import StoreKeeperAssignment
from apps.accounts.models import EmployeeAccessRequest
from .test_employee_access_boundaries import hr_security

@pytest.mark.django_db
def test_registration_retry_is_idempotent_and_actor_scoped(hr_security):
    c=hr_security;hr=c["hr_client"];root="/api/v1/employees/"
    data={"registration_key":str(uuid.uuid4()),"first_name":"Retry","last_name":"Employee","department":str(c["dept"].pk),"branch":str(c["home"].pk),"designation":"Waiter","access_request_role":"Waiter","access_request_reason":"Requires restaurant order access"}
    original=hr.post(root,data,format="json")
    assert original.status_code==201,original.data
    retry=hr.post(root,data,format="json")
    assert retry.status_code==200 and retry.data["id"]==original.data["id"]
    assert EmployeeRegistrationReceipt.objects.count()==1
    assert EmployeeAccessRequest.objects.filter(employee_id=original.data["id"]).count()==1
    assert hr.post(root,dict(data,last_name="Different"),format="json").status_code==400
    assert Employee.objects.filter(user__first_name="Retry").count()==1

@pytest.mark.django_db
def test_django_identity_admin_is_read_only():
    user=get_user_model().objects.create_superuser(username="audit-super",employee_code="AUDIT-SUPER",password="Audit-super-password-123")
    request=RequestFactory().get("/admin/");request.user=user
    for model in (get_user_model(),Group,Employee,OutletAssignment,StoreKeeperAssignment):
        model_admin=admin.site._registry[model]
        assert model_admin.has_view_permission(request)
        assert not model_admin.has_add_permission(request)
        assert not model_admin.has_change_permission(request)
        assert not model_admin.has_delete_permission(request)

@pytest.mark.django_db
def test_bootstrap_never_promotes_existing_employee(monkeypatch):
    user=get_user_model().objects.create_user(username="existing-employee",employee_code="EXISTING",password="Employee-password-123")
    monkeypatch.setenv("DJANGO_SUPERUSER_USERNAME",user.username)
    monkeypatch.setenv("DJANGO_SUPERUSER_PASSWORD","New-bootstrap-secret-123")
    with pytest.raises(CommandError,match="privilege escalation"):
        call_command("ensure_superuser")
    user.refresh_from_db()
    assert not user.is_superuser and user.check_password("Employee-password-123")
