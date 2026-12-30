"""Property-scoped REST and booking integrity smoke tests."""
from datetime import date, timedelta
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from rest_framework.test import APIClient
import pytest
from apps.departments.models import Branch, Department
from apps.employees.models import Employee
from apps.customers.models import Customer
from apps.hospitality.models import POSCheck, POSOrderLine, PropertyGuest, Reservation, Room, RoomType
from apps.inventory.models import StoreLocation
from apps.materials_control.models import OutletAssignment


@pytest.fixture
def operational_context(db):
    call_command("setup_hotel_roles", verbosity=0)
    a = Branch.objects.create(name="PMS API Property A")
    b = Branch.objects.create(name="PMS API Property B")
    department = Department.objects.create(name="Hospitality Operations")
    guest = Customer.objects.create(name="Hotel API Test Guest")
    rt_a = RoomType.objects.create(branch=a, code="STD", name="Standard")
    rt_b = RoomType.objects.create(branch=b, code="STD", name="Standard")
    room_a = Room.objects.create(branch=a, room_type=rt_a, number="201")
    room_b = Room.objects.create(branch=b, room_type=rt_b, number="201")
    outlet_a = StoreLocation.objects.create(branch=a, name="API Bar")
    outlet_b = StoreLocation.objects.create(branch=b, name="Other Hotel Bar")
    def staff(role, name, branch):
        user = get_user_model().objects.create_user(
            username=name, employee_code="API-" + name.upper(), password="test-password",
        )
        user.groups.add(Group.objects.get(name=role))
        person = Employee.objects.create(
            user=user, branch=branch, department=department, designation=role,
        )
        client = APIClient()
        client.force_authenticate(user=user)
        return client, person
    front, front_person = staff("Receptionist", "reception-api", a)
    PropertyGuest.objects.create(branch=a, customer=guest, registered_by=front_person)
    other, _ = staff("Receptionist", "other-front-api", b)
    bartender, bar_person = staff("Bartender", "bartender-api", a)
    OutletAssignment.objects.create(employee=bar_person, outlet=outlet_a, is_active=True)
    return locals()


@pytest.mark.django_db
def test_reservations_are_isolated_and_reject_overbooking(operational_context):
    c = operational_context
    endpoint = "/api/v1/hospitality-reservations/"
    payload = {
        "branch": str(c["a"].pk), "room": str(c["room_a"].pk),
        "customer": str(c["guest"].pk), "reference": "PMS-API-001",
        "arrival_date": "2026-12-01", "departure_date": "2026-12-04",
    }
    first = c["front"].post(endpoint, payload, format="json")
    assert first.status_code == 201, first.data
    assert c["other"].get(endpoint).data["count"] == 0
    conflicting = c["front"].post(endpoint, dict(payload, reference="PMS-API-002"), format="json")
    assert conflicting.status_code == 400, conflicting.data
    cross = c["front"].post(endpoint, dict(payload, room=str(c["room_b"].pk), reference="PMS-API-003"), format="json")
    assert cross.status_code == 400
    available = c["front"].get(endpoint + "availability/", {"arrival": "2026-12-02", "departure": "2026-12-03"})
    assert available.status_code == 200
    assert str(c["room_a"].pk) not in {row["id"] for row in available.data}


@pytest.mark.django_db
def test_pos_checks_require_assigned_outlet_and_disallow_room_charge(operational_context):
    c = operational_context
    endpoint = "/api/v1/hospitality-pos-checks/"
    wrong = c["bartender"].post(endpoint, {
        "branch": str(c["a"].pk), "outlet": str(c["outlet_b"].pk), "reference": "BAR-UNASSIGNED",
    }, format="json")
    assert wrong.status_code == 403
    outlet_list = c["bartender"].get(endpoint + "outlets/")
    assert outlet_list.status_code == 200
    assert [row["id"] for row in outlet_list.data] == [str(c["outlet_a"].pk)]
    assert c["front"].get(endpoint + "outlets/").data == []
    created = c["bartender"].post(endpoint, {
        "branch": str(c["a"].pk), "outlet": str(c["outlet_a"].pk), "reference": "BAR-001",
    }, format="json")
    assert created.status_code == 201, created.data
    assert created.data["status"] == "open"
    assert c["bartender"].patch(endpoint + str(created.data["id"]) + "/", {"status": "settled"}, format="json").status_code == 405
    front_response = c["front"].get(endpoint)
    assert front_response.status_code == 200
    assert front_response.data["count"] == 0  # Property-scoped and not assigned to the outlet
    assert POSCheck.objects.get(reference="BAR-001").status == "open"
    reservation = Reservation.objects.create(
        branch=c["a"], customer=c["guest"], room=c["room_a"], reference="ROOM-POS-001",
        arrival_date=date(2026, 12, 1), departure_date=date(2026, 12, 4),
    )
    blocked = c["bartender"].post(endpoint, {
        "branch": str(c["a"].pk), "outlet": str(c["outlet_a"].pk), "reference": "BAR-ROOM",
        "reservation": str(reservation.pk),
    }, format="json")
    assert blocked.status_code == 400


