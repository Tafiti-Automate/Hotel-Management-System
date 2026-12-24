"""Synthetic end-to-end controlled overnight workflow; no real transactions."""
from datetime import timedelta
from decimal import Decimal
from io import StringIO
import json

import pytest
from django.core.management import call_command
from django.utils import timezone
from django.test import override_settings

from apps.finance.ledger_models import LedgerAccount, LedgerJournal, OperationalAccountMapping
from apps.finance.ledger_service import approve_journal, post_journal
from apps.hospitality.models import AccommodationNight, GuestFolio, HotelNightAudit, Reservation, StayRateAgreement
from apps.materials_control.models import FiscalPeriod
from .test_hospitality_api import operational_context

DAY_CLOSE = "/api/v1/hospitality-front-office-day-close/"
BILLING = "/api/v1/hospitality-accommodation-billing/"
AUDIT = "/api/v1/hospitality-night-audit/"


@pytest.fixture
def overnight(operational_context):
    c = operational_context
    branch = c["a"]
    finance_client, finance = c["staff"]("Financial Manager", "overnight-fm", branch)
    manager_client, manager = c["staff"]("General Manager", "overnight-gm", branch)
    office_client, office = c["staff"]("Front Office Manager", "overnight-office", branch)
    other_client, other = c["staff"]("Financial Manager", "overnight-other", c["b"])
    today = timezone.localdate()
    day = today - timedelta(days=1)
    # Avoid month-end accruals in this focused nightly-draft test: seed an
    # earlier immutable cutoff only when the prior completed day is month-end.
    if day.month != today.month:
        day -= timedelta(days=1)
        HotelNightAudit.objects.create(
            branch=branch, business_date=day-timedelta(days=1), prepared_by=finance.user,
            closed_by=manager.user, status="closed", closed_at=timezone.now(),
            evidence="Synthetic prior verified cutoff", review_note="Synthetic independent approval",
            fingerprint="a"*64, snapshot={},
        )
    period = FiscalPeriod.objects.create(branch=branch, name="Overnight period",
                                         start_date=day-timedelta(days=7), end_date=today+timedelta(days=7))
    LedgerJournal.objects.create(branch=branch, period=period, source_key="overnight-opening",
                                 business_date=day-timedelta(days=1), evidence="Verified opening fixture",
                                 status="posted", is_opening=True, prepared_by=finance.user)
    for code, kind in (("AR", "asset"), ("ROOM", "revenue"), ("TAX", "liability")):
        LedgerAccount.objects.create(branch=branch, code=code, name=code, kind=kind, report_group=code)
    r = Reservation.objects.create(branch=branch, customer=c["guest"], room=c["room_a"],
                                    reference="OVERNIGHT-ROOM", arrival_date=day,
                                    departure_date=today+timedelta(days=1), status="checked_in",
                                    checked_in_at=timezone.now()-timedelta(days=(today-day).days),
                                    checked_in_by=c["front_person"])
    folio = GuestFolio.objects.create(branch=branch, reservation=r, opened_by=c["front_person"])
    rate = finance_client.post(BILLING, dict(
        action="rate", room_type=str(c["rt_a"].pk), name="Nightly contracted",
        gross="118000", tax_rate="18", valid_from=day.isoformat(),
        valid_to=(today+timedelta(days=1)).isoformat()), format="json")
    assert rate.status_code == 201, rate.data
    agreed = finance_client.post(BILLING, dict(
        action="agree", reservation=str(r.pk), plan=rate.data["id"],
        evidence="Approved contracted room rate"), format="json")
    assert agreed.status_code == 201, agreed.data

    def mapping():
        return OperationalAccountMapping.objects.create(
            branch=branch, profile="accommodation", accounts={"receivable":"AR", "revenue":"ROOM", "tax":"TAX"},
            status="approved", prepared_by=finance.user, reviewed_by=manager.user,
            reviewed_at=timezone.now(), evidence="Approved setup for synthetic nightly preparation",
        )
    return locals()


