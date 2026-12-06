from datetime import timedelta
import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient
from apps.audit_logs.models import AuditLog

URL = "/api/v1/security-centre/"

@pytest.mark.django_db
def test_security_centre_permissions_and_evidence():
    users = get_user_model().objects
    admin = users.create_superuser(username="security-admin", employee_code="SEC-1", password="Test-password-123")
    ordinary = users.create_user(username="security-staff", employee_code="SEC-2", password="Test-password-123", is_staff=True)
    disabled = users.create_user(username="security-disabled", employee_code="SEC-3", is_active=False)
    client = APIClient()
    assert client.get(URL).status_code in (401, 403)
    client.force_authenticate(ordinary)
    assert client.get(URL).status_code == 403
    it = users.create_user(username="security-it", employee_code="SEC-4")
    group,_ = Group.objects.get_or_create(name="System Administrator")
    it.groups.add(group)
    client.force_authenticate(it)
    assert client.get(URL).status_code == 200
    Token.objects.create(user=ordinary)
    Token.objects.create(user=disabled)
    for _ in range(5):
        AuditLog.objects.create(action="login_failed",entity_type="accounts.User",ip_address="192.0.2.9",metadata={"identifier":"private@example.test"})
    client.force_authenticate(admin)
    response=client.get(URL)
    assert response.status_code == 200,response.data
    data=response.data
    assert data["sessions"] == 1
    assert data["failed_logins"] == 5
    assert len(data["failed_login_trend"]) == 7
    assert data["suspicious_count"] == 1
    assert data["suspicious"][0]["source"] == "192.0.*.*"
    assert data["restricted_count"] == 1
    assert data["backup"]["status"] == "Unverified"
    assert "private@example.test" not in str(data)
    assert response["Cache-Control"] == "no-store"
    assert client.post(URL,{},format="json").status_code == 405
