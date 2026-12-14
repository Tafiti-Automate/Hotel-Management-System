from unittest.mock import patch
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.db import DatabaseError
from django.utils import timezone
from rest_framework.test import APIClient

from apps.hospitality.models import CashierSession, POSElectronicEvidence, POSProviderAttempt
from .test_hospitality_api import operational_context
from .test_financial_transaction_integrity import settlement_fixture

HEALTH = "/api/v1/health/"
READY = "/api/v1/ready/"
ADMIN = "/api/v1/system-health/"


@pytest.mark.django_db
def test_readiness_distinguishes_process_from_database():
    client = APIClient()
    assert client.get(HEALTH).status_code == 200
    ok = client.get(READY)
    assert ok.status_code == 200 and ok.json() == {"status": "ready"}
    assert ok["Cache-Control"] == "no-store"
    with patch("core.views.connection.cursor", side_effect=DatabaseError("private-db-host")):
        bad = client.get(READY)
        assert bad.status_code == 503
        assert bad.json() == {"status": "not_ready"}
        assert client.get(HEALTH).status_code == 200


@pytest.mark.django_db
def test_health_admin_only_and_no_false_external_metrics():
    users = get_user_model().objects
    ordinary = users.create_user(username="health-ordinary", employee_code="HEALTH-1", is_staff=True)
    admin = users.create_superuser(username="health-admin", employee_code="HEALTH-2", password="Test-password-123")
    client = APIClient()
    assert client.get(ADMIN).status_code in (401, 403)
    client.force_authenticate(ordinary)
    assert client.get(ADMIN).status_code == 403
    client.force_authenticate(admin)
    response = client.get(ADMIN)
    assert response.status_code == 200, response.data
    assert response["Cache-Control"] == "no-store"
    assert response.data["database"]["status"] == "available"
    assert response.data["database"]["latency_ms"] >= 0
    assert set(response.data["external_monitoring"].values()) == {"Unverified"}
    assert client.post(ADMIN, {}, format="json").status_code == 405
    with patch("apps.accounts.system_health.database_probe", return_value={"status":"unavailable", "latency_ms":None}):
        response = client.get(ADMIN)
        assert response.data["payment_attention"] is None
        assert response.data["database"]["status"] == "unavailable"


@pytest.mark.django_db
def test_payment_attention_is_aggregate_and_does_not_disclose_provider_details(operational_context):
    c = operational_context
    _, employee, _, _, _, checks, _, payloads = settlement_fixture(c, count=3)
    session = CashierSession.objects.get(cashier=employee)
    for index, state in enumerate(("unknown", "mismatch", "pending")):
        evidence = POSElectronicEvidence.objects.create(
            pos_check=checks[index], session=session, channel="mobile_money",
            reference=f"PRIVATE-REF-{index}", fingerprint=payloads[index]["bill_fingerprint"],
            amount=11800, business_date=timezone.localdate())
        attempt = POSProviderAttempt.objects.create(
            evidence=evidence, merchant_fingerprint="private-merchant", payer_digest="private-payer",
            payer_hint="1234", status=state)
        if state == "pending":
            POSProviderAttempt.objects.filter(pk=attempt.pk).update(created_at=timezone.now()-timedelta(minutes=20))
    admin = get_user_model().objects.create_superuser(username="health-audit-admin", employee_code="HEALTH-3", password="Test-password-123")
    client = APIClient()
    client.force_authenticate(admin)
    response = client.get(ADMIN)
    assert response.status_code == 200, response.data
    assert response.data["payment_attention"] == {
        "unknown":1, "mismatch":1, "pending_over_15m":1, "evidence_pending":3,
    }
    assert "PRIVATE-REF" not in str(response.data)
    assert "private-payer" not in str(response.data)
