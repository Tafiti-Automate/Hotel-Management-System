from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.finance.ledger_models import LedgerAccount, LedgerJournal
from apps.finance.ledger_service import approve_journal, post_journal
from apps.front_office_billing.models import BillingAllocation, ChargeRouting, WindowSettlement
from apps.hospitality.models import AccommodationNight, FolioSettlement, GuestFolio, Reservation
from apps.materials_control.models import FiscalPeriod
from .test_hospitality_api import operational_context


@pytest.mark.django_db
def test_split_windows_conserve_charges_and_use_existing_verified_finance_workflow(operational_context):
    c = operational_context
    fm, finance = c["staff"]("Financial Manager", "window-finance", c["a"])
    gm, manager = c["staff"]("General Manager", "window-manager", c["a"])
    today = timezone.localdate()
    arrival = today-timedelta(days=1)
    r = Reservation.objects.create(branch=c["a"], customer=c["guest"], room=c["room_a"],
        reference="PMS-WINDOW-TEST", arrival_date=arrival, departure_date=today,
        status="checked_in", checked_in_at=timezone.now()-timedelta(days=1), checked_in_by=c["front_person"])
    c["room_a"].status = "occupied"
    c["room_a"].save(update_fields=["status"])
    folio = GuestFolio.objects.create(branch=c["a"], reservation=r, opened_by=c["front_person"])
    period = FiscalPeriod.objects.create(branch=c["a"], name="Split test", start_date=today-timedelta(days=5), end_date=today+timedelta(days=5))
    LedgerJournal.objects.create(branch=c["a"], period=period, source_key="opening-windows",
        business_date=today-timedelta(days=4), evidence="Test opening", is_opening=True, status="posted", prepared_by=finance.user)
    for code, kind in [("ar", "asset"), ("room", "revenue"), ("tax", "liability"), ("bank", "asset")]:
        LedgerAccount.objects.create(branch=c["a"], code=code, name=code, kind=kind, is_cash=code=="bank", report_group=code)
    core = "/api/v1/hospitality-accommodation-billing/"
    endpoint = "/api/v1/hospitality-folio-windows/"
    def send(actor, path, **data):
        return actor.post(path, data, format="json")
    def examine(actor=fm):
        return actor.get(endpoint, {"folio": str(folio.pk)})
    plan = send(fm, core, action="rate", room_type=str(c["rt_a"].pk), name="Company rate",
               gross="118000", tax_rate="18", valid_from=arrival.isoformat(), valid_to=today.isoformat())
    assert plan.status_code == 201, plan.data
    assert send(fm, core, action="agree", reservation=str(r.pk), plan=plan.data["id"],
                evidence="Confirmed corporate contract").status_code == 201
    charged = send(fm, core, action="night", folio=str(folio.pk), through=arrival.isoformat(),
                  receivable="ar", revenue="room", tax_account="tax")
    assert charged.status_code == 201, charged.data
    night = AccommodationNight.objects.get(folio=folio)
    approve_journal(actor=manager.user, branch_id=c["a"].pk, journal_id=night.journal_id)
    post_journal(actor=finance.user, branch_id=c["a"].pk, journal_id=night.journal_id)
    assert [row["id"] for row in fm.get(endpoint).data["folios"]] == [str(folio.pk)]
    assert c["other"].get(endpoint).data["folios"] == []
    assert examine(c["other"]).status_code == 404
    assert examine(c["bartender"]).status_code == 403
    assert not examine(c["front"]).data["capabilities"]["write"]
    guest_request = dict(action="create_window", folio=str(folio.pk), kind="guest", request_id=str(uuid4()))
    assert send(c["front"], endpoint, **guest_request).status_code == 403
    guest = send(fm, endpoint, **guest_request)
    assert guest.status_code == 201, guest.data
    assert send(fm, endpoint, **guest_request).status_code == 200
    company_request = dict(action="create_window", folio=str(folio.pk), kind="company",
                           name="Example Employer", reference="LETTER-01", evidence="Written employer room-charge authority", request_id=str(uuid4()))
    assert send(fm, endpoint, **dict(company_request, reference="")).status_code == 400
    company = send(fm, endpoint, **company_request)
    assert company.status_code == 201, company.data
    route = dict(action="route_charge", folio=str(folio.pk), target=str(night.pk), target_kind="night",
                 request_id=str(uuid4()), evidence="Approved employer and guest split allocation",
                 allocations=[{"window":guest.data["id"],"amount":"18000"},{"window":company.data["id"],"amount":"100000"}])
    before = LedgerJournal.objects.count()
    assert send(fm, endpoint, **dict(route, allocations=[{"window":guest.data["id"],"amount":"100"}])).status_code == 400
    good = send(fm, endpoint, **route)
    assert good.status_code == 201, good.data
    assert send(fm, endpoint, **route).status_code == 200
    assert send(fm, endpoint, **dict(route, request_id=str(uuid4()))).status_code == 400
    assert ChargeRouting.objects.count() == 1 and BillingAllocation.objects.count() == 2
    assert LedgerJournal.objects.count() == before and not FolioSettlement.objects.exists()
    data = examine().data
    assert data["folio"]["balance"] == "118000.00"
    assert sum(Decimal(row["gross"]) for row in data["windows"]) == Decimal("118000.00")
    assert not data["unallocated_charges"]

    payment = dict(action="settle", folio=str(folio.pk), target=str(night.pk), target_kind="night",
                   amount="100000", reference="COMPANY-BANK-001", bank_account="bank",
                   verified=True, evidence="Verified employer bank statement payment")
    assert send(fm, core, **payment).status_code == 400  # cannot bypass routing via original endpoint
    assert send(fm, core, **dict(payment, billing_window=guest.data["id"],billing_request_id=str(uuid4()))).status_code == 400
    linked = dict(payment, billing_window=company.data["id"], billing_request_id=str(uuid4()))
    result = send(fm, core, **linked)
    assert result.status_code == 201, result.data
    assert WindowSettlement.objects.count() == 1
    assert send(fm, core, **linked).status_code == 400
    company_row = next(w for w in examine().data["windows"] if w["kind"]=="company")
    assert company_row["balance"] == "100000.00" and company_row["available"] == "0.00"
    close = dict(action="checkout", folio=str(folio.pk), note="Guest departure confirmed")
    assert send(c["front"], core, **close).status_code == 400
    settlement = FolioSettlement.objects.get(pk=result.data["id"])
    approve_journal(actor=manager.user, branch_id=c["a"].pk, journal_id=settlement.journal_id)
    post_journal(actor=finance.user, branch_id=c["a"].pk, journal_id=settlement.journal_id)
    assert examine().data["folio"]["balance"] == "18000.00"
    assert send(c["front"], core, **close).status_code == 400
    result = send(fm, core, **dict(payment, amount="18000", reference="GUEST-BANK-001",
                  billing_window=guest.data["id"], billing_request_id=str(uuid4())))
    assert result.status_code == 201, result.data
    settlement = FolioSettlement.objects.get(pk=result.data["id"])
    approve_journal(actor=manager.user, branch_id=c["a"].pk, journal_id=settlement.journal_id)
    post_journal(actor=finance.user, branch_id=c["a"].pk, journal_id=settlement.journal_id)
    assert examine().data["folio"]["balance"] == "0.00"
    assert send(c["front"], core, **close).status_code == 201
    assert examine().data["folio"]["status"] == "closed"
