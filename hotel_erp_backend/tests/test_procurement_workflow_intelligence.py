"""Read-only procurement intelligence: branch scope, commitments and current backlog."""
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.contrib.auth.models import Group
from django.test import override_settings
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from apps.approvals.models import ApprovalWorkflow, PurchaseOrderApprovalWorkflow
from apps.departments.models import Department
from apps.procurement.models import (
    PurchaseOrder, PurchaseOrderItem, PurchaseRequisition, RequisitionItem,
)
from apps.inventory.models import StockLedger
from apps.materials_control.models import UsageGroup
from core.constants.choices import ApprovalStatus, POStatus, PRStatus

from .test_supplier_intelligence import purchasing

URL = "/api/v1/reports/procurement-intelligence/workflow/"


def client_for(employee, role):
    group, _ = Group.objects.get_or_create(name=role)
    employee.user.groups.add(group)
    token, _ = Token.objects.get_or_create(user=employee.user)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Token " + token.key)
    return client


def _report(client, start, end):
    result = client.get(URL, {"date_from": start.isoformat(), "date_to": end.isoformat()})
    assert result.status_code == 200, result.data
    return result.data


@pytest.mark.django_db
def test_issued_commitments_reconcile_by_source_department_supplier_period_and_currency(purchasing):
    s = purchasing
    today = s["today"]
    client = client_for(s["employee"], "Cost Controller")
    first, line = s["order"](2, D("8"), D("1000"), status=POStatus.DRAFT)
    department_b = Department.objects.create(name="Kitchen")
    source_b = PurchaseRequisition.objects.create(
        branch=s["branch"], requester=s["employee"], department=department_b,
        reason="Kitchen supplies", status=PRStatus.APPROVED, currency="UGX",
    )
    source_line = RequisitionItem.objects.create(
        requisition=source_b, item=s["item"], unit=s["unit"],
        quantity=D("8"), destination_store=s["store"],
    )
    first.source_requisitions.add(source_b)
    PurchaseOrderItem.objects.create(
        purchase_order=first, requisition_item=source_line, item=s["item"],
        unit=s["unit"], quantity=D("8"), unit_cost=D("2000"),
        destination_store=s["store"],
    )
    PurchaseOrder.objects.filter(pk=first.pk).update(status=POStatus.ISSUED)
    # Approved quantity, not the original draft demand, drives commitment.
    PurchaseOrderItem.objects.filter(pk=line.pk).update(
        finance_approved_quantity=D("4"), finance_approved_base_quantity=D("4"),
    )
    s["order"](1, D("2"), D("10"), currency="USD")
    s["order"](0, D("5"), D("9999"), status=POStatus.DRAFT)
    s["order"](0, D("5"), D("9999"), status=POStatus.CANCELLED)
    s["order"](1, D("100"), D("7777"), site=s["other"], destination=s["other_store"], buyer=s["outsider"])
    s["order"](1, D("100"), D("5555"), destination=s["other_store"])
    _, missing = s["order"](1, D("1"), D("1"))
    PurchaseOrderItem.objects.filter(pk=missing.pk).update(unit_cost=D("0"))
    before = (PurchaseOrder.objects.count(), PurchaseRequisition.objects.count(), StockLedger.objects.count(), UsageGroup.objects.count())
    report = _report(client, today - timedelta(days=5), today)
    assert before == (PurchaseOrder.objects.count(), PurchaseRequisition.objects.count(), StockLedger.objects.count(), UsageGroup.objects.count())
    spend = report["spend"]
    assert {row["currency"]: row["amount"] for row in spend["by_currency"]} == {
        "UGX": "20000.00", "USD": "20.00",
    }
    assert {(row["label"], row["currency"]): row["amount"] for row in spend["by_department"]} == {
        (s["department"].name, "UGX"): "4000.00", (department_b.name, "UGX"): "16000.00",
        (s["department"].name, "USD"): "20.00",
    }
    for dimension in ("by_department", "by_supplier", "by_period"):
        for total in spend["by_currency"]:
            assert sum((D(row["amount"]) for row in spend[dimension] if row["currency"] == total["currency"]), D("0")) == D(total["amount"])
    assert spend["missing_line_costs"] == 1
    assert spend["excluded_unconfirmed_lines"] == 1
    assert "7777" not in str(report)
    assert "5555" not in str(report)