@pytest.mark.django_db
def test_inventory_ten_roles_remain_distinct_from_erp_hr_and_hospitality(operational_context):
    from apps.accounts.role_templates import (
        ROLE_SPECS, MATERIALS_CONTROL_ROLE_NAMES, HOSPITALITY_ROLE_SPECS,
    )
    assert len(MATERIALS_CONTROL_ROLE_NAMES) == 10
    assert len(ROLE_SPECS) == 12
    expected_hospitality = {
        "Receptionist", "Reservations Agent", "Front Office Manager",
        "Housekeeper", "Housekeeping Supervisor", "Bartender", "Waiter",
        "Cashier", "Bar Supervisor", "F&B Manager", "Chef",
        "Engineering Supervisor", "Laundry Supervisor", "Minibar Supervisor",
        "Banquet & Events Supervisor", "Recreation Supervisor",
    }
    assert set(HOSPITALITY_ROLE_SPECS) == expected_hospitality
    assert set(Group.objects.filter(name__in=expected_hospitality).values_list("name", flat=True)) == expected_hospitality
    assert not expected_hospitality.intersection(ROLE_SPECS)

@pytest.mark.django_db
def test_property_guest_registration_scoped_and_required_for_booking(operational_context):
    c = operational_context
    register = "/api/v1/hospitality-guests/register/"
    created = c["front"].post(register, {"name": "Guest Only In A", "phone": "+256700001234"}, format="json")
    assert created.status_code == 201, created.data
    assert c["front"].get("/api/v1/hospitality-guests/").data["count"] == 2
    assert c["other"].get("/api/v1/hospitality-guests/").data["count"] == 0
    booking = {
        "branch": str(c["b"].pk), "room": str(c["room_b"].pk),
        "customer": created.data["id"], "reference": "CROSS-GUEST-BLOCK",
        "arrival_date": "2026-12-11", "departure_date": "2026-12-12",
    }
    response = c["other"].post("/api/v1/hospitality-reservations/", booking, format="json")
    assert response.status_code == 400
    assert not PropertyGuest.objects.filter(branch=c["b"], customer_id=created.data["id"]).exists()


@pytest.mark.django_db
def test_pos_draft_order_line_pricing_idempotency_and_outlet_scope(operational_context):
    from decimal import Decimal
    from apps.materials_control.models import Recipe
    c = operational_context
    recipe = Recipe.objects.create(
        name="POS API Fresh Juice", outlet=c["outlet_a"],
        yield_quantity=Decimal("1.0000"), target_food_cost_percent=Decimal("30.00"),
        selling_price=Decimal("12000.00"), status=Recipe.STATUS_PUBLISHED,
    )
    check_result = c["bartender"].post("/api/v1/hospitality-pos-checks/", {
        "branch": str(c["a"].pk), "outlet": str(c["outlet_a"].pk),
        "reference": "POS-DRAFT-2026",
    }, format="json")
    assert check_result.status_code == 201, check_result.data
    pk = check_result.data["id"]
    url = f"/api/v1/hospitality-pos-checks/{pk}/add-line/"
    line = {"recipe": str(recipe.pk), "quantity": "2.5000", "client_reference": "tap-001"}
    created = c["bartender"].post(url, line, format="json")
    assert created.status_code == 201, created.data
    assert Decimal(created.data["line_total"]) == Decimal("30000.00")
    repeat = c["bartender"].post(url, line, format="json")
    assert repeat.status_code == 201
    assert POSOrderLine.objects.filter(pos_check_id=pk).count() == 1
    altered = c["bartender"].post(url, {**line, "quantity": "3"}, format="json")
    assert altered.status_code == 400
    assert c["bartender"].post(url, {**line, "quantity": "-1", "client_reference": "tap-002"}, format="json").status_code == 400
    assert c["other"].get(f"/api/v1/hospitality-pos-checks/{pk}/").status_code in (403, 404)
    assert POSOrderLine.objects.get(pos_check_id=pk).unit_price_snapshot == Decimal("12000.00")
    assert c["bartender"].get(f"/api/v1/hospitality-pos-checks/{pk}/lines/").status_code == 200


