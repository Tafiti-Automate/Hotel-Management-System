"""Controlled overnight preparation for the next sequential hotel audit date.

The immutable HotelNightAudit close record is the only source of rollover.
This service does NOT change the civil/business transaction date used by
native POS, reservations, payment, and ledger services. It never posts or
approves a journal or automatically closes a property.
"""
from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.departments.models import Branch
from apps.finance.ledger_models import LedgerAccount, LedgerJournal, OperationalAccountMapping
from apps.finance.ledger_service import prepare_journal
from apps.finance.operational_mapping import approved_accounts
from apps.hospitality.accommodation_billing import split_tax, validate_night_post
from apps.hospitality.models import AccommodationNight, GuestCheckout, GuestFolio, HotelNightAudit, Reservation
from apps.hospitality.night_audit import fingerprint, next_date, report
from apps.hospitality.services import assigned_employee, require_property
from apps.materials_control.models import FiscalPeriod
from core.combined_workspace import require_branch_sector

ZERO = Decimal("0.00")
READ_ROLES = ("Financial Manager", "General Manager", "Front Office Manager")
MAX_STAYS = 5000
MAX_DRAFTS = 500
NOTICE = (
    "The next sequential reconciliation date advances only after the existing "
    "Financial Manager and independent General Manager night-audit close. "
    "Calendar-based transaction dating is unchanged. Batch preparation creates "
    "draft accommodation journals only; Finance and General Management must "
    "approve/post them separately, resolve all blockers, then submit and close "
    "the existing night audit. No automatic payments, checkout, posting or closing."
)


def require_hospitality(branch_id):
    modules = getattr(settings, "AXIS_INDUSTRY_MODULES", None)
    if modules is not None and "hospitality" not in modules:
        raise NotFound("Hospitality is not enabled in this installation.")
    require_branch_sector(branch_id, "hospitality")
    if not Branch.objects.filter(pk=branch_id, is_active=True).exists():
        raise NotFound("Active hospitality property required.")


def scope(user, *, prepare=False):
    roles = ("Financial Manager",) if prepare else READ_ROLES
    if (not getattr(user, "is_authenticated", False) or not user.is_active
            or user.is_superuser or not user.groups.filter(name__in=roles).exists()):
        raise PermissionDenied("Assigned hotel finance or front-office audit role required.")
    employee = assigned_employee(user)
    require_property(user, employee.branch_id)
    require_hospitality(employee.branch_id)
    return employee.branch_id


def money(value):
    return format(value, ".2f") if value is not None else None


def date_string(day):
    return day.isoformat() if day is not None else None


def _mapping(branch):
    """Only a currently approved independent source-account mapping can automate draft preparation."""
    mapping = OperationalAccountMapping.objects.filter(
        branch_id=branch, outlet__isnull=True, profile="accommodation", status="approved",
    ).select_related("reviewed_by").first()
    if not mapping or not mapping.reviewed_by_id or not mapping.reviewed_at or mapping.prepared_by_id == mapping.reviewed_by_id:
        return None, {}, "Approve a separate property-level accommodation account mapping first."
    try:
        codes = approved_accounts(branch, "accommodation")
    except (ValidationError, PermissionDenied, NotFound):
        return None, {}, "Approved accommodation accounts are inactive or inconsistent. Review Finance mapping."
    if not codes:
        return None, {}, "Approved accommodation accounts are unavailable."
    accounts = {row.code: row for row in LedgerAccount.objects.filter(
        branch_id=branch, code__in=codes.values(), is_active=True
    )}
    if set(codes.values()) != set(accounts):
        return None, {}, "Approved accommodation account records are unavailable."
    return mapping, codes, None


def _contracted_terms(agreement, day):
    # Booking extension preserves legacy fixed-rate agreements and supplies
    # immutable date-specific terms for multi-night pricing.
    from apps.front_office_booking.pricing import contracted_night
    return contracted_night(agreement, day)


