"""Guest records are property-scoped, audited and never create financial postings."""
from datetime import timedelta
import uuid
import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.utils import timezone
from django.core.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.audit_logs.models import AuditLog
from apps.customers.models import Customer
from apps.departments.models import Branch, Department
from apps.employees.models import Employee
from apps.hospitality.models import GuestRegistrationCard, GuestFolio, PropertyGuest, Reservation, Room, RoomType

DIRECTORY = "/api/v1/hospitality-guest-lifecycle/"
STAY = "/api/v1/hospitality-stay-registration/"


@pytest.fixture
def context(db):
    call_command("setup_hotel_roles", verbosity=0)
    a = Branch.objects.create(name="Guest Lifecycle Property A")
    b = Branch.objects.create(name="Guest Lifecycle Property B")
    dept = Department.objects.create(name="Guest Lifecycle Front Office")
    kind = RoomType.objects.create(branch=a, code="STD", name="Standard")
    room = Room.objects.create(branch=a, room_type=kind, number="101", housekeeping_status="inspected")
    def operator(role, name, branch):
        user = get_user_model().objects.create_user(username=name, employee_code="GL-"+name.upper(), password="test-password")
        user.groups.add(Group.objects.get(name=role))
        employee = Employee.objects.create(user=user, branch=branch, department=dept, designation=role)
        client = APIClient()
        client.force_authenticate(user=user)
        return client, employee
    front, front_employee = operator("Receptionist", "gl-front", a)
    manager, manager_employee = operator("Front Office Manager", "gl-manager", a)
    agent, _ = operator("Reservations Agent", "gl-agent", a)
    other, other_employee = operator("Receptionist", "gl-other-front", b)
    cashier, _ = operator("Cashier", "gl-cashier", a)
    customer = Customer.objects.create(name="Registered Guest A", phone="+256700001234", email="guest-a@example.invalid")
    guest = PropertyGuest.objects.create(branch=a, customer=customer, registered_by=front_employee, nationality="Ugandan")
    foreign_customer = Customer.objects.create(name="Foreign property guest")
    PropertyGuest.objects.create(branch=b, customer=foreign_customer, registered_by=other_employee)
    today = timezone.localdate()
    reservation = Reservation.objects.create(branch=a, customer=customer, room=room, reference="GL-A-01",
                                             arrival_date=today, departure_date=today+timedelta(days=2))
    return locals()


def profile(c):
    return DIRECTORY+str(c["customer"].pk)+"/"


def stay(c):
    return STAY+str(c["reservation"].pk)+"/"


def verification(**overrides):
    return dict({"request_id": str(uuid.uuid4()), "expected_revision": 0, "identity_type": "national_id",
                 "identity_verified": True, "guest_acknowledged": True, "special_requests": "Extra pillows"}, **overrides)


def test_guest_directory_search_has_no_hard_100_limit_and_is_property_scoped(context):
    c = context
    rows = [Customer.objects.create(name=f"Registered guest {number:03}") for number in range(110)]
    PropertyGuest.objects.bulk_create([PropertyGuest(branch=c["a"], customer=row, registered_by=c["front_employee"]) for row in rows])
    directory = c["front"].get(DIRECTORY)
    assert directory.status_code == 200
    assert directory.data["count"] == 111 and directory.data["pages"] == 5
    assert directory["Cache-Control"] == "no-store"
    assert c["front"].get(DIRECTORY, {"page": 5}).data["count"] == 111
    search = c["front"].get(DIRECTORY, {"q": "+256700001234"})
    assert [g["id"] for g in search.data["results"]] == [str(c["customer"].pk)]
    assert c["other"].get(profile(c)).status_code == 404
    assert c["front"].get(DIRECTORY+str(c["foreign_customer"].pk)+"/").status_code == 404
    assert c["cashier"].get(DIRECTORY).status_code == 403
    assert c["other"].get(DIRECTORY).data["count"] == 1


def test_guest_profile_history_counts_actual_status_not_invented_stays(context):
    c = context
    Reservation.objects.create(branch=c["a"], customer=c["customer"], room=c["room"], reference="GL-A-HISTORY",
                               arrival_date=c["today"]-timedelta(days=4), departure_date=c["today"]-timedelta(days=2),
                               status=Reservation.STATUS_CHECKED_OUT)
    response = c["agent"].get(profile(c))
    assert response.status_code == 200
    assert response.data["counts"] == {"total": 2, "completed": 1, "active": 0, "upcoming": 1}
    assert {x["reference"] for x in response.data["stays"]} == {"GL-A-01", "GL-A-HISTORY"}
    assert all(x["registration_revision"] is None for x in response.data["stays"])