@pytest.mark.django_db
def test_priced_reservation_uses_approved_rate_and_checkin_opens_folio(operational_context):
    from django.utils import timezone
    from apps.hospitality.models import RoomRatePlan, StayRateAgreement, GuestFolio, AccommodationNight
    from apps.finance.ledger_models import LedgerJournal
    c = operational_context
    fm, finance = c["staff"]("Financial Manager", "price-api-finance", c["a"])
    today = timezone.localdate()
    end = today+timedelta(days=2)
    plan = RoomRatePlan.objects.create(room_type=c["rt_a"], name="Approved double",
        gross="118000", tax_rate="18", valid_from=today, valid_to=end, created_by=finance)
    root = "/api/v1/hospitality-reservations/"
    params = dict(room=str(c["room_a"].pk),arrival=today.isoformat(),departure=end.isoformat())
    rates = c["front"].get(root+"eligible-rates/", params)
    assert rates.status_code == 200, rates.data
    assert rates.data[0]["id"] == str(plan.pk)
    assert rates.data[0]["total"] == "236000.00"
    assert c["other"].get(root+"eligible-rates/", params).status_code == 400
    v=dict(branch=str(c["a"].pk), room=params["room"], customer=str(c["guest"].pk),
           reference="QA-PRICED-STAY", arrival_date=params["arrival"], departure_date=params["departure"],
           rate_plan=str(plan.pk), expected_gross="118000", expected_tax_rate="18", rate_evidence="Guest accepted approved room rate")
    wrong=c["front"].post(root,dict(v,expected_gross="1000"),format="json")
    assert wrong.status_code==400,wrong.data
    assert not Reservation.objects.filter(reference=v["reference"]).exists()
    over=c["front"].post(root,dict(v,adults=5),format="json")
    assert over.status_code==400,over.data
    result=c["front"].post(root,v,format="json")
    assert result.status_code==201,result.data
    assert result.data["has_agreement"] is True
    res=Reservation.objects.get(pk=result.data["id"])
    assert str(StayRateAgreement.objects.get(reservation=res).gross)=="118000.00"
    assert not GuestFolio.objects.filter(reservation=res).exists()
    c["room_a"].housekeeping_status="inspected";c["room_a"].save()
    ci=c["front"].post(root+str(res.pk)+"/check-in/",{},format="json")
    assert ci.status_code==200,ci.data
    folio=GuestFolio.objects.get(reservation=res)
    assert ci.data["folio_id"]==str(folio.pk)
    assert not AccommodationNight.objects.filter(folio=folio).exists()
    assert LedgerJournal.objects.filter(branch=c["a"]).count()==0
    assert c["front"].post(root+str(res.pk)+"/check-in/",{},format="json").status_code==400
    again=c["front"].post("/api/v1/hospitality-folios/open/",{"reservation":str(res.pk)},format="json")
    assert again.data["id"]==str(folio.pk)

@pytest.mark.django_db
def test_future_availability_after_occupied_stay_but_not_overstay(operational_context):
    from django.utils import timezone
    c=operational_context
    today=timezone.localdate()
    end=today+timedelta(days=2)
    r=Reservation.objects.create(branch=c["a"],room=c["room_a"],customer=c["guest"],
        reference="FUTURE-AVAILABILITY",arrival_date=today,departure_date=end,status=Reservation.STATUS_CHECKED_IN)
    c["room_a"].status=Room.STATUS_OCCUPIED;c["room_a"].save()
    root="/api/v1/hospitality-reservations/availability/"
    def available(arrival,departure):
        response=c["front"].get(root,{"arrival":arrival.isoformat(),"departure":departure.isoformat()})
        assert response.status_code==200,response.data
        return {row["id"] for row in response.data}
    assert str(c["room_a"].pk) not in available(today,end)
    assert str(c["room_a"].pk) in available(end,end+timedelta(days=1))
    r.departure_date=today;r.save()
    assert str(c["room_a"].pk) not in available(end,end+timedelta(days=1))