@pytest.mark.django_db
def test_preview_batch_drafts_and_independent_closed_date_rollover(overnight):
    s = overnight
    fm, gm = s["finance_client"], s["manager_client"]
    day = s["day"]
    # No writes from preview or read-only optional scheduled command.
    baseline = LedgerJournal.objects.count()
    initial = fm.get(DAY_CLOSE)
    assert initial.status_code == 200
    assert initial["Cache-Control"] == "no-store"
    assert initial.data["business_date"] == day.isoformat()
    assert initial.data["nightly_charges"]["eligible_count"] == 1
    assert not initial.data["can_prepare"]
    assert any("mapping" in b.lower() for b in initial.data["nightly_charges"]["blockers"])
    stdout = StringIO()
    call_command("preview_front_office_day_close", branch=s["branch"].pk, stdout=stdout)
    result = json.loads(stdout.getvalue())
    assert result["read_only"] and result["eligible_count"] == 1
    assert "OVERNIGHT-ROOM" not in stdout.getvalue()
    assert LedgerJournal.objects.count() == baseline
    assert AccommodationNight.objects.count() == 0
    s["mapping"]()
    data = fm.get(DAY_CLOSE).data
    assert data["can_prepare"]
    assert data["nightly_charges"]["eligible_gross"] == "118000.00"
    before = {"action":"prepare", "business_date":day.isoformat(), "fingerprint":initial.data["fingerprint"]}
    assert fm.post(DAY_CLOSE, before, format="json").status_code == 400
    before["fingerprint"] = data["fingerprint"]
    assert gm.post(DAY_CLOSE, before, format="json").status_code == 403
    assert s["office_client"].get(DAY_CLOSE).data["can_prepare"] is False
    assert s["office_client"].post(DAY_CLOSE, before, format="json").status_code == 403
    assert s["c"]["bartender"].get(DAY_CLOSE).status_code == 403
    assert fm.post(DAY_CLOSE, {**before, "branch":str(s["c"]["b"].pk)}, format="json").status_code == 400
    assert fm.get(DAY_CLOSE, {"business_date": day.isoformat()}).status_code == 400
    created = fm.post(DAY_CLOSE, before, format="json")
    assert created.status_code == 201, created.data
    assert created.data["created"] == 1
    night = AccommodationNight.objects.get(folio=s["folio"], night=day)
    assert night.gross == Decimal("118000") and night.net == Decimal("100000") and night.tax == Decimal("18000")
    assert night.journal.status == "draft"
    assert created.data["preview"]["nightly_charges"]["draft_count"] == 1
    assert not created.data["preview"]["readiness"]["can_submit"]
    assert not HotelNightAudit.objects.filter(branch=s["branch"], business_date=day).exists()
    # Stale retry cannot duplicate; refresh returns zero rather than charging again.
    assert fm.post(DAY_CLOSE, before, format="json").status_code == 400
    updated = fm.get(DAY_CLOSE).data
    again = fm.post(DAY_CLOSE, {**before,"fingerprint":updated["fingerprint"]}, format="json")
    assert again.status_code == 200 and again.data["created"] == 0
    assert AccommodationNight.objects.filter(folio=s["folio"], night=day).count() == 1
    # Financial approval and posting remain existing explicit, independent actions.
    approve_journal(actor=s["manager"].user, branch_id=s["branch"].pk, journal_id=night.journal_id)
    post_journal(actor=s["finance"].user, branch_id=s["branch"].pk, journal_id=night.journal_id)
    data = fm.get(DAY_CLOSE).data
    assert data["nightly_charges"]["posted_count"] == 1 and data["readiness"]["can_submit"], data["readiness"]["blockers"]
    submitted = fm.post(AUDIT, dict(action="submit", business_date=day.isoformat(),
                                     fingerprint=data["readiness"]["fingerprint"],
                                     evidence="Completed verified audit evidence"), format="json")
    assert submitted.status_code == 201, submitted.data
    pending = fm.get(DAY_CLOSE).data
    assert pending["status"] == "submitted" and pending["business_date"] == day.isoformat()
    closed = gm.post(AUDIT, dict(action="close", id=submitted.data["id"],
                                 note="Independent verified overnight approval"), format="json")
    assert closed.status_code == 200, closed.data
    rolled = fm.get(DAY_CLOSE).data
    assert rolled["business_date"] == (day+timedelta(days=1)).isoformat()
    assert rolled["last_closed_date"] == day.isoformat()
    assert rolled["calendar_date"] == s["today"].isoformat()
    assert AccommodationNight.objects.filter(folio=s["folio"]).count() == 1