@pytest.mark.django_db
def test_current_backlog_has_actual_stage_age_and_due_dates_not_historical_filter(purchasing):
    s = purchasing
    now, today = timezone.now(), s["today"]
    client = client_for(s["employee"], "Procurement Manager")
    pending_req = PurchaseRequisition.objects.create(
        branch=s["branch"], requester=s["employee"], department=s["department"],
        reason="Pending review", status=PRStatus.SUBMITTED,
        submitted_at=now - timedelta(days=4),
    )
    ApprovalWorkflow.objects.create(
        requisition=pending_req, approver=s["employee"], stage=1, stage_name="Cost review",
    )
    pending_lpo, _ = s["order"](0, D("3"), D("5"), status=POStatus.PENDING_APPROVAL)
    PurchaseOrder.objects.filter(pk=pending_lpo.pk).update(submitted_for_approval_at=now - timedelta(days=6))
    role, _ = Group.objects.get_or_create(name="Financial Manager")
    PurchaseOrderApprovalWorkflow.objects.create(
        purchase_order=pending_lpo, stage=1, stage_name="Procurement", status=ApprovalStatus.APPROVED,
        approver=s["employee"], decided_at=now - timedelta(days=2),
    )
    PurchaseOrderApprovalWorkflow.objects.create(
        purchase_order=pending_lpo, stage=2, stage_name="Finance review", approver_role=role,
    )
    partial, _ = s["order"](5, D("8"), D("7"), expected_days=1, status=POStatus.PARTIALLY_RECEIVED)
    unknown, _ = s["order"](1, D("1"), D("7"), status=POStatus.ISSUED)
    PurchaseOrder.objects.filter(pk=unknown.pk).update(sent_at=None, expected_date=None)
    closed, _ = s["order"](1, D("1"), D("7"), status=POStatus.RECEIVED)
    other, _ = s["order"](5, D("1"), D("7"), site=s["other"], destination=s["other_store"], buyer=s["outsider"])
    # Historical period excludes every current order; backlog still shows it.
    report = _report(client, today - timedelta(days=40), today - timedelta(days=35))
    assert not report["spend"]["by_currency"]
    assert report["as_of"] == today.isoformat()
    rows = {row["reference"]: row for row in report["bottlenecks"]}
    assert rows[pending_req.requisition_number]["waiting_days"] == 4
    assert rows[pending_req.requisition_number]["past_due"] is None
    assert rows[pending_lpo.lpo_number]["owner"] == "Financial Manager"
    assert rows[pending_lpo.lpo_number]["waiting_days"] == 2
    assert rows[pending_lpo.lpo_number]["due_date"] is None
    assert rows[partial.lpo_number]["stage"] == "Partial delivery"
    assert rows[partial.lpo_number]["waiting_days"] == 5
    assert rows[partial.lpo_number]["past_due"] is True
    assert rows[unknown.lpo_number]["waiting_days"] is None
    assert rows[unknown.lpo_number]["past_due"] is None
    assert closed.lpo_number not in rows
    assert other.lpo_number not in rows
    # Approved demand already covered by a valid active PO is not duplicated.
    assert pending_lpo.requisition.requisition_number not in rows


@pytest.mark.django_db
def test_only_active_scoped_operational_roles_and_valid_dates(purchasing):
    s = purchasing
    client = client_for(s["employee"], "Cost Controller")
    buyer = client_for(s["outsider"], "Procurement Manager")
    assert client.get(URL).status_code == 200
    assert client.get(URL, {"branch": str(s["other"].pk)}).status_code == 403
    assert buyer.get(URL, {"branch": str(s["branch"].pk)}).status_code == 403
    assert client.get(URL, {"date_from": "bad"}).status_code == 400
    assert client.get(URL, {"date_to": (s["today"] + timedelta(days=1)).isoformat()}).status_code == 400
    assert client.get(URL, {"date_from": (s["today"] - timedelta(days=367)).isoformat()}).status_code == 400
    with override_settings(
        AXIS_DEPLOYMENT_PROFILE="combined", AXIS_INDUSTRY_MODULES=("core", "hospitality", "retail_catalogue"),
        AXIS_COMBINED_BRANCH_SECTORS={str(s["branch"].pk): "hospitality"},
    ):
        assert client.get(URL).status_code == 200
        assert buyer.get(URL).status_code == 403
    with override_settings(AXIS_INDUSTRY_MODULES=("hospitality",)):
        assert client.get(URL).status_code == 403
    s["employee"].user.groups.clear()
    assert client.get(URL).status_code == 403
    client_for(s["employee"], "Cost Controller")
    client_for(s["employee"], "System Administrator")
    assert client.get(URL).status_code == 403