@pytest.mark.django_db
def test_checked_in_room_is_occupied_and_double_checkin_is_blocked(operational_context):
    from django.utils import timezone
    c = operational_context
    c["room_a"].housekeeping_status = "inspected"
    c["room_a"].save()
    today = timezone.localdate()
    booking = Reservation.objects.create(
        branch=c["a"], room=c["room_a"], customer=c["guest"],
        reference="CHECKIN-PHASE1E",
        arrival_date=today, departure_date=today + timedelta(days=2),
    )
    endpoint = f"/api/v1/hospitality-reservations/{booking.pk}/check-in/"
    result = c["front"].post(endpoint, {}, format="json")
    assert result.status_code == 200, result.data
    booking.refresh_from_db()
    c["room_a"].refresh_from_db()
    assert booking.status == Reservation.STATUS_CHECKED_IN
    assert booking.checked_in_by_id == c["front_person"].pk
    assert booking.checked_in_at
    assert c["room_a"].status == Room.STATUS_OCCUPIED
    assert c["front"].post(endpoint, {}, format="json").status_code == 400
    assert c["other"].post(endpoint, {}, format="json").status_code == 404
    assert c["front"].post(
        f"/api/v1/hospitality-reservations/{booking.pk}/cancel/", {}, format="json",
    ).status_code == 400


@pytest.mark.django_db
def test_dirty_room_cannot_be_checked_in_and_reservation_can_be_cancelled(operational_context):
    from django.utils import timezone
    c = operational_context
    today = timezone.localdate()
    booking = Reservation.objects.create(
        branch=c["a"], room=c["room_a"], customer=c["guest"],
        reference="CANCEL-PHASE1E",
        arrival_date=today, departure_date=today + timedelta(days=1),
    )
    endpoint = f"/api/v1/hospitality-reservations/{booking.pk}/"
    assert c["front"].post(endpoint + "check-in/", {}, format="json").status_code == 400
    cancelled = c["front"].post(endpoint + "cancel/", {}, format="json")
    assert cancelled.status_code == 200, cancelled.data
    assert cancelled.data["status"] == "cancelled"
    assert c["front"].post(endpoint + "cancel/", {}, format="json").status_code == 400
    assert c["room_a"].status == Room.STATUS_VACANT


@pytest.mark.django_db
def test_supervisor_void_preserves_price_and_requires_reason(operational_context):
    from decimal import Decimal
    from apps.materials_control.models import Recipe
    c = operational_context
    user = get_user_model().objects.create_user(
        username="bar-supervisor-api", employee_code="API-BAR-SUP",
        password="test-password",
    )
    user.groups.add(Group.objects.get(name="Bar Supervisor"))
    supervisor = Employee.objects.create(
        user=user, branch=c["a"], department=c["department"], designation="Bar Supervisor",
    )
    OutletAssignment.objects.create(employee=supervisor, outlet=c["outlet_a"])
    client = APIClient()
    client.force_authenticate(user=user)
    recipe = Recipe.objects.create(
        name="Phase 1E lemonade", outlet=c["outlet_a"],
        yield_quantity=Decimal("1.0000"), target_food_cost_percent=Decimal("25.00"),
        selling_price=Decimal("10000.00"), status=Recipe.STATUS_PUBLISHED,
    )
    opened = c["bartender"].post("/api/v1/hospitality-pos-checks/", {
        "branch": str(c["a"].pk), "outlet": str(c["outlet_a"].pk), "reference": "POS-VOID-TEST",
    }, format="json")
    assert opened.status_code == 201
    endpoint = f"/api/v1/hospitality-pos-checks/{opened.data['id']}/"
    line = c["bartender"].post(endpoint + "add-line/", {
        "recipe": str(recipe.pk), "quantity": "2", "client_reference": "first-tap",
    }, format="json")
    assert line.status_code == 201
    payload = {"line": line.data["id"], "reason": "Customer cancelled item"}
    assert c["bartender"].post(endpoint + "void-line/", payload, format="json").status_code == 403
    assert client.post(endpoint + "void-line/", {"line": line.data["id"], "reason": "No"}, format="json").status_code == 400
    voided = client.post(endpoint + "void-line/", payload, format="json")
    assert voided.status_code == 200, voided.data
    original = POSOrderLine.objects.get(pk=line.data["id"])
    assert original.voided_by_id == supervisor.pk
    assert original.void_reason == payload["reason"]
    assert original.line_total == Decimal("20000.00")
    assert client.post(endpoint + "void-line/", payload, format="json").status_code == 400

