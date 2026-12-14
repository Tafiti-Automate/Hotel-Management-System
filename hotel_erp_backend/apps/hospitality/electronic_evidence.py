"""Independent manual statement matching; never collect or post electronic funds."""
from decimal import Decimal
import re

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.departments.models import Branch
from apps.hospitality.models import CashierSession, POSCheck, POSElectronicEvidence
from apps.hospitality.services import require_property, require_outlet
from apps.hospitality.settlement_preflight import bill_fingerprint, validate_tender
from apps.hospitality.extra_charges import extra_amount, validate_fee_for_settlement


def evidence_enabled(outlet_id):
    raw = getattr(settings, "POS_ELECTRONIC_EVIDENCE_OUTLETS", "")
    return str(outlet_id) in {part.strip() for part in raw.split(",") if part.strip()}


def settlement_enabled(outlet_id,channel):
    from apps.hospitality.cash_config import cash_config
    cfg=cash_config(outlet_id)
    policy=cfg.get("electronic_settlement") if cfg else None
    return bool(evidence_enabled(outlet_id) and isinstance(policy,dict) and policy.get("enabled") is True and policy.get("statement_matching_approved") is True and channel in ("mobile_money","card","bank_transfer") and isinstance(policy.get("channels"),list) and channel in policy["channels"])

def mixed_enabled(outlet_id,channel):
    from apps.hospitality.cash_config import cash_config
    cfg=cash_config(outlet_id)
    policy=cfg.get("electronic_settlement") if cfg else None
    return bool(settlement_enabled(outlet_id,channel) and policy.get("mixed_cash_enabled") is True)

def require_unheld(pos_check):
    if pos_check.electronic_evidence.filter(status__in=("pending", "matched")).exists():
        raise ValidationError("Electronic evidence is awaiting resolution. Do not collect another payment or change the bill.")
    if pos_check.order_lines.filter(kitchen_cancellations__status="pending").exists():
        raise ValidationError("A kitchen cancellation awaits chef review. Resolve before changing or settling the bill.")


def snapshot(pos_check):
    return list(pos_check.order_lines.select_for_update().order_by("pk").values(
        "id", "quantity", "unit_price_snapshot", "line_total", "voided_at"))


def evidence_payload(row):
    from .provider_payments import payload as provider_payload
    attempt=getattr(row,'provider_attempt',None)
    return {
        **(provider_payload(attempt) if attempt else {}),
        "id": str(row.pk), "check": str(row.pos_check_id),
        "check_reference": row.pos_check.reference, "outlet": row.pos_check.outlet.name,
        "channel": row.channel, "reference": row.reference,
        "amount": format(row.amount, ".2f"), "cash_due":format(row.planned_cash_amount,".2f"), "currency": "UGX",
        "business_date": row.business_date.isoformat(), "status": row.status,
        "review_note": row.review_note,
        "bill_fingerprint": row.fingerprint,
        "settlement_enabled": row.status=="matched" and row.business_date==timezone.localdate() and row.session.status=="open" and (mixed_enabled(row.pos_check.outlet_id,row.channel) if row.planned_cash_amount else settlement_enabled(row.pos_check.outlet_id,row.channel)),
        "receipt_number": row.receipt.receipt_number if row.status=="settled" else None,
        "notice": "Electronic sale recorded to clearing; not till cash or fiscal invoice." if row.status=="settled" else "Evidence only. No payment, receipt, stock movement or journal posted.",
    }


