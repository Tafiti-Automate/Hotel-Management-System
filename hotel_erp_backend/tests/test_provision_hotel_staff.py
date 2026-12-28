from io import StringIO
import re
import uuid
from types import SimpleNamespace

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from apps.accounts.management.commands import provision_hotel_staff as command
from apps.audit_logs.services import record_audit
from apps.departments.models import Branch, Department
from apps.employees.models import Employee
from apps.inventory.models import StoreKeeperAssignment, StoreLocation
from apps.materials_control.models import OutletAssignment
from apps.organization.models import Hotel


@pytest.fixture
def hotel_scope(db, settings, monkeypatch):
    company=Hotel.objects.create(name='Evaluation company')
    hotel=Branch.objects.create(hotel=company,name='Hotel')
    retail=Branch.objects.create(hotel=company,name='Supermarket')
    tenant=uuid.uuid4()
    settings.AXIS_DEPLOYMENT_PROFILE='combined'
    settings.AXIS_COMBINED_BRANCH_SECTORS={str(hotel.pk):'hospitality',str(retail.pk):'retail'}
    monkeypatch.setattr(command,'verified',lambda:SimpleNamespace(tenant_id=tenant,initial_company_id=company.pk))
    monkeypatch.setattr(command,'lock_database',lambda:None)
    for role,_ in command.ROLES.values():
        Group.objects.get_or_create(name=role)
    record_audit(action='supermarket_history_seeded',entity_type='departments.Branch',entity_id=str(retail.pk),metadata={'synthetic':True})
    for name in ('Hotel Kitchen Store','Hotel Bar Store'):
        StoreLocation.objects.create(branch=hotel,name=name)
    StoreLocation.objects.create(branch=retail,name='Supermarket Sales Floor')
    user=get_user_model().objects.create_user(username='retail.manager',employee_code='RETAIL-UNTOUCHED',password='Never-change-this-2026')
    return hotel,retail,tenant,user


def run(ctx,*args,branch=None):
    out=StringIO()
    call_command('provision_hotel_staff','--tenant-id',str(ctx[2]),'--branch-id',str(branch or ctx[0].pk),*args,stdout=out)
    return out.getvalue()


def test_create_all_role_accounts_with_distinct_expiring_passwords_and_scope(hotel_scope):
    ctx=hotel_scope; before=ctx[3].password
    assert 'PREVIEW ONLY' in run(ctx)
    assert not get_user_model().objects.filter(username__startswith=command.PREFIX).exists()
    output=run(ctx,'--apply','--confirm-isolated')
    passwords=re.findall(r'^Password: (.+)$',output,re.M)
    assert len(set(passwords))==len(command.ROLES)
    for key, password in zip(command.ROLES,passwords):
        user=get_user_model().objects.get(username=command.PREFIX+key)
        assert user.check_password(password) and user.must_change_password
        assert user.temporary_password_expires_at>timezone.now()
        assert user.employee_profile.branch==ctx[0]
        assert set(user.groups.values_list('name',flat=True))=={command.ROLES[key][0]}
        assert not user.is_superuser and not user.is_staff
    assert StoreKeeperAssignment.objects.filter(employee__user__username=command.PREFIX+'storekeeper',store__branch=ctx[0]).count()==2
    assert OutletAssignment.objects.filter(employee__user__username=command.PREFIX+'cashier',outlet__branch=ctx[0]).count()==2
    assert not OutletAssignment.objects.filter(outlet__branch=ctx[1]).exists()
    assert not StoreKeeperAssignment.objects.filter(store__branch=ctx[1]).exists()
    assert 'UNCHANGED (not displayed)' in run(ctx,'--apply','--confirm-isolated')
    ctx[3].refresh_from_db(); assert ctx[3].password==before


def test_rotation_is_explicit_and_managed_only(hotel_scope):
    ctx=hotel_scope
    run(ctx,'--role','manager','--apply','--confirm-isolated')
    user=get_user_model().objects.get(username=command.PREFIX+'manager'); before=user.password
    with pytest.raises(CommandError,match='Rotation requires'):
        run(ctx,'--apply','--confirm-isolated','--rotate')
    out=run(ctx,'--role','manager','--apply','--confirm-isolated','--rotate')
    user.refresh_from_db(); assert user.password!=before
    assert user.check_password(re.search(r'^Password: (.+)$',out,re.M).group(1))
    with pytest.raises(CommandError,match='Tenant mismatch'):
        run(ctx,'--apply','--confirm-isolated',branch=ctx[1].pk)


def test_collision_refuses_without_partial_creation(hotel_scope):
    get_user_model().objects.create_user(username=command.PREFIX+'receptionist',employee_code='OTHER-001',password='Other-password-2026')
    with pytest.raises(CommandError,match='Reserved username'):
        run(hotel_scope,'--apply','--confirm-isolated')
    assert not get_user_model().objects.filter(username=command.PREFIX+'manager').exists()