@pytest.mark.django_db
def test_folio_requires_checkin_and_is_single_per_reservation(operational_context):
    from django.utils import timezone
    from apps.hospitality.models import GuestFolio
    c = operational_context
    current = timezone.localdate()
    booking = Reservation.objects.create(
        branch=c["a"],room=c["room_a"],customer=c["guest"],reference="FOLIO-1F",
        arrival_date=current,departure_date=current + timedelta(days=2),
    )
    url="/api/v1/hospitality-folios/open/"
    assert c["front"].post(url,{"reservation":str(booking.pk)},format="json").status_code==400
    c["room_a"].housekeeping_status="inspected"
    c["room_a"].save()
    checked=c["front"].post(f"/api/v1/hospitality-reservations/{booking.pk}/check-in/",{},format="json")
    assert checked.status_code==200,checked.data
    one=c["front"].post(url,{"reservation":str(booking.pk)},format="json")
    assert one.status_code==200,one.data
    assert one.data["balance"] is None
    two=c["front"].post(url,{"reservation":str(booking.pk)},format="json")
    assert two.status_code==200
    assert one.data["id"]==two.data["id"]
    assert GuestFolio.objects.filter(reservation=booking).count()==1
    assert c["other"].get("/api/v1/hospitality-folios/").data["count"]==0
    assert c["other"].post(url,{"reservation":str(booking.pk)},format="json").status_code==400
    assert c["bartender"].post(url,{"reservation":str(booking.pk)},format="json").status_code==403


@pytest.mark.django_db
def test_cashier_sessions_require_assigned_outlet_and_single_open_shift(operational_context):
    from apps.hospitality.models import CashierSession
    c=operational_context
    user=get_user_model().objects.create_user(username="phase-1f-cashier",employee_code="API-1F-CASH",password="test-password")
    user.groups.add(Group.objects.get(name="Cashier"))
    employee=Employee.objects.create(user=user,branch=c["a"],department=c["department"],designation="Cashier")
    OutletAssignment.objects.create(employee=employee,outlet=c["outlet_a"])
    api=APIClient()
    api.force_authenticate(user=user)
    url="/api/v1/hospitality-cashier-sessions/open/"
    assert c["bartender"].post(url,{"outlet":str(c["outlet_a"].pk),"opening_float":"0"},format="json").status_code==403
    assert api.post(url,{"outlet":str(c["outlet_b"].pk),"opening_float":"0"},format="json").status_code==403
    assert api.post(url,{"outlet":str(c["outlet_a"].pk),"opening_float":"-5"},format="json").status_code==400
    opened=api.post(url,{"outlet":str(c["outlet_a"].pk),"opening_float":"50000.00"},format="json")
    assert opened.status_code==201,opened.data
    assert opened.data["status"]=="open"
    assert opened.data["opening_float"]=="50000.00"
    assert api.post(url,{"outlet":str(c["outlet_a"].pk),"opening_float":"0"},format="json").status_code==400
    assert CashierSession.objects.filter(cashier=employee,status="open").count()==1
    assert api.get("/api/v1/hospitality-cashier-sessions/").data["count"]==1
    assert c["other"].get("/api/v1/hospitality-cashier-sessions/").status_code==403
    assert api.patch("/api/v1/hospitality-cashier-sessions/"+opened.data["id"]+"/",{"status":"closed"},format="json").status_code==405


