import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.contrib.auth.models import Group
from django.db import connection
from rest_framework.authtoken.models import Token
from apps.organization.models import Hotel,TenantInstallation
from apps.departments.models import Branch,Department
from apps.employees.models import Employee
from apps.audit_logs.services import record_audit
from apps.audit_logs.models import AuditLog

@pytest.mark.django_db
def test_adopt_existing_hotel_preserves_records_revokes_sessions(monkeypatch):
    from apps.organization.management.commands import adopt_existing_hotel as cmd
    from apps.organization import tenant_binding
    identity=('12345678-1234-1234-1234-123456789abc','hotel.example.test','hospitality')
    monkeypatch.setattr(cmd,'expected',lambda:identity)
    monkeypatch.setattr(tenant_binding,'expected',lambda:identity)
    if connection.vendor!='postgresql':monkeypatch.setattr(cmd,'lock_database',lambda:None)
    user=get_user_model().objects.create_user(username='existing-admin',employee_code='H-ADMIN',password='Example-Test-Password-1!',is_staff=True)
    user.groups.add(Group.objects.get_or_create(name='System Administrator')[0])
    company=Hotel.objects.create(name='Existing Hotel')
    branch=Branch.objects.create(hotel=company,name='Main')
    department=Department.objects.create(name='Administration')
    employee=Employee.objects.create(user=user,branch=branch,department=department,designation='Administrator')
    original=user.password
    token=Token.objects.create(user=user)
    event=record_audit(action='original_event',entity_type='hotel',entity_id=str(company.pk),actor=user)
    with pytest.raises(CommandError):call_command('adopt_existing_hotel',company_id=str(company.pk),admin=user.username,reconciliation_sha256='a'*64)
    assert not TenantInstallation.objects.exists() and Token.objects.filter(pk=token.pk).exists()
    call_command('adopt_existing_hotel',company_id=str(company.pk),admin=user.username,reconciliation_sha256='a'*64,confirm_shadow_only=True)
    assert str(TenantInstallation.objects.get().tenant_id)==identity[0]
    assert Hotel.objects.get().pk==company.pk and Employee.objects.get().pk==employee.pk
    user.refresh_from_db();assert user.password==original
    assert not Token.objects.exists() and not Session.objects.exists()
    assert AuditLog.objects.filter(pk=event.pk,entry_hash=event.entry_hash).exists()
    count=AuditLog.objects.count()
    call_command('adopt_existing_hotel',company_id=str(company.pk),admin=user.username,reconciliation_sha256='a'*64,confirm_shadow_only=True)
    assert AuditLog.objects.count()==count
