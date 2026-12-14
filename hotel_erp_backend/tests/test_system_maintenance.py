from datetime import timedelta
from io import StringIO
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import SystemIncident, SystemJobRun


def scheduler_actor():
    user = get_user_model().objects.create_user(username="axis-scheduler", employee_code="AXIS-SCHEDULER", account_type="system")
    group, _ = Group.objects.get_or_create(name="System Administrator")
    user.groups.add(group)
    return user


@pytest.mark.django_db(transaction=True)
def test_scheduler_slot_and_execution_history():
    actor = scheduler_actor()
    now = timezone.now()
    with patch("apps.accounts.maintenance.timezone.now", return_value=now):
        with patch("apps.accounts.maintenance.scan_payment_exceptions", return_value={"created":0,"observed":{"unknown":0}}) as scan:
            call_command("run_payment_exception_scan", actor=actor.username, stdout=StringIO())
            call_command("run_payment_exception_scan", actor=actor.username, stdout=StringIO())
            assert scan.call_count == 1
    row = SystemJobRun.objects.get()
    assert row.status == "succeeded" and row.finished_at is not None
    client = APIClient()
    client.force_authenticate(actor)
    history = client.get("/api/v1/system-incidents/").data["maintenance"]
    assert history["status"] == "Recently succeeded"
    assert len(history["runs"]) == 1
    SystemJobRun.objects.filter(pk=row.pk).update(finished_at=now-timedelta(minutes=20))
    assert client.get("/api/v1/system-incidents/").data["maintenance"]["status"] == "Overdue"


@pytest.mark.django_db(transaction=True)
def test_failed_scheduler_is_visible_without_raw_error_and_deduplicates():
    actor = scheduler_actor()
    with patch("apps.accounts.maintenance.timezone.now", return_value=timezone.now()):
        with patch("apps.accounts.maintenance.scan_payment_exceptions", side_effect=RuntimeError("private-password")) as scan:
            for _ in range(2):
                with pytest.raises(CommandError) as exc:
                    call_command("run_payment_exception_scan", actor=actor.username, stdout=StringIO())
                assert "private-password" not in str(exc.value)
            assert scan.call_count == 1
    run = SystemJobRun.objects.get()
    assert run.status == "failed" and run.error_code == "scan_failed"
    assert SystemIncident.objects.filter(source_key="job_payment_scan_failed").count() == 1
    client = APIClient()
    client.force_authenticate(actor)
    history = client.get("/api/v1/system-incidents/").data["maintenance"]
    assert history["status"] == "Failed"
    assert "private-password" not in str(history)


@pytest.mark.django_db(transaction=True)
def test_scheduler_rejects_ordinary_accounts():
    user = get_user_model().objects.create_user(username="ordinary", employee_code="ORDINARY")
    with pytest.raises(CommandError):
        call_command("run_payment_exception_scan", actor=user.username, stdout=StringIO())
    assert not SystemJobRun.objects.exists()
