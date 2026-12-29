from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
import pytest

from apps.customers.models import Customer
from apps.finance.ledger_models import LedgerAccount, LedgerJournal
from apps.finance.ledger_service import approve_journal, post_journal
from apps.front_office_booking.models import BookingGroup, BookingMember, BookingRate, StayNightRate
from apps.front_office_booking.pricing import contracted_night
from apps.hospitality.models import AccommodationNight, GuestFolio, PropertyGuest, Reservation, Room, RoomRatePlan, StayRateAgreement
from apps.materials_control.models import FiscalPeriod
from rest_framework.exceptions import ValidationError
from .test_hospitality_api import operational_context

ENDPOINT = "/api/v1/hospitality-booking-centre/"


def send(actor, action, **values):
    return actor.post(ENDPOINT, dict(action=action, **values), format="json")


def configure(c):
    finance, finance_person = c["staff"]("Financial Manager", "booking-finance", c["a"])
    manager, manager_person = c["staff"]("Front Office Manager", "booking-front-manager", c["a"])
    today = timezone.localdate()
    corporate = send(manager, "corporate", code="CORP", name="Example Company", contact_name="Test Coordinator")
    assert corporate.status_code == 201, corporate.data
    rate = dict(code="CORP-2027", name="Corporate package", room_type=str(c["rt_a"].pk),
                corporate_id=corporate.data["id"], inclusions="Breakfast included",
                segments=[dict(valid_from=today.isoformat(), valid_to=today.isoformat(), gross="118000.00", tax_rate="18.00"),
                          dict(valid_from=(today+timedelta(days=1)).isoformat(), valid_to=(today+timedelta(days=5)).isoformat(),
                              gross="150000.00", tax_rate="0.00")])
    assert send(c["front"], "rate-plan", **rate).status_code == 403
    created = send(finance, "rate-plan", **rate)
    assert created.status_code == 201, created.data
    room2 = Room.objects.create(branch=c["a"], room_type=c["rt_a"], number="202", housekeeping_status="inspected")
    c["room_a"].housekeeping_status = "inspected"
    c["room_a"].save(update_fields=["housekeeping_status"])
    guest2 = Customer.objects.create(name="Second test guest")
    PropertyGuest.objects.create(branch=c["a"], customer=guest2, registered_by=c["front_person"])
    values = dict(arrival=today.isoformat(), departure=(today+timedelta(days=2)).isoformat(),
                  corporate_id=corporate.data["id"], rooms=[
                      dict(room_id=str(c["room_a"].pk), customer_id=str(c["guest"].pk), rate_plan_id=created.data["id"], adults=1, children=0),
                      dict(room_id=str(room2.pk), customer_id=str(guest2.pk), rate_plan_id=created.data["id"], adults=2, children=0),
                  ])
    return dict(finance=finance, finance_person=finance_person, manager=manager, manager_person=manager_person,
                today=today, corporate=corporate.data, rate=rate, plan=created.data, room2=room2, guest2=guest2, values=values)


def request_payload(c, values):
    quote = send(c["front"], "quote", **values)
    assert quote.status_code == 200, quote.data
    return {**values, "request_id": str(uuid4()), "name": "Conference attendees",
            "evidence": "Confirmed group booking quotation", "quote_fingerprint": quote.data["fingerprint"]}, quote.data


@pytest.mark.django_db
def test_group_corporate_reservations_price_snapshot_idempotency_and_property_scope(operational_context):
    c = operational_context
    conf = configure(c)
    booking, quote = request_payload(c, conf["values"])
    assert Decimal(quote["total"]) == Decimal("536000")
    assert Decimal(quote["tax"]) == Decimal("36000")
    assert Decimal(quote["net"]) == Decimal("500000")
    assert [n["gross"] for n in quote["rooms"][0]["nights"]] == ["118000.00", "150000.00"]
    assert Reservation.objects.count() == 0
    created = send(c["front"], "book-group", **booking)
    assert created.status_code == 201, created.data
    assert len(created.data["members"]) == 2
    assert created.data["corporate"] == "Example Company"
    assert BookingGroup.objects.count() == 1
    assert BookingMember.objects.count() == 2
    assert Reservation.objects.filter(status="reserved").count() == 2
    assert StayRateAgreement.objects.count() == 2
    assert StayNightRate.objects.count() == 4
    assert GuestFolio.objects.count() == AccommodationNight.objects.count() == LedgerJournal.objects.count() == 0
    repeat = send(c["front"], "book-group", **booking)
    assert repeat.status_code == 200 and repeat.data["id"] == created.data["id"]
    assert send(c["front"], "book-group", **dict(booking, name="Different group")).status_code == 400
    assert send(conf["manager"], "book-group", **booking).status_code == 400
    assert send(c["front"], "quote", **conf["values"]).status_code == 400
    assert c["other"].get(ENDPOINT).data["groups"] == []
    assert c["other"].get(ENDPOINT).data["plans"] == []
    assert c["bartender"].get(ENDPOINT).status_code == 403
    assert c["front"].get(ENDPOINT).headers["Cache-Control"] == "private, no-store"
    assert send(conf["finance"], "retire-plan", plan_id=conf["plan"]["id"]).status_code == 200
    # Retirement does not rewrite the quoted prices or make replay create more.
    assert send(c["front"], "book-group", **booking).status_code == 200
    assert StayNightRate.objects.count() == 4