def _linked_night_status(night, branch, gross, rate):
    if (night.journal.branch_id != branch or night.journal.business_date != night.night
            or night.agreement.reservation_id != night.folio.reservation_id
            or night.journal.source_key != f"pms-night:{night.folio_id}:{night.night}"):
        return "blocked", "Existing nightly charge has inconsistent property or journal links."
    if (night.gross != gross or (night.net, night.tax) != split_tax(gross, rate)):
        return "blocked", "Existing nightly charge differs from its contracted rate."
    if night.journal.status not in ("draft", "approved", "posted"):
        return "blocked", "Unknown nightly journal status; review with Finance."
    return night.journal.status, ""


def _preview(branch):
    """Produce the exact rows and evidence hash for the next sequential audit cutoff."""
    require_hospitality(branch)
    today = timezone.localdate()
    day = next_date(branch)
    last = HotelNightAudit.objects.filter(branch_id=branch, status="closed").order_by("-business_date").first()
    active = HotelNightAudit.objects.filter(branch_id=branch, business_date=day, status="submitted").first()
    global_blockers = []
    if day >= today:
        global_blockers.append("The next reconciliation date has not completed.")
    if active:
        global_blockers.append("The sequential audit is already submitted; resolve the review first.")
    if HotelNightAudit.objects.filter(branch_id=branch, business_date=day, status="closed").exists():
        global_blockers.append("This date is already closed.")
    periods = list(FiscalPeriod.objects.filter(
        branch_id=branch, start_date__lte=day, end_date__gte=day,
    ).order_by("pk").values_list("pk", "status"))
    if len(periods) != 1 or periods[0][1] != FiscalPeriod.STATUS_OPEN:
        global_blockers.append("Exactly one open fiscal period is required.")
    openings = list(LedgerJournal.objects.filter(
        branch_id=branch, is_opening=True, status="posted", business_date__lt=day,
    ).order_by("pk").values_list("pk", "business_date"))
    if len(openings) != 1:
        global_blockers.append("Exactly one verified posted opening balance must precede this date.")
    mapping, codes, mapping_issue = _mapping(branch)
    if mapping_issue:
        global_blockers.append(mapping_issue)

    # Current stay records are considered only when actual check-in preceded
    # the cutoff; reservations with no check-in evidence are never billed.
    stays = list(Reservation.objects.filter(
        branch_id=branch, checked_in_at__date__lte=day,
    ).filter(Q(status=Reservation.STATUS_CHECKED_IN) | Q(departure_date__gte=day)
             | Q(folio__checkout_record__closed_at__date__gt=day)).select_related(
        "room", "rate_agreement__plan__room_type", "rate_agreement__agreed_by", "folio",
    ).order_by("pk")[:MAX_STAYS + 1])
    if len(stays) > MAX_STAYS:
        raise ValidationError("Too many historical stay records for one preview; contact Finance to reconcile the data scope.")
    folios = {r.pk: getattr(r, "folio", None) for r in stays}
    scoped_folios = [f.pk for f in folios.values() if f and f.branch_id == branch]
    checkouts = {c.folio_id: c for c in GuestCheckout.objects.filter(folio_id__in=scoped_folios)}
    nights = {n.folio_id: n for n in AccommodationNight.objects.filter(
        folio_id__in=scoped_folios, night=day,
    ).select_related("journal", "agreement", "folio").order_by("pk")}
    # Detect journal source-key collision even when legacy rows lost their
    # OneToOne source linkage. Never create a replacement or overwrite GL.
    expected_keys = {f"pms-night:{folio_id}:{day}" for folio_id in scoped_folios}
    orphan_keys = set(LedgerJournal.objects.filter(
        branch_id=branch, source_key__in=expected_keys
    ).values_list("source_key", flat=True))

    rows = []
    candidates = []
    evidence = []
    for stay in stays:
        entered = timezone.localtime(stay.checked_in_at).date()
        if entered > day:
            continue
        folio = folios[stay.pk]
        if folio is not None and folio.branch_id != branch:
            # Do not expose any linked record identifier outside the property.
            folio = None
        departure = checkouts.get(folio.pk) if folio else None
        left = timezone.localtime(departure.closed_at).date() if departure else None
        if left is not None and left <= day:
            continue  # The guest left before the night began.
        # Finished historical stays with no verified departure may have already
        # been resolved outside this operational pilot. Never invent a new charge.
        if stay.status != Reservation.STATUS_CHECKED_IN and left is None and stay.departure_date < day:
            continue
        agreement = getattr(stay, "rate_agreement", None)
        n = nights.get(folio.pk) if folio else None
        # Only property-linked rate plan references may enter the prepared evidence.
        valid_rate = (agreement is not None
                      and agreement.plan.room_type.branch_id == branch
                      and agreement.reservation_id == stay.pk
                      and agreement.agreed_by.branch_id == branch)
        gross = rate = None
        if valid_rate:
            try:
                gross, rate = _contracted_terms(agreement, day)
                if gross <= ZERO or rate < ZERO or rate > Decimal("100"):
                    valid_rate = False
            except (DjangoValidationError, ValidationError, ValueError, TypeError):
                valid_rate = False
        status = "eligible"
        reason = ""
        if not stay.room_id or stay.room.branch_id != branch:
            status, reason = "blocked", "Missing or inconsistent property room assignment."
        elif entered != stay.arrival_date or not stay.arrival_date <= day < stay.departure_date:
            status, reason = "blocked", "Actual or contracted stay dates differ; resolve the exception manually."
        elif folio is None:
            status, reason = "blocked", "Open property folio is required."
        elif not valid_rate:
            status, reason = "blocked", "A verified contracted property stay rate is required."
        elif n is not None:
            status, reason = _linked_night_status(n, branch, gross, rate)
        elif stay.status != Reservation.STATUS_CHECKED_IN or folio.status != "open" or departure is not None:
            status, reason = "blocked", "The stay no longer has an open checked-in folio; review missing charge manually."
        elif f"pms-night:{folio.pk}:{day}" in orphan_keys:
            status, reason = "blocked", "Unlinked nightly journal exists. Finance must reconcile the existing source."
        elif active:
            status, reason = "blocked", "The night audit is submitted; review or reject before preparing more drafts."
        elif day >= today:
            status, reason = "blocked", "Only completed contracted nights can be prepared."
        gross = gross if valid_rate else None
        net, tax = split_tax(gross, rate) if gross is not None else (None, None)
        if status == "eligible":
            candidates.append((folio, agreement, gross, rate))
        rows.append({
            "reservation_id": str(stay.pk), "reservation": stay.reference,
            "room": stay.room.number if stay.room_id and stay.room.branch_id == branch else "",
            "folio_id": str(folio.pk) if folio else None, "night": day.isoformat(),
            "status": status, "reason": reason, "gross": money(gross), "net": money(net),
            "tax": money(tax), "journal_id": str(n.journal_id) if n and n.journal.branch_id == branch else None,
        })
        # Include item identities, exact timestamps, financial source evidence,
        # mapping and scope in the revalidation digest (not merely count or sum).
        evidence.append([
            str(stay.pk), stay.updated_at.isoformat(), stay.status,
            date_string(stay.arrival_date), date_string(stay.departure_date),
            stay.checked_in_at.isoformat(), str(stay.room_id),
            str(folio.pk) if folio else None, folio.status if folio else None,
            folio.updated_at.isoformat() if folio else None,
            departure.closed_at.isoformat() if departure else None,
            str(agreement.pk) if valid_rate else None,
            money(gross) if valid_rate else None,
            money(rate) if valid_rate else None,
            agreement.evidence if valid_rate else None,
            str(n.pk) if n else None, str(n.journal_id) if n else None,
            n.journal.status if n else None, status, reason,
        ])
    counts = {key: sum(row["status"] == key for row in rows) for key in (
        "eligible", "draft", "approved", "posted", "blocked",
    )}
    if len(candidates) > MAX_DRAFTS:
        global_blockers.append("More than 500 eligible drafts; Finance must prepare smaller folio batches manually.")
    # The report service owns authoritative close blockers and previous-review
    # fingerprint; the preparation hash independently includes exact rows.
    readiness = report(branch, day)
    payload = {
        "business_date": day.isoformat(), "next_audit_date": day.isoformat(),
        "last_closed_date": date_string(last.business_date) if last else None,
        "calendar_date": today.isoformat(),
        "status": "submitted" if active else "awaiting_completion" if day >= today else "open",
        "audit_id": str(active.pk) if active else None,
        "readiness": readiness,
        "nightly_charges": {
            "rows": rows, "eligible_count": counts["eligible"], "draft_count": counts["draft"],
            "approved_count": counts["approved"], "posted_count": counts["posted"],
            "blocked_count": counts["blocked"], "blockers": global_blockers,
            "eligible_gross": money(sum((gross for _, _, gross, _ in candidates), ZERO)),
        },
        "can_prepare": bool(candidates and not global_blockers),
        "notice": NOTICE,
    }
    hash_input = {
        "branch": str(branch), "date": day.isoformat(), "calendar": today.isoformat(),
        "last_close": [str(last.pk), last.fingerprint] if last else None,
        "submission": str(active.pk) if active else None,
        "periods": [[str(pk), status] for pk, status in periods],
        "openings": [[str(pk), opened.isoformat()] for pk, opened in openings],
        "mapping": [str(mapping.pk), mapping.reviewed_at.isoformat(), codes] if mapping else None,
        "rows": evidence, "blockers": global_blockers,
        "audit_fingerprint": readiness["fingerprint"],
    }
    payload["fingerprint"] = fingerprint(hash_input)
    return payload, candidates, codes