@pytest.mark.django_db
def test_cashier_closing_records_count_without_financial_posting(operational_context):
    from apps.hospitality.models import CashierSession
    c = operational_context
    user = get_user_model().objects.create_user(
        username="phase-1f-closing-cashier", employee_code="API-CLOSE-CASH", password="test-password",
    )
    user.groups.add(Group.objects.get(name="Cashier"))
    employee = Employee.objects.create(
        user=user, branch=c["a"], department=c["department"], designation="Cashier",
    )
    OutletAssignment.objects.create(employee=employee, outlet=c["outlet_a"])
    client = APIClient()
    client.force_authenticate(user=user)
    opened = client.post("/api/v1/hospitality-cashier-sessions/open/", {
        "outlet": str(c["outlet_a"].pk), "opening_float": "10000.00",
    }, format="json")
    assert opened.status_code == 201, opened.data
    close_url = f"/api/v1/hospitality-cashier-sessions/{opened.data['id']}/close/"
    assert client.post(close_url, {"closing_count": "-1"}, format="json").status_code == 400
    assert client.post(close_url, {"closing_count": "1.234"}, format="json").status_code == 400
    assert c["bartender"].post(close_url, {"closing_count": "10000"}, format="json").status_code in (403, 404)
    closed = client.post(close_url, {"closing_count": "10000.00", "note": "Till handed to manager"}, format="json")
    assert closed.status_code == 200, closed.data
    assert closed.data["status"] == "closed"
    record = CashierSession.objects.get(pk=opened.data["id"])
    assert record.closed_by_id == employee.pk
    assert record.closed_at is not None
    assert record.closing_count == Decimal("10000.00")
    assert client.post(close_url, {"closing_count": "10000"}, format="json").status_code == 400
    reopened = client.post("/api/v1/hospitality-cashier-sessions/open/", {
        "outlet": str(c["outlet_a"].pk), "opening_float": "10000.00",
    }, format="json")
    assert reopened.status_code == 201

@pytest.mark.django_db
def test_manager_creates_and_edits_pos_table_in_assigned_outlet(operational_context):
    from apps.hospitality.models import POSTable
    c = operational_context
    manager, employee = c["staff"]("F&B Manager", "table-api-manager", c["a"])
    OutletAssignment.objects.create(employee=employee, outlet=c["outlet_a"], is_active=True)
    endpoint = "/api/v1/hospitality-pos-tables/"
    payload = {"branch": str(c["a"].pk), "outlet": str(c["outlet_a"].pk),
               "code": "GARDEN-01", "name": "Garden table", "seats": 5}
    forbidden = manager.post(endpoint, dict(payload, outlet=str(c["outlet_b"].pk)), format="json")
    assert forbidden.status_code in (400, 403), forbidden.data
    unassigned = StoreLocation.objects.create(branch=c["a"], name="Unassigned restaurant")
    assert manager.post(endpoint, dict(payload, outlet=str(unassigned.pk)), format="json").status_code == 403
    assert c["bartender"].post(endpoint, payload, format="json").status_code == 403
    created = manager.post(endpoint, payload, format="json")
    assert created.status_code == 201, created.data
    table_url = endpoint + str(created.data["id"]) + "/"
    edited = manager.patch(table_url, {"seats": 6}, format="json")
    assert edited.status_code == 200, edited.data
    table = POSTable.objects.get(pk=created.data["id"])
    assert table.seats == 6 and table.outlet_id == c["outlet_a"].pk
    assert POSTable.objects.filter(code="GARDEN-01").count() == 1


@pytest.mark.django_db
def test_guest_contact_validation_and_international_normalization(operational_context):
    c = operational_context
    endpoint = "/api/v1/hospitality-guests/register/"
    before=Customer.objects.count()
    for data in ({"phone":"abc123"}, {"phone":"+99900000000"}, {"email":"guest@@example.com"}):
        result=c["front"].post(endpoint, {"name":"Invalid Guest",**data},format="json")
        assert result.status_code==400, result.data
    assert Customer.objects.count()==before
    guest=c["front"].post(endpoint,{"name":"Guest From Abroad","phone":"+44 20 7946 0958","email":"guest@example.com"},format="json")
    assert guest.status_code==201,guest.data
    assert Customer.objects.get(pk=guest.data["id"]).phone=="+442079460958"
    local=c["front"].post(endpoint,{"name":"Local Guest","phone":"0701 234 567"},format="json")
    assert local.status_code==201,local.data
    assert Customer.objects.get(pk=local.data["id"]).phone=="+256701234567"
    blank=c["front"].post(endpoint,{"name":"Guest With No Contact"},format="json")
    assert blank.status_code==201,blank.data


@pytest.mark.django_db
def test_pos_table_code_generation_preserves_labels_and_handles_collisions(operational_context):
    c=operational_context
    manager,employee=c["staff"]("F&B Manager","auto-table-manager",c["a"])
    OutletAssignment.objects.create(employee=employee,outlet=c["outlet_a"],is_active=True)
    endpoint="/api/v1/hospitality-pos-tables/"
    payload={"branch":str(c["a"].pk),"outlet":str(c["outlet_a"].pk),"name":"Garden","seats":2}
    a=manager.post(endpoint,payload,format="json")
    b=manager.post(endpoint,dict(payload,code=""),format="json")
    assert a.status_code==201,a.data
    assert b.status_code==201,b.data
    assert a.data["code"]=="GARDEN" and b.data["code"]=="GARDEN-2"
    edit=manager.patch(endpoint+str(a.data["id"])+"/",{"name":"Terrace"},format="json")
    assert edit.status_code==200 and edit.data["code"]=="GARDEN"