@transaction.atomic
def submit_evidence(user, pos_check, *, channel, reference, amount, fingerprint, mixed=False):
    employee = require_property(user, pos_check.branch_id)
    require_outlet(employee, pos_check.outlet)
    if not user.groups.filter(name="Cashier").exists() or not user.has_perm("hospitality.change_poscheck"):
        raise PermissionDenied("Only an assigned cashier may submit payment evidence.")
    Branch.objects.select_for_update().get(pk=pos_check.branch_id)
    pos_check = POSCheck.objects.select_for_update().get(pk=pos_check.pk)
    require_outlet(employee, pos_check.outlet)
    if not evidence_enabled(pos_check.outlet_id):
        raise ValidationError("Electronic evidence is not enabled for this outlet.")
    if channel not in ("mobile_money", "card", "bank_transfer"):
        raise ValidationError("Select a supported payment channel.")
    if not isinstance(reference, str):
        raise ValidationError("Enter the provider transaction reference.")
    reference = reference.strip().upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9._/-]{2,99}", reference):
        raise ValidationError("Use a transaction reference of 3–100 letters, digits or . _ / -.")
    rows = snapshot(pos_check)
    current = bill_fingerprint(pos_check, rows)
    if fingerprint != current or pos_check.status != POSCheck.STATUS_OPEN:
        raise ValidationError("The open bill has changed. Refresh before submitting evidence.")
    if not any(not row["voided_at"] for row in rows):
        raise ValidationError("At least one active menu item is required.")
    if pos_check.reservation_id:
        raise ValidationError("Room service uses its matching guest folio, not electronic evidence.")
    from apps.hospitality.deposits import require_no_unapplied_deposit
    require_no_unapplied_deposit(pos_check)
    validate_fee_for_settlement(pos_check)
    total = sum((r["line_total"] for r in rows if not r["voided_at"]), Decimal("0.00")) + extra_amount(pos_check)
    if not isinstance(mixed,bool):raise ValidationError("Invalid mixed tender selection.")
    if mixed and not mixed_enabled(pos_check.outlet_id,channel):raise ValidationError("Mixed tender is not enabled for this outlet and channel.")
    amount, _, _ = validate_tender("mixed" if mixed else "electronic", total, amount, reference)
    cash_due=total-amount
    previous = POSElectronicEvidence.objects.filter(channel=channel, reference=reference).first()
    if previous:
        if (previous.pos_check_id == pos_check.pk and previous.session.cashier_id == employee.pk
                and previous.amount == amount and previous.planned_cash_amount==cash_due and previous.fingerprint == current):
            return previous, False
        raise ValidationError("This transaction reference is already recorded; contact Finance.")
    if channel=="bank_transfer":
        from .models import MembershipReceipt,FolioSettlement,ElectronicClearingPayout,CustomerCreditReceipt
        from apps.finance.event_finance_models import EventAdvance
        if EventAdvance.objects.filter(booking__branch_id=pos_check.branch_id,reference__iexact=reference).exists():raise ValidationError('Reference already used for an event advance.')
        if CustomerCreditReceipt.objects.filter(branch_id=pos_check.branch_id,reference__iexact=reference).exists():raise ValidationError('Reference already used for a customer credit receipt.')
        if ElectronicClearingPayout.objects.filter(branch_id=pos_check.branch_id,reference__iexact=reference).exists():raise ValidationError('Reference already used for an electronic clearing payout.')
        if MembershipReceipt.objects.filter(branch_id=pos_check.branch_id,reference__iexact=reference).exists() or FolioSettlement.objects.filter(branch_id=pos_check.branch_id,reference__iexact=reference,deposit__isnull=True).exists():
            raise ValidationError("Reference already used for a guest or membership payment.")
    require_unheld(pos_check)
    session = CashierSession.objects.select_for_update().filter(
        branch_id=pos_check.branch_id, outlet_id=pos_check.outlet_id,
        cashier=employee, status=CashierSession.STATUS_OPEN).first()
    if not session:
        raise ValidationError("Open your own till at this outlet first.")
    from apps.hospitality.day_close import require_open_day
    require_open_day(pos_check.outlet_id)
    if timezone.localdate(session.opened_at)!=timezone.localdate():
        raise ValidationError("Open today\x27s till first.")
    try:
        with transaction.atomic():
            row = POSElectronicEvidence.objects.create(pos_check=pos_check, session=session,
                channel=channel, reference=reference, fingerprint=current, amount=amount,planned_cash_amount=cash_due,
                business_date=timezone.localdate())
    except IntegrityError as exc:
        raise ValidationError("Reference or bill already has electronic evidence.") from exc
    return row, True


@transaction.atomic
def review_evidence(user, branch_id, evidence_id, *, decision, note):
    employee = require_property(user, branch_id)
    if not user.groups.filter(name="Financial Manager").exists():
        raise PermissionDenied("Financial Manager review required.")
    if decision not in ("matched", "rejected") or not isinstance(note, str) or not 12 <= len(note.strip()) <= 500:
        raise ValidationError("Choose a decision and record a 12–500 character statement reference or rejection reason.")
    Branch.objects.select_for_update().get(pk=branch_id)
    row = POSElectronicEvidence.objects.filter(pk=evidence_id, pos_check__branch_id=branch_id).first()
    if not row:
        raise NotFound("Evidence not found in this property.")
    pos_check = POSCheck.objects.select_for_update().get(pk=row.pos_check_id)
    row = POSElectronicEvidence.objects.select_for_update().get(pk=row.pk)
    if row.session.cashier_id == employee.pk or row.session.cashier.user_id == user.pk:
        raise PermissionDenied("An independent reviewer is required.")
    if row.status != "pending":
        raise ValidationError("Evidence has already been reviewed.")
    attempt=getattr(row,'provider_attempt',None)
    if attempt and (attempt.status!='successful' or decision!='matched'):
        raise ValidationError('MTN requests require authenticated successful status before matching. Uncertain requests cannot be manually released.')
    if decision == "matched" and (pos_check.status != POSCheck.STATUS_OPEN or
            bill_fingerprint(pos_check, snapshot(pos_check)) != row.fingerprint):
        raise ValidationError("Bill changed; investigate before matching.")
    row.status, row.review_note = decision, note.strip()
    row.reviewed_by, row.reviewed_at = user, timezone.now()
    row.save(update_fields=("status", "review_note", "reviewed_by", "reviewed_at"))
    return row