@pytest.mark.django_db
def test_overnight_uses_own_property_and_blocks_legacy_orphan_source(overnight):
    s = overnight
    s["mapping"]()
    fm = s["finance_client"]
    other_data = s["other_client"].get(DAY_CLOSE)
    assert other_data.status_code == 200
    assert not other_data.data["nightly_charges"]["rows"]
    assert "OVERNIGHT-ROOM" not in json.dumps(other_data.data)
    # Source exists without matching night, so never duplicate or relink automatically.
    LedgerJournal.objects.create(branch=s["branch"], period=s["period"],
                                 source_key=f"pms-night:{s['folio'].pk}:{s['day']}",
                                 business_date=s["day"], evidence="Legacy orphan journal",
                                 prepared_by=s["finance"].user)
    data = fm.get(DAY_CLOSE).data
    assert data["nightly_charges"]["blocked_count"] == 1
    assert not data["can_prepare"]
    assert "Unlinked" in data["nightly_charges"]["rows"][0]["reason"]
    payload = dict(action="prepare", business_date=data["business_date"], fingerprint=data["fingerprint"])
    response = fm.post(DAY_CLOSE, payload, format="json")
    assert response.status_code == 200 and response.data["created"] == 0
    assert AccommodationNight.objects.count() == 0
    assert LedgerJournal.objects.filter(source_key=f"pms-night:{s['folio'].pk}:{s['day']}").count() == 1


@pytest.mark.django_db
def test_overnight_refuses_contract_date_exception_and_detects_changed_evidence(overnight):
    s = overnight
    s["mapping"]()
    fm = s["finance_client"]
    old = fm.get(DAY_CLOSE).data
    # Synthetic correction of agreed evidence changes fingerprint even though
    # gross totals and stay counts are identical.
    StayRateAgreement.objects.filter(reservation=s["r"]).update(evidence="Different contract evidence")
    payload = dict(action="prepare", business_date=old["business_date"], fingerprint=old["fingerprint"])
    assert fm.post(DAY_CLOSE, payload, format="json").status_code == 400
    assert AccommodationNight.objects.count() == 0
    Reservation.objects.filter(pk=s["r"].pk).update(arrival_date=s["day"]-timedelta(days=1))
    data = fm.get(DAY_CLOSE).data
    assert not data["can_prepare"]
    assert data["nightly_charges"]["blocked_count"] == 1
    assert "dates differ" in data["nightly_charges"]["rows"][0]["reason"]


@pytest.mark.django_db
def test_combined_retail_branch_cannot_preview_hospitality_day_close(overnight):
    s = overnight
    with override_settings(AXIS_DEPLOYMENT_PROFILE="combined",
                           AXIS_INDUSTRY_MODULES=("core","hospitality","retail_catalogue"),
                           AXIS_COMBINED_BRANCH_SECTORS={str(s["branch"].pk):"retail", str(s["c"]["b"].pk):"hospitality"}):
        assert s["finance_client"].get(DAY_CLOSE).status_code in (403, 404)

@pytest.mark.django_db
def test_overnight_uses_exact_dated_contract_terms_not_legacy_header(overnight, monkeypatch):
    s = overnight
    s["mapping"]()
    from apps.front_office_booking import pricing
    def dated_terms(agreement, night):
        assert agreement.reservation_id == s["r"].pk
        assert night == s["day"]
        return Decimal("236000"), Decimal("18")
    # The group-booking module owns the immutable nightly schedule. This test
    # ensures the overnight batch and existing GL source validator consume
    # its dated terms instead of reusing the legacy agreement-header rate.
    monkeypatch.setattr(pricing, "contracted_night", dated_terms)
    data = s["finance_client"].get(DAY_CLOSE).data
    assert data["nightly_charges"]["eligible_gross"] == "236000.00"
    response = s["finance_client"].post(DAY_CLOSE, dict(
        action="prepare", business_date=data["business_date"], fingerprint=data["fingerprint"]
    ), format="json")
    assert response.status_code == 201, response.data
    night = AccommodationNight.objects.get(folio=s["folio"], night=s["day"])
    assert night.gross == Decimal("236000") and night.net == Decimal("200000")