def test_guest_preferences_are_property_specific_with_stale_write_and_vip_controls(context):
    c = context
    version = c["front"].get(profile(c)).data["guest"]["version"]
    change = {"expected_version": version, "preferences": "Extra pillows", "reason": "Guest requested pillows"}
    assert c["agent"].post(profile(c), dict(change, vip=True), format="json").status_code == 403
    saved = c["front"].post(profile(c), change, format="json")
    assert saved.status_code == 200 and saved.data["preferences"] == "Extra pillows"
    assert c["manager"].post(profile(c), dict(change, vip=True), format="json").status_code == 400
    change.update(expected_version=saved.data["version"], vip=True)
    result = c["manager"].post(profile(c), change, format="json")
    assert result.status_code == 200 and result.data["vip"] is True
    assert c["other"].post(profile(c), change, format="json").status_code == 404
    assert c["front"].get(DIRECTORY, {"vip_only": "true"}).data["count"] == 1
    assert AuditLog.objects.filter(action="guest_preferences_updated", entity_id=str(c["guest"].pk)).count() == 2
    assert not AuditLog.objects.filter(action="guest_preferences_updated", metadata__has_key="preferences").exists()


def test_registration_requires_staff_verification_and_is_immutable_idempotent(context):
    c = context
    assert c["front"].get(stay(c)).data["can_capture"] is True
    assert c["agent"].get(stay(c)).data["can_capture"] is False
    assert c["agent"].post(stay(c), verification(), format="json").status_code == 403
    assert c["other"].get(stay(c)).status_code == 404
    assert c["other"].post(stay(c), verification(), format="json").status_code == 404
    assert c["front"].post(stay(c), verification(identity_verified=False), format="json").status_code == 400
    assert c["front"].post(stay(c), verification(guest_acknowledged=False), format="json").status_code == 400
    assert c["front"].post(stay(c), verification(document_number="should-not-be-collected"), format="json").status_code == 400
    draft = verification()
    first = c["front"].post(stay(c), draft, format="json")
    assert first.status_code == 201, first.data
    assert first.data["latest"]["revision"] == 1
    assert first.data["latest"]["verified_by"] == c["front_employee"].user.username
    assert first.data["latest"]["matches_current_booking"] is True
    assert c["front"].post(stay(c), draft, format="json").status_code == 200
    assert c["front"].post(stay(c), dict(draft, special_requests="Changed"), format="json").status_code == 400
    assert GuestRegistrationCard.objects.count() == 1
    assert AuditLog.objects.filter(action="guest_registration_verified").count() == 1
    card = GuestRegistrationCard.objects.get()
    assert str(card.property_guest_id) == str(c["guest"].pk)
    assert "document_number" not in card.snapshot
    card.special_requests = "Tampered"
    with pytest.raises(ValidationError):
        card.save()
    c["reservation"].refresh_from_db()
    c["room"].refresh_from_db()
    assert c["reservation"].status == "reserved" and c["room"].status == "vacant"
    assert GuestFolio.objects.count() == 0


def test_manager_correction_preserves_original_and_rejects_stale_or_ineligible_request(context):
    c = context
    first = c["front"].post(stay(c), verification(), format="json")
    assert first.status_code == 201
    # Existing native reservation changes do not rewrite historic card evidence.
    Reservation.objects.filter(pk=c["reservation"].pk).update(departure_date=c["today"]+timedelta(days=3))
    assert c["front"].get(stay(c)).data["latest"]["matches_current_booking"] is False
    correction = verification(expected_revision=1, correction_reason="Guest approved extended stay", identity_type="passport")
    assert c["front"].post(stay(c), correction, format="json").status_code == 403
    assert c["manager"].post(stay(c), verification(expected_revision=1), format="json").status_code == 400
    corrected = c["manager"].post(stay(c), correction, format="json")
    assert corrected.status_code == 201, corrected.data
    assert corrected.data["latest"]["revision"] == 2
    assert corrected.data["latest"]["matches_current_booking"] is True
    assert GuestRegistrationCard.objects.filter(revision=1).get().snapshot["departure_date"] == (c["today"]+timedelta(days=2)).isoformat()
    assert c["manager"].post(stay(c), verification(expected_revision=1, correction_reason="Outdated revision"), format="json").status_code == 400
    Reservation.objects.filter(pk=c["reservation"].pk).update(status=Reservation.STATUS_CHECKED_OUT)
    read = c["manager"].get(stay(c))
    assert read.data["latest"]["revision"] == 2 and not read.data["can_correct"]
    assert c["manager"].post(stay(c), verification(expected_revision=2, correction_reason="After checkout correction"), format="json").status_code == 400


def test_future_registration_does_not_falsely_record_identity(context):
    c = context
    Reservation.objects.filter(pk=c["reservation"].pk).update(arrival_date=c["today"]+timedelta(days=1))
    assert not c["front"].get(stay(c)).data["can_capture"]
    assert c["front"].post(stay(c), verification(), format="json").status_code == 400
    assert GuestRegistrationCard.objects.count() == 0
