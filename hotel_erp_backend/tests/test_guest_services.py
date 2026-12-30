"""Guest-service queue access, duplicate protection and shift handover."""
from datetime import timedelta
import uuid

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APIClient

from apps.customers.models import Customer
from apps.departments.models import Branch, Department
from apps.employees.models import Employee
from apps.hospitality.models import (
    GuestFolio, GuestServiceEvent, GuestServiceHandover, GuestServiceRequest,
    Reservation, Room, RoomType,
)

QUEUE = "/api/v1/hospitality-guest-services/"
HANDOVER = "/api/v1/hospitality-guest-service-handovers/"


@pytest.fixture
def setup(db):
    call_command("setup_hotel_roles", verbosity=0)
    branch = Branch.objects.create(name="Guest Service Property")
    other = Branch.objects.create(name="Other Guest Service Property")
    department = Department.objects.create(name="Guest Service Operations")
    def operator(role, name, property=branch):
        user = get_user_model().objects.create_user(username=name, employee_code=name.upper(), password="test-password")
        user.groups.add(Group.objects.get(name=role))
        employee = Employee.objects.create(user=user, branch=property, department=department, designation=role)
        client = APIClient()
        client.force_authenticate(user=user)
        return client, employee
    reception, receptionist = operator("Receptionist", "gs-reception")
    manager, front_manager = operator("Front Office Manager", "gs-manager")
    housekeeping, hk_staff = operator("Housekeeping Supervisor", "gs-housekeeping")
    engineering, _ = operator("Engineering Supervisor", "gs-engineering")
    laundry, _ = operator("Laundry Supervisor", "gs-laundry")
    gm, _ = operator("General Manager", "gs-gm")
    foreign, _ = operator("Receptionist", "gs-other", other)
    cashier, _ = operator("Cashier", "gs-cashier")
    kind = RoomType.objects.create(branch=branch, code="STD", name="Standard")
    room = Room.objects.create(branch=branch, room_type=kind, number="101", status="occupied", housekeeping_status="inspected")
    customer = Customer.objects.create(name="Test registered guest", phone="+256700004321", email="guest@example.invalid")
    today = timezone.localdate()
    reservation = Reservation.objects.create(branch=branch, customer=customer, room=room, reference="GS-STAY-01",
                                             arrival_date=today, departure_date=today+timedelta(days=3),
                                             status="checked_in", checked_in_at=timezone.now(), checked_in_by=receptionist)
    return locals()


def new_request(c, **extra):
    return dict({"operation_id": str(uuid.uuid4()), "reservation": str(c["reservation"].pk),
                 "category": "housekeeping", "department": "housekeeping", "subject": "Additional towels",
                 "instructions": "Deliver two towels", "priority": "normal"}, **extra)


def action(client, row, command, note="", **extra):
    body = dict({"operation_id": str(uuid.uuid4()), "expected_revision": row["revision"], "action": command, "note": note}, **extra)
    return client.post(QUEUE+row["id"]+"/", body, format="json")


def test_create_is_property_scoped_and_idempotent(setup, settings):
    c = setup
    request = new_request(c)
    assert c["foreign"].post(QUEUE, request, format="json").status_code == 404
    assert c["housekeeping"].post(QUEUE, request, format="json").status_code == 403
    assert c["cashier"].get(QUEUE).status_code == 403
    assert c["reception"].post(QUEUE, dict(request, branch=str(c["other"].pk)), format="json").status_code == 400
    first = c["reception"].post(QUEUE, request, format="json")
    assert first.status_code == 201, first.data
    row = first.data
    assert first["Cache-Control"] == "no-store"
    assert row["department"] == "housekeeping" and row["revision"] == 1
    assert c["reception"].post(QUEUE, request, format="json").data["id"] == row["id"]
    assert c["reception"].post(QUEUE, dict(request, subject="Changed"), format="json").status_code == 400
    assert c["foreign"].get(QUEUE).data["count"] == 0
    assert c["foreign"].get(QUEUE+row["id"]+"/").status_code == 404
    assert c["engineering"].get(QUEUE+row["id"]+"/").status_code == 404
    assert c["gm"].get(QUEUE).data["count"] == 1
    assert c["gm"].post(QUEUE, new_request(c), format="json").status_code == 403
    dept = c["housekeeping"].get(QUEUE).data["results"][0]
    assert dept["room"] == "101" and "guest" not in dept and "reservation_reference" not in dept
    assert "phone" not in dept and "email" not in dept
    assert c["housekeeping"].get(QUEUE+"stays/").status_code == 403
    assert c["reception"].get(QUEUE+"stays/", {"q": "101"}).data["results"][0]["reference"] == "GS-STAY-01"
    assert GuestServiceRequest.objects.count() == GuestServiceEvent.objects.count() == 1
    assert GuestFolio.objects.count() == 0
    settings.AXIS_INDUSTRY_MODULES = ("core", "retail_catalogue")
    assert c["reception"].get(QUEUE).status_code == 404


