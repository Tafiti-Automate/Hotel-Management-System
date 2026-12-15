import io
import json
from unittest.mock import patch
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.contrib.auth import get_user_model
from django.test import override_settings
from django.db import connection
from apps.organization.models import Hotel,TenantInstallation
from apps.departments.models import Branch
from apps.employees.models import Employee
from apps.organization.tenant_binding import verified

ID='12345678-1234-1234-1234-123456789abc'
HOST='retail-a.example.test'

@pytest.mark.django_db
@override_settings(AXIS_TENANT_ID=ID,AXIS_TENANT_HOST=HOST,AXIS_DEPLOYMENT_PROFILE='retail_preview')
def test_bootstrap_fresh_tenant_and_idempotency(monkeypatch):
    # Use disposable test DB; patch only the dedicated-database identity gate.
    from apps.organization import tenant_binding
    from apps.organization.management.commands import bootstrap_tenant
    monkeypatch.setattr(tenant_binding,'expected',lambda:(ID,HOST,'retail_preview'))
    monkeypatch.setattr(bootstrap_tenant,'expected',lambda:(ID,HOST,'retail_preview'))
    # SQLite regression does not support pg_advisory_xact_lock. PostgreSQL CI
    # exercises the real statement through its native connection.
    if connection.vendor!='postgresql':
        monkeypatch.setattr(bootstrap_tenant,'lock_database',lambda:None)
    payload={'tenant_id':ID,'company':'Synthetic Retail','username':'tenant-admin','password':'A-unique-temporary-Password-941!'}
    with patch('sys.stdin',io.StringIO(json.dumps(payload))):call_command('bootstrap_tenant')
    user=get_user_model().objects.get(username='tenant-admin')
    assert user.must_change_password and not user.is_superuser and user.is_staff
    assert user.groups.filter(name='System Administrator').exists()
    assert Employee.objects.get(user=user).branch.hotel.name=='Synthetic Retail'
    assert verified().tenant_id.hex==ID.replace('-','')
    old=user.password
    with patch('sys.stdin',io.StringIO(json.dumps(dict(payload,password='Different-password-238!')))):call_command('bootstrap_tenant')
    user.refresh_from_db();assert user.password==old and Hotel.objects.count()==1 and Branch.objects.count()==1
    with override_settings(AXIS_TENANT_HOST='different.example.test'),patch.object(tenant_binding,'expected',return_value=(ID,'different.example.test','retail_preview')):
        with pytest.raises(CommandError):verified()