@pytest.mark.django_db
def test_quote_validity_price_recheck_cross_property_and_role_limits(operational_context):
    c = operational_context
    conf = configure(c)
    r = conf["rate"]
    assert send(conf["finance"], "rate-plan", **dict(r, code="OVERLAP", segments=[r["segments"][0], r["segments"][0]])).status_code == 400
    values = conf["values"]
    assert send(c["front"], "quote", **dict(values, corporate_id=None)).status_code == 400
    assert send(c["front"], "quote", **dict(values, rooms=[dict(values["rooms"][0], adults=3)])).status_code == 400
    assert send(c["front"], "quote", **dict(values, rooms=[dict(values["rooms"][0], room_id=str(c["room_b"].pk))])).status_code == 404
    foreign = Customer.objects.create(name="Different property guest")
    assert send(c["front"], "quote", **dict(values, rooms=[dict(values["rooms"][0], customer_id=str(foreign.pk))])).status_code == 404
    assert send(c["front"], "quote", **dict(values, rooms=[values["rooms"][0], values["rooms"][0]])).status_code == 400
    assert send(c["front"], "quote", **dict(values, departure=(conf["today"]+timedelta(days=8)).isoformat())).status_code == 400
    booking, _ = request_payload(c, values)
    assert send(c["front"], "book-group", **dict(booking, quote_fingerprint="a"*64)).status_code == 400
    assert send(conf["finance"], "retire-corporate", corporate_id=conf["corporate"]["id"]).status_code == 200
    assert send(c["front"], "book-group", **booking).status_code == 404
    assert BookingGroup.objects.count() == Reservation.objects.count() == 0


@pytest.mark.django_db
def test_group_all_or_nothing_if_native_second_reservation_fails(operational_context, monkeypatch):
    c = operational_context
    conf = configure(c)
    booking, _ = request_payload(c, conf["values"])
    from apps.front_office_booking import views
    actual = views.save_reservation
    calls = []
    def fail_second(payload, user):
        calls.append(payload)
        if len(calls) == 2:
            raise ValidationError("Synthetic native reservation failure")
        return actual(payload,user)
    monkeypatch.setattr(views, "save_reservation", fail_second)
    result = send(c["front"], "book-group", **booking)
    assert result.status_code == 400, result.data
    assert len(calls) == 2
    assert BookingGroup.objects.count() == BookingMember.objects.count() == Reservation.objects.count() == 0
    assert StayRateAgreement.objects.count() == StayNightRate.objects.count() == 0


@pytest.mark.django_db
def test_checkin_uses_existing_folio_and_group_cancellation_keeps_evidence(operational_context):
    c = operational_context
    conf = configure(c)
    booking, _ = request_payload(c, conf["values"])
    created = send(c["front"], "book-group", **booking)
    assert created.status_code == 201, created.data
    member = created.data["members"][0]
    assert send(c["other"], "check-in", reservation_id=member["reservation_id"]).status_code == 404
    checkin = send(c["front"], "check-in", reservation_id=member["reservation_id"])
    assert checkin.status_code == 200, checkin.data
    assert send(c["front"], "check-in", reservation_id=member["reservation_id"]).data["folio_id"] == checkin.data["folio_id"]
    assert GuestFolio.objects.count() == 1
    assert Reservation.objects.get(pk=member["reservation_id"]).status == "checked_in"
    assert send(conf["manager"], "cancel-group", group_id=created.data["id"]).status_code == 400
    assert Reservation.objects.filter(status="reserved").count() == 1
    # The native reservation can be cancelled individually, but no confirmed
    # rate evidence is deleted.
    other = created.data["members"][1]["reservation_id"]
    assert c["front"].post(f"/api/v1/hospitality-reservations/{other}/cancel/", {}, format="json").status_code == 200
    assert StayNightRate.objects.count() == 4