@pytest.mark.django_db
def test_new_guest_beyond_shortlist_completes_booking_and_checkin(operational_context):
    from django.utils import timezone
    from apps.hospitality.models import GuestFolio
    c = operational_context
    customers = [Customer(name=f"Alpha Guest {number:03}") for number in range(105)]
    Customer.objects.bulk_create(customers)
    PropertyGuest.objects.bulk_create([
        PropertyGuest(branch=c["a"], customer=row, registered_by=c["front_person"])
        for row in customers
    ])
    client = c["front"]
    guest_root = "/api/v1/hospitality-guests/"
    root = "/api/v1/hospitality-reservations/"
    new = client.post(guest_root + "register/", {"name": "Zulu Newly Registered Guest", "phone": "+256700123456"}, format="json")
    assert new.status_code == 201, new.data
    guest_id = str(new.data["id"])
    shortlist = client.get(guest_root)
    assert shortlist.data["count"] == 100
    assert guest_id not in {str(row["id"]) for row in shortlist.data["results"]}
    directory = client.get("/api/v1/hospitality-guest-lifecycle/", {"q": "Zulu Newly Registered"})
    assert directory.status_code == 200, directory.data
    assert [str(row["id"]) for row in directory.data["results"]] == [guest_id]
    assert client.get(guest_root + guest_id + "/").status_code == 200
    assert c["other"].get(guest_root + guest_id + "/").status_code == 404
    assert c["other"].get("/api/v1/hospitality-guest-lifecycle/", {"q": "Zulu Newly Registered"}).data["count"] == 0
    c["room_a"].housekeeping_status = "inspected"
    c["room_a"].save()
    today = timezone.localdate()
    payload = {
        "branch": str(c["a"].pk), "room": str(c["room_a"].pk), "customer": guest_id,
        "reference": "PMS-LATE-GUEST", "arrival_date": today.isoformat(),
        "departure_date": (today + timedelta(days=2)).isoformat(),
    }
    created = client.post(root, payload, format="json")
    assert created.status_code == 201, created.data
    assert created.data["guest_registered"] is True
    assert created.data["guest_name"] == "Zulu Newly Registered Guest"
    booking_id = str(created.data["id"])
    assert client.get(root + booking_id + "/").data["guest_name"] == created.data["guest_name"]
    assert client.get(root).data["results"][0]["guest_registered"] is True
    assert c["other"].get(root + booking_id + "/").status_code == 404
    checked = client.post(root + booking_id + "/check-in/", {}, format="json")
    assert checked.status_code == 200, checked.data
    assert checked.data["status"] == "checked_in"
    assert checked.data["guest_registered"] is True
    assert GuestFolio.objects.filter(reservation_id=booking_id).count() == 1
    c["room_a"].refresh_from_db()
    assert c["room_a"].status == Room.STATUS_OCCUPIED


@pytest.mark.django_db
def test_unpriced_reservation_obeys_room_capacity_and_live_availability(operational_context):
    from django.utils import timezone
    c = operational_context
    client = c["front"]
    root = "/api/v1/hospitality-reservations/"
    today = timezone.localdate()
    payload = {
        "branch": str(c["a"].pk), "room": str(c["room_a"].pk), "customer": str(c["guest"].pk),
        "reference": "PMS-UNPRICED-CONTROL", "arrival_date": today.isoformat(),
        "departure_date": (today + timedelta(days=1)).isoformat(),
    }
    assert client.post(root, dict(payload, adults=3), format="json").status_code == 400
    c["room_a"].status = Room.STATUS_OCCUPIED
    c["room_a"].save()
    assert client.post(root, payload, format="json").status_code == 400
    c["room_a"].status = Room.STATUS_VACANT
    c["room_a"].save()
    created = client.post(root, payload, format="json")
    assert created.status_code == 201, created.data
    edited = client.patch(root + str(created.data["id"]) + "/", {"adults": 2}, format="json")
    assert edited.status_code == 200, edited.data