def preview(branch_id):
    """Scheduled/read-only preview shares precisely the same preparation rules."""
    return _preview(branch_id)[0]


@transaction.atomic
def prepare_completed_nights(*, actor, day, expected_fingerprint):
    """Prepare exact eligible drafts under the same parent Branch lock as PMS/GL."""
    branch = scope(actor, prepare=True)
    Branch.objects.select_for_update().get(pk=branch)
    data, candidates, codes = _preview(branch)
    if data["business_date"] != day.isoformat():
        raise ValidationError("The sequential audit date changed; refresh the overnight preview.")
    if data["fingerprint"] != expected_fingerprint:
        raise ValidationError("Overnight preparation evidence changed; refresh the preview.")
    if data["nightly_charges"]["blockers"]:
        raise ValidationError(data["nightly_charges"]["blockers"])
    if not candidates:
        return {"created": 0, "journal_ids": [], "preview": data}
    created = []
    for folio, agreement, gross, rate in candidates:
        # The parent property lock serializes the existing finance/PMS routes.
        # Lock the exact folio too; do not create any row if it changed.
        locked = GuestFolio.objects.select_for_update().filter(
            pk=folio.pk, branch_id=branch, status="open", reservation__branch_id=branch,
            reservation__status=Reservation.STATUS_CHECKED_IN,
        ).first()
        if not locked or AccommodationNight.objects.filter(folio=locked, night=day).exists():
            raise ValidationError("Stay or nightly charge changed; refresh the overnight preview.")
        if _contracted_terms(agreement, day) != (gross, rate):
            raise ValidationError("Nightly contracted pricing changed; refresh the preview.")
        net, tax = split_tax(gross, rate)
        lines = [(codes["receivable"], gross, ZERO),
                 (codes["revenue"], ZERO, net)]
        if tax:
            lines.append((codes["tax"], ZERO, tax))
        try:
            journal = prepare_journal(
                actor=actor, branch_id=branch, source_key=f"pms-night:{locked.pk}:{day}",
                business_date=day,
                evidence=f"{locked.reservation.reference} · {agreement.plan_name} · {day} · {agreement.evidence}",
                lines=lines,
            )
            AccommodationNight.objects.create(
                folio=locked, agreement=agreement, night=day,
                gross=gross, net=net, tax=tax, journal=journal,
            )
            validate_night_post(journal)
        except DjangoValidationError as exc:
            # Exception escapes this outer transaction; all prepared drafts roll back.
            raise ValidationError(exc.messages) from exc
        created.append(str(journal.pk))
    return {"created": len(created), "journal_ids": created, "preview": preview(branch)}