@pytest.mark.django_db
def test_group_cancel_all_reserved_and_legacy_segment_bypass_rejected(operational_context):
    c = operational_context
    conf = configure(c)
    booking, _ = request_payload(c, conf["values"])
    created = send(c["front"], "book-group", **booking)
    assert created.status_code == 201, created.data
    assert send(c["front"], "cancel-group", group_id=created.data["id"]).status_code == 403
    cancelled = send(conf["manager"], "cancel-group", group_id=created.data["id"])
    assert cancelled.status_code == 200 and {r["status"] for r in cancelled.data["members"]} == {"cancelled"}
    assert BookingMember.objects.count() == 2 and StayNightRate.objects.count() == 4
    reservation = Reservation.objects.create(branch=c["a"], customer=c["guest"], room=c["room_a"],
        reference="LEGACY-SEGMENT-TRY", arrival_date=conf["today"], departure_date=conf["today"]+timedelta(days=1))
    endpoint = "/api/v1/hospitality-accommodation-billing/"
    register = conf["finance"].get(endpoint)
    managed_segment = conf["plan"]["segments"][0]["id"]
    assert managed_segment not in {r["id"] for r in register.data["plans"]}
    result = conf["finance"].post(endpoint, dict(action="agree", reservation=str(reservation.pk),
        plan=managed_segment, evidence="Attempt to bypass corporate quote"), format="json")
    assert result.status_code == 404, result.data


@pytest.mark.django_db
def test_native_nightly_journal_uses_each_contracted_price_and_tax(operational_context, monkeypatch):
    c = operational_context
    conf = configure(c)
    booking, _ = request_payload(c, dict(conf["values"],rooms=conf["values"]["rooms"][:1]))
    created = send(c["front"], "book-group", **booking)
    assert created.status_code == 201, created.data
    member = created.data["members"][0]
    checked = send(c["front"], "check-in", reservation_id=member["reservation_id"])
    assert checked.status_code == 200, checked.data
    reservation = Reservation.objects.get(pk=member["reservation_id"])
    agreement = reservation.rate_agreement
    assert contracted_night(agreement, conf["today"]) == (Decimal("118000"), Decimal("18"))
    assert contracted_night(agreement, conf["today"]+timedelta(days=1)) == (Decimal("150000"), Decimal("0"))
    with pytest.raises(DjangoValidationError):
        contracted_night(agreement, conf["today"]+timedelta(days=2))
    # Advance the synthetic clock so both contracted nights are completed.
    today = conf["today"]
    monkeypatch.setattr(timezone,"localdate",lambda *a,**kw: today+timedelta(days=2))
    period = FiscalPeriod.objects.create(branch=c["a"],name="Booking test period",start_date=today-timedelta(days=4),end_date=today+timedelta(days=5))
    LedgerJournal.objects.create(branch=c["a"],period=period,source_key="booking-opening",business_date=today-timedelta(days=2),evidence="Synthetic opening",is_opening=True,status="posted",prepared_by=conf["finance_person"].user)
    for code, kind in (("ar","asset"),("room","revenue"),("tax","liability")):
        LedgerAccount.objects.create(branch=c["a"],code=code,name=code,kind=kind,report_group=code)
    endpoint = "/api/v1/hospitality-accommodation-billing/"
    result = conf["finance"].post(endpoint,dict(action="night",folio=checked.data["folio_id"],
        through=(today+timedelta(days=1)).isoformat(),receivable="ar",revenue="room",tax_account="tax"),format="json")
    assert result.status_code == 201, result.data
    assert result.data["created"] == 2
    nights = list(AccommodationNight.objects.filter(folio_id=checked.data["folio_id"]).order_by("night"))
    assert [(n.gross,n.net,n.tax) for n in nights] == [(Decimal("118000"),Decimal("100000"),Decimal("18000")),(Decimal("150000"),Decimal("150000"),Decimal("0"))]
    gm, gm_person = c["staff"]("General Manager", "booking-gm", c["a"])
    for night in nights:
        approve_journal(actor=gm_person.user,branch_id=c["a"].pk,journal_id=night.journal_id)
        post_journal(actor=conf["finance_person"].user,branch_id=c["a"].pk,journal_id=night.journal_id)
    summary = conf["finance"].get(endpoint).data["folios"][0]
    assert Decimal(summary["posted_balance"]) == Decimal("268000")


@pytest.mark.django_db
def test_booking_master_codes_and_corporate_contacts(operational_context):
    c=operational_context
    conf=configure(c)
    p={"name":"Corporate Sample","phone":"00254712345678","email":"sample@example.org"}
    a=send(conf["manager"],"corporate",**p)
    assert a.status_code==201,a.data
    assert a.data["code"]=="CORPORATE-SAMPLE"
    b=send(conf["manager"],"corporate",**p)
    assert b.status_code==201,b.data
    assert b.data["code"]=="CORPORATE-SAMPLE-2"
    for invalid in ({"phone":"BAD-NUMBER"},{"email":"not email"}):
        assert send(conf["manager"],"corporate",**dict(p,**invalid)).status_code==400
    r=dict(conf["rate"],code="",name="Flexible Standard",corporate_id=None)
    rate=send(conf["finance"],"rate-plan",**r)
    assert rate.status_code==201,rate.data
    assert rate.data["code"]=="FLEXIBLE-STANDARD"
