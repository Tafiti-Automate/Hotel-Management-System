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


@pytest.mark.django_db
def test_remote_credential_revocation_is_audited_and_protected():
    users=get_user_model().objects
    root=users.create_superuser(username="root-revoke",employee_code="REV-1",password="Test-password-123")
    it=users.create_user(username="it-revoke",employee_code="REV-2")
    peer=users.create_user(username="peer-revoke",employee_code="REV-3")
    staff=users.create_user(username="staff-revoke",employee_code="REV-4")
    group,_=Group.objects.get_or_create(name="System Administrator")
    it.groups.add(group)
    peer.groups.add(group)
    tokens={u.pk:Token.objects.create(user=u) for u in [root,it,peer,staff]}
    def post(actor,target,issued=None,reason="Suspected unauthorized access"):
        c=APIClient()
        c.force_authenticate(actor)
        return c.post(URL+f"sessions/{target.pk}/revoke/",{"issued_at":(issued or tokens[target.pk].created).isoformat(),"reason":reason},format="json")
    assert post(staff,it).status_code==403
    assert post(it,it).status_code==403
    assert post(it,root).status_code==403
    assert post(it,peer).status_code==403
    assert post(it,staff,reason="short").status_code==400
    assert post(it,staff,issued=tokens[staff.pk].created-timedelta(seconds=1)).status_code==409
    c=APIClient()
    c.force_authenticate(it)
    overview=c.get(URL).data
    rows={row["user_id"]:row for row in overview["session_records"]}
    assert rows[str(staff.pk)]["can_revoke"] is True
    assert rows[str(root.pk)]["can_revoke"] is False
    assert tokens[staff.pk].key not in str(overview)
    assert post(it,staff).status_code==200
    assert not Token.objects.filter(user=staff).exists()
    staff.refresh_from_db()
    assert staff.is_active
    stale=APIClient()
    stale.credentials(HTTP_AUTHORIZATION="Token "+tokens[staff.pk].key)
    assert stale.get("/api/v1/auth/me/").status_code==401
    event=AuditLog.objects.get(action="security_api_credential_revoked",entity_id=str(staff.pk))
    assert event.actor==it
    assert event.metadata["reason"]=="Suspected unauthorized access"
    assert post(it,staff).status_code==409
    assert post(root,peer).status_code==200


@pytest.mark.django_db
def test_login_lockout_and_totp():
    from django.core.cache import cache
    from django.test import override_settings
    from cryptography.fernet import Fernet
    import pyotp
    cache.clear()
    users=get_user_model().objects
    admin=users.create_superuser(username="mfa-test",employee_code="MFA-1",password="Test-password-123")
    c=APIClient()
    login="/api/v1/auth/login/"
    for i in range(8):
        assert c.post(login,{"username":admin.username,"password":"wrong-password"},format="json").status_code==401
    admin.refresh_from_db()
    assert admin.login_locked_until>timezone.now()
    assert c.post(login,{"username":admin.employee_code,"password":"Test-password-123"},format="json").status_code==401
    assert not Token.objects.filter(user=admin).exists()
    assert AuditLog.objects.filter(action="security_login_lockout",entity_id=str(admin.pk)).count()==1
    admin.login_locked_until=timezone.now()-timedelta(seconds=1)
    secret=pyotp.random_base32()
    key=Fernet.generate_key()
    admin.mfa_secret_encrypted=Fernet(key).encrypt(secret.encode()).decode()
    admin.save(update_fields=["login_locked_until","mfa_secret_encrypted"])
    cache.clear()
    with override_settings(MFA_ENCRYPTION_KEY=key.decode()):
        base={"username":admin.username,"password":"Test-password-123"}
        response=c.post(login,base,format="json")
        assert response.status_code==409 and response.data["code"]=="mfa_required"
        assert not Token.objects.filter(user=admin).exists()
        code=pyotp.TOTP(secret).now()
        assert c.post(login,dict(base,mfa_code=code),format="json").status_code==200
        assert c.post(login,dict(base,mfa_code=code),format="json").status_code==401
    cache.clear()


@pytest.mark.django_db
def test_backup_evidence_is_explicit_and_stale_evidence_is_not_healthy():
    from django.core.management import call_command
    from apps.accounts.backup_evidence import backup_status
    now=timezone.now()
    assert backup_status()["status"]=="Unverified"
    args=["--backup-at",(now-timedelta(hours=2)).isoformat(),"--restore-at",(now-timedelta(days=2)).isoformat(),"--backup-result","passed","--restore-result","passed","--retention-days","30","--reference","qa-restore-job"]
    call_command("record_backup_evidence",*args)
    assert backup_status()["status"]=="Evidence recorded"
    assert backup_status(now+timedelta(days=31))["status"]=="Needs review"
    assert backup_status()["storage_health"] is None
