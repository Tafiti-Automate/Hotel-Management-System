from datetime import timedelta
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient
from apps.accounts.models import SystemIncident
from apps.audit_logs.models import AuditLog
from apps.hospitality.models import CashierSession, POSElectronicEvidence, POSProviderAttempt
from .test_hospitality_api import operational_context
from .test_financial_transaction_integrity import settlement_fixture

URL = "/api/v1/system-incidents/"


def admin_client():
    admin = get_user_model().objects.create_superuser(username="incident-admin", employee_code="INC-ADMIN", password="test")
    client = APIClient()
    client.force_authenticate(admin)
    return client, admin


@pytest.mark.django_db
def test_incident_permissions_lifecycle_and_retry():
    client, admin = admin_client()
    ordinary = get_user_model().objects.create_user(username="incident-staff", employee_code="INC-STAFF")
    other = APIClient()
    assert other.get(URL).status_code in (401,403)
    other.force_authenticate(ordinary)
    report = {"id":str(uuid4()),"title":"Backup investigation","category":"backup","severity":"high","description":"Backup evidence is unavailable."}
    assert other.get(URL).status_code == 403
    assert other.post(URL, report, format="json").status_code == 403
    assert other.post(URL+"scan/", {}, format="json").status_code == 403
    created = client.post(URL, report, format="json")
    assert created.status_code == 201, created.data
    assert client.post(URL, report, format="json").status_code == 200
    assert client.post(URL, dict(report, title="Different incident"), format="json").status_code == 400
    route = URL+report["id"]+"/transition/"
    assert other.post(route, {"action":"acknowledge","note":"Investigating now."}, format="json").status_code == 403
    assert client.post(route, {"action":"resolve","note":"Verified restoration."}, format="json").status_code == 400
    ack = {"action":"acknowledge","note":"Investigating now."}
    assert client.post(route, ack, format="json").status_code == 200
    assert client.post(route, ack, format="json").status_code == 200
    resolve = {"action":"resolve","note":"Verified restoration."}
    assert client.post(route, resolve, format="json").status_code == 200
    assert client.post(route, resolve, format="json").status_code == 200
    row = SystemIncident.objects.get(pk=report["id"])
    assert row.status == "resolved" and row.resolved_by == admin
    assert AuditLog.objects.filter(entity_type="accounts.SystemIncident",entity_id=report["id"]).count() == 3
    assert client.get(URL).data["total"] == 0
    history = client.get(URL+"?status=resolved")
    assert history.data["total"] == 1
    assert history["Cache-Control"] == "no-store"
    assert client.delete(route).status_code == 405


@pytest.mark.django_db
def test_payment_scan_is_deduplicated_and_does_not_modify_evidence(operational_context):
    c = operational_context
    _, employee, _, _, _, checks, _, payloads = settlement_fixture(c)
    session = CashierSession.objects.get(cashier=employee)
    evidence = POSElectronicEvidence.objects.create(pos_check=checks[0],session=session,channel="mobile_money",
        reference="SYNTHETIC-PRIVATE",fingerprint=payloads[0]["bill_fingerprint"],amount=11800,business_date=timezone.localdate())
    attempt = POSProviderAttempt.objects.create(evidence=evidence,merchant_fingerprint="private",payer_digest="private",payer_hint="1234",status="unknown")
    client, _ = admin_client()
    first = client.post(URL+"scan/", {}, format="json")
    assert first.status_code == 200, first.data
    assert first.data["created"] == 1
    assert client.post(URL+"scan/", {}, format="json").data["created"] == 0
    assert SystemIncident.objects.filter(source_key="payment_unknown").count() == 1
    assert "SYNTHETIC-PRIVATE" not in str(client.get(URL).data)
    attempt.refresh_from_db()
    evidence.refresh_from_db()
    assert attempt.status == "unknown" and evidence.status == "pending"
