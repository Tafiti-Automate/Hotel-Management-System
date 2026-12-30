"""Connected acceptance journey on the isolated test database.

Only property/room/account master data is arranged directly. All guest and
stay transactions go through the same role-scoped APIs used by the UI.
The test clock advances from arrival to the following business date.
"""
from datetime import datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.finance.ledger_models import LedgerAccount, LedgerJournal
from apps.finance.ledger_service import approve_journal, post_journal
from apps.hospitality.models import (
    AccommodationNight, FolioSettlement, GuestCheckout, GuestFolio,
    HousekeepingTask, Reservation, Room,
)
from apps.materials_control.models import FiscalPeriod
from .test_hospitality_api import operational_context


@pytest.mark.django_db
def test_guest_registration_to_reconciled_departure_and_room_turnover(operational_context, monkeypatch):
    c = operational_context
    branch = c["a"]
    room = c["room_a"]
    arrival = timezone.localdate().replace(day=10)
    departure = arrival + timedelta(days=1)
    clock = [timezone.make_aware(datetime.combine(arrival, time(10, 0)))]
    monkeypatch.setattr(timezone, "now", lambda: clock[0])

    agent, _ = c["staff"]("Reservations Agent", "lifecycle-agent", branch)
    fm, finance = c["staff"]("Financial Manager", "lifecycle-finance", branch)
    gm, manager = c["staff"]("General Manager", "lifecycle-manager", branch)
    fom, _ = c["staff"]("Front Office Manager", "lifecycle-fo-manager", branch)
    sup, _ = c["staff"]("Housekeeping Supervisor", "lifecycle-hk-supervisor", branch)
    worker, cleaner = c["staff"]("Housekeeper", "lifecycle-hk-worker", branch)
    reception = c["front"]
    room.housekeeping_status = "inspected"
    room.save(update_fields=["housekeeping_status"])
    target = Room.objects.create(branch=branch, room_type=c["rt_a"], number="202",
                                 housekeeping_status="inspected")
    period = FiscalPeriod.objects.create(branch=branch, name="Lifecycle accounting period",
        start_date=arrival-timedelta(days=5), end_date=departure+timedelta(days=5))
    LedgerJournal.objects.create(branch=branch, period=period, source_key="lifecycle-opening",
        business_date=arrival-timedelta(days=1), evidence="Verified opening fixture",
        status="posted", is_opening=True, prepared_by=finance.user)
    for code, kind in [("ar", "asset"), ("room", "revenue"), ("tax", "liability"), ("bank", "asset")]:
        LedgerAccount.objects.create(branch=branch, code=code, name=code,
            kind=kind, is_cash=code=="bank", report_group=code)

    reservations = "/api/v1/hospitality-reservations/"
    billing = "/api/v1/hospitality-accommodation-billing/"
    audit = "/api/v1/hospitality-night-audit/"
    housekeeping = "/api/v1/hospitality-housekeeping/"

    def send(client, endpoint, expected, **payload):
        response = client.post(endpoint, payload, format="json")
        assert response.status_code == expected, (endpoint, response.data)
        return response.data

    def post_to_ledger(journal_id):
        approve_journal(actor=manager.user, branch_id=branch.pk, journal_id=journal_id)
        post_journal(actor=finance.user, branch_id=branch.pk, journal_id=journal_id)

    rate = send(fm, billing, 201, action="rate", room_type=str(c["rt_a"].pk),
        name="Approved fixed rate", gross="118000", tax_rate="18",
        valid_from=arrival.isoformat(), valid_to=(departure+timedelta(days=2)).isoformat())
    guest = send(agent, "/api/v1/hospitality-guests/register/", 201,
        name="Lifecycle acceptance guest", phone="+256700123456")
    directory = agent.get("/api/v1/hospitality-guest-lifecycle/", {"q": "Lifecycle acceptance guest"})
    assert directory.status_code == 200, directory.data
    assert [row["id"] for row in directory.data["results"]] == [guest["id"]]
    assert c["other"].get("/api/v1/hospitality-guest-lifecycle/"+guest["id"]+"/").status_code == 404
    availability = agent.get(reservations+"availability/", {
        "arrival": arrival.isoformat(), "departure": departure.isoformat()})
    assert availability.status_code == 200, availability.data
    assert str(room.pk) in {row["id"] for row in availability.data}
    details = dict(branch=str(branch.pk), customer=guest["id"], room=str(room.pk),
        reference="LIFECYCLE-STAY", arrival_date=arrival.isoformat(), departure_date=departure.isoformat(),
        rate_plan=rate["id"], expected_gross="118000", expected_tax_rate="18",
        rate_evidence="Guest accepted the approved room rate")
    booking = send(agent, reservations, 201, **details)
    assert booking["guest_registered"] and booking["has_agreement"]
    assert booking["guest_name"] == "Lifecycle acceptance guest"
    endpoint = reservations+booking["id"]+"/"
    send(agent, reservations, 400, **dict(details, reference="LIFECYCLE-CONFLICT"))
    retrieved = reception.get(endpoint)
    assert retrieved.status_code == 200, retrieved.data
    assert retrieved.json()["customer"] == guest["id"]
    assert c["other"].get(endpoint).status_code == 404
    registration = send(reception, "/api/v1/hospitality-stay-registration/"+booking["id"]+"/", 201,
        request_id=str(uuid4()), expected_revision=0, identity_type="national_id",
        identity_verified=True, guest_acknowledged=True, special_requests="Extra pillows")
    assert registration["latest"]["revision"] == 1
    checked = send(reception, endpoint+"check-in/", 200)
    assert checked["status"] == "checked_in" and checked["folio_id"]
    folio = GuestFolio.objects.get(pk=checked["folio_id"])
    send(reception, endpoint+"check-in/", 400)
    assert GuestFolio.objects.filter(reservation_id=booking["id"]).count() == 1
    room.refresh_from_db()
    assert room.status == "occupied"
    send(fom, endpoint+"move-room/", 200, target_room=str(target.pk),
        reason="Guest requested an equivalent quieter room")
    room.refresh_from_db()
    target.refresh_from_db()
    folio.refresh_from_db()
    assert room.status == "vacant" and room.housekeeping_status == "dirty"
    assert target.status == "occupied"
    assert folio.reservation.room_id == target.pk

    # Advance time without altering the reservation, ledger or folio directly.
    clock[0] += timedelta(days=1)
    assert timezone.localdate() == departure
    assert not fm.get(audit).data["report"]["can_submit"]
    nights = send(fm, billing, 201, action="night", folio=str(folio.pk),
        through=arrival.isoformat(), receivable="ar", revenue="room", tax_account="tax")
    assert nights["created"] == 1
    night = AccommodationNight.objects.get(folio=folio, night=arrival)
    assert (night.net, night.tax, night.gross) == (Decimal("100000"), Decimal("18000"), Decimal("118000"))
    assert not fm.get(audit).data["report"]["can_submit"]
    post_to_ledger(night.journal_id)
    report = fm.get(audit).data["report"]
    assert report["can_submit"], report["blockers"]
    assert report["inhouse_count"] == 1
    assert Decimal(report["guest_receivables_at_cutoff"]) == Decimal("118000")
    assert Decimal(report["gl_debit"]) == Decimal(report["gl_credit"]) == Decimal("118000")
    prepared = send(fm, audit, 201, action="submit", business_date=arrival.isoformat(),
        fingerprint=report["fingerprint"], evidence="Completed daily reconciliation")
    decision = dict(action="close", id=prepared["id"], note="Independent night audit approval")
    send(fm, audit, 403, **decision)
    send(gm, audit, 200, **decision)
    assert fm.get(audit).data["report"]["business_date"] == departure.isoformat()

    close = dict(action="checkout", folio=str(folio.pk), note="Guest departure confirmed")
    send(reception, billing, 400, **close)
    payment = dict(action="settle", folio=str(folio.pk), target=str(night.pk), target_kind="night",
        amount="118000", reference="LIFECYCLE-BANK-001", bank_account="bank",
        verified=True, evidence="Verified bank statement receipt")
    receipt = send(fm, billing, 201, **payment)
    send(reception, billing, 400, **close)
    settlement = FolioSettlement.objects.get(pk=receipt["id"])
    post_to_ledger(settlement.journal_id)
    send(fm, billing, 400, **payment)
    statement_url = "/api/v1/hospitality-folio-centre/"+str(folio.pk)+"/"
    interim = reception.get(statement_url)
    assert interim.status_code == 200, interim.data
    assert Decimal(interim.data["totals"]["balance"]) == 0
    closed = send(reception, billing, 201, **close)
    retry = reception.post(billing, close, format="json")
    assert retry.status_code in (200, 201), retry.data
    assert retry.data["id"] == closed["id"]
    assert GuestCheckout.objects.filter(folio=folio).count() == 1
    final = reception.get(statement_url)
    assert final.status_code == 200, final.data
    assert final.data["can_print"], final.data["warnings"]
    assert final.data["folio"]["status"] == "closed"
    assert Decimal(final.data["totals"]["net"]) == Decimal("100000")
    assert Decimal(final.data["totals"]["tax"]) == Decimal("18000")
    assert Decimal(final.data["totals"]["payments"]) == Decimal("118000")
    assert Decimal(final.data["totals"]["balance"]) == 0
    assert Reservation.objects.get(pk=booking["id"]).status == "checked_out"
    target.refresh_from_db()
    assert target.status == "vacant" and target.housekeeping_status == "dirty"
    task = HousekeepingTask.objects.get(room=target, kind="turnover", status="unassigned")

    # The next guest cannot occupy the room until housekeeping inspection.
    next_booking = send(agent, reservations, 201, **dict(details, room=str(target.pk),
        reference="LIFECYCLE-NEXT-STAY", arrival_date=departure.isoformat(),
        departure_date=(departure+timedelta(days=1)).isoformat()))
    next_check_in = reservations+next_booking["id"]+"/check-in/"
    send(reception, next_check_in, 400)
    def hk(client, expected, action, **payload):
        return send(client, housekeeping, expected, action=action, task=str(task.pk),
            note="Verified housekeeping operation", **payload)
    hk(sup, 200, "assign", employee=str(cleaner.pk), priority="urgent")
    hk(worker, 200, "start")
    hk(worker, 200, "complete")
    send(reception, next_check_in, 400)
    checks = {key: True for key in sup.get(housekeeping).data["checklist"]}
    hk(sup, 200, "inspect", checklist=checks)
    target.refresh_from_db()
    assert target.housekeeping_status == "inspected"
    send(reception, next_check_in, 200)
    target.refresh_from_db()
    assert target.status == "occupied"