def test_department_claim_resolution_and_immutable_record(setup):
    c = setup
    row = c["reception"].post(QUEUE, new_request(c), format="json").data
    assert action(c["reception"], row, "claim").status_code == 403
    assert action(c["gm"], row, "claim").status_code == 403
    claimed = action(c["housekeeping"], row, "claim")
    assert claimed.status_code == 200, claimed.data
    claimed = claimed.data
    assert claimed["status"] == "in_progress" and claimed["revision"] == 2
    assert claimed["started_at"] and claimed["response_minutes"] >= 0
    assert action(c["housekeeping"], row, "claim").status_code == 400
    assert action(c["housekeeping"], claimed, "resolve").status_code == 400
    assert action(c["reception"], claimed, "resolve", "Not authorized").status_code == 403
    close = {"operation_id": str(uuid.uuid4()), "expected_revision": 2, "action": "resolve", "note": "Two towels delivered and acknowledged."}
    resolved = c["housekeeping"].post(QUEUE+row["id"]+"/", close, format="json")
    assert resolved.status_code == 200, resolved.data
    assert resolved.data["status"] == "resolved" and resolved.data["closed_at"]
    assert len(resolved.data["events"]) == 3
    assert c["housekeeping"].post(QUEUE+row["id"]+"/", close, format="json").status_code == 200
    assert GuestServiceEvent.objects.count() == 3
    assert c["reception"].get(QUEUE).data["count"] == 0
    assert c["reception"].get(QUEUE, {"status": "resolved"}).data["count"] == 1
    assert action(c["manager"], resolved.data, "cancel", "Closed").status_code == 403
    event = GuestServiceEvent.objects.first()
    event.note = "Changed"
    with pytest.raises(ValidationError):
        event.save()
    with pytest.raises(ValidationError):
        event.delete()
    c["reservation"].refresh_from_db()
    c["room"].refresh_from_db()
    assert c["reservation"].status == "checked_in" and c["room"].status == "occupied"
    assert GuestFolio.objects.count() == 0


def test_complaint_escalation_reassignment_and_overdue_filter(setup):
    c = setup
    row = c["reception"].post(QUEUE, new_request(c, category="complaint", subject="Air conditioning concern"), format="json").data
    assert action(c["reception"], row, "reassign", "Requires engineering", department="engineering").status_code == 403
    claimed = action(c["housekeeping"], row, "claim").data
    escalated = action(c["reception"], claimed, "escalate", "Guest reported continued discomfort")
    assert escalated.status_code == 200
    assert c["reception"].get(QUEUE, {"status": "urgent"}).data["count"] == 1
    reassigned = action(c["manager"], escalated.data, "reassign", "Engineering inspection needed", department="engineering")
    assert reassigned.status_code == 200, reassigned.data
    assert reassigned.data["status"] == "open" and reassigned.data["assigned_to"] is None
    assert c["housekeeping"].get(QUEUE).data["count"] == 0
    visible = c["engineering"].get(QUEUE+row["id"]+"/").data
    assert len(visible["events"]) == 1 and visible["events"][0]["action"] == "reassign"
    GuestServiceRequest.objects.filter(pk=row["id"]).update(due_at=timezone.now()-timedelta(minutes=1))
    assert c["engineering"].get(QUEUE, {"status": "overdue"}).data["count"] == 1
    assert c["manager"].get(QUEUE).data["counts"]["overdue"] == 1


def test_wake_up_and_luggage_are_manual_tasks_with_required_details(setup):
    c = setup
    wake = new_request(c, category="wake_up", department="front_office", subject="Wake-up call")
    assert c["reception"].post(QUEUE, wake, format="json").status_code == 400
    assert c["reception"].post(QUEUE, dict(wake, due_at=(timezone.now()-timedelta(minutes=1)).isoformat()), format="json").status_code == 400
    wake["due_at"] = (timezone.now()+timedelta(hours=3)).isoformat()
    created = c["reception"].post(QUEUE, wake, format="json")
    assert created.status_code == 201, created.data
    claimed = action(c["reception"], created.data, "claim")
    assert claimed.status_code == 200
    assert action(c["reception"], claimed.data, "resolve", "Called").status_code == 400
    GuestServiceRequest.objects.filter(pk=created.data["id"]).update(due_at=timezone.now()-timedelta(minutes=1))
    assert action(c["reception"], claimed.data, "resolve", "Called room; guest answered").status_code == 200
    luggage = new_request(c, category="luggage", department="front_office", subject="Bring bags to reception")
    assert c["reception"].post(QUEUE, luggage, format="json").status_code == 400
    luggage["luggage_pieces"] = 3
    assert c["reception"].post(QUEUE, luggage, format="json").data["luggage_pieces"] == 3
    Reservation.objects.filter(pk=c["reservation"].pk).update(status="checked_out")
    assert c["reception"].post(QUEUE, new_request(c), format="json").status_code == 404


def test_handover_snapshots_all_pending_and_requires_independent_acknowledgement(setup):
    c = setup
    row = c["reception"].post(QUEUE, new_request(c), format="json").data
    command = {"operation_id": str(uuid.uuid4()), "note": "Follow up before breakfast"}
    result = c["reception"].post(HANDOVER, command, format="json")
    assert result.status_code == 201, result.data
    handover = result.data
    assert len(handover["outstanding"]) == 1 and handover["outstanding"][0]["id"] == row["id"]
    assert c["reception"].post(HANDOVER, command, format="json").status_code == 200
    assert c["manager"].post(HANDOVER, {"operation_id": str(uuid.uuid4())}, format="json").status_code == 400
    assert c["housekeeping"].get(HANDOVER).status_code == 403
    path = HANDOVER+handover["id"]+"/acknowledge/"
    assert c["reception"].post(path, {}, format="json").status_code == 403
    assert c["foreign"].post(path, {}, format="json").status_code == 404
    assert c["gm"].post(path, {}, format="json").status_code == 403
    assert action(c["manager"], row, "cancel", "Guest withdrew request").status_code == 200
    acknowledged = c["manager"].post(path, {}, format="json")
    assert acknowledged.status_code == 200, acknowledged.data
    assert acknowledged.data["acknowledged_by"] == c["front_manager"].user.username
    assert acknowledged.data["outstanding"][0]["status"] == "open"
    assert c["manager"].post(path, {}, format="json").status_code == 200
    assert c["reception"].post(HANDOVER, {"operation_id": str(uuid.uuid4())}, format="json").status_code == 201
    assert GuestServiceHandover.objects.count() == 2


def test_server_pagination_keeps_every_outstanding_record(setup):
    c = setup
    GuestServiceRequest.objects.bulk_create([
        GuestServiceRequest(reservation=c["reservation"], category="other", department="front_office",
                            subject=f"Request {i:03}", due_at=timezone.now()+timedelta(minutes=i+1),
                            created_by=c["receptionist"])
        for i in range(53)
    ])
    data = c["reception"].get(QUEUE, {"page": 3}).data
    assert data["count"] == 53 and data["pages"] == 3 and len(data["results"]) == 3
    assert c["housekeeping"].get(QUEUE).data["count"] == 0
    assert c["reception"].get(QUEUE, {"q": "Request 052"}).data["count"] == 1
    snapshot = c["reception"].post(HANDOVER, {"operation_id": str(uuid.uuid4())}, format="json")
    assert snapshot.status_code == 201 and len(snapshot.data["outstanding"]) == 53
