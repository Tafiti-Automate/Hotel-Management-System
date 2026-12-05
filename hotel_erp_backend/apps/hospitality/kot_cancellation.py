"""Audited cancellation of dispatched but unprepared orders."""
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError, PermissionDenied
from apps.departments.models import Branch
from apps.hospitality.models import KOTCancellation, KitchenOrderTicket, POSCheck, POSOrderLine
from apps.hospitality.services import require_property, require_outlet
from apps.hospitality.bill_operations import supervisor, as_uuid
from apps.hospitality.settlement_preflight import bill_fingerprint

def require_no_payment(check):
    if check.status != POSCheck.STATUS_OPEN or hasattr(check,"cash_receipt") or hasattr(check,"account_charge"):
        raise ValidationError("Financially closed checks cannot be cancelled.")
    if check.electronic_evidence.filter(status__in=("pending","matched")).exists():
        raise ValidationError("Resolve electronic payment evidence first.")

def cancellation_payload(row):
    return {"id":str(row.pk),"line":str(row.line_id),"status":row.status,"reason":row.reason,
            "review_note":row.review_note,"created_at":row.created_at.isoformat()}

def latest_cancellation(line):
    row=line.kitchen_cancellations.first()
    return cancellation_payload(row) if row else None

@transaction.atomic
def request_cancellation(user,check,*,line_id,request_id,reason,expected):
    employee=supervisor(user,check)
    line_id,request_id=as_uuid(line_id),as_uuid(request_id)
    if not isinstance(reason,str) or not 8<=len(reason.strip())<=250:
        raise ValidationError("Provide an 8–250 character cancellation reason.")
    reason=reason.strip()
    Branch.objects.select_for_update().get(pk=check.branch_id)
    check=POSCheck.objects.select_for_update().get(pk=check.pk)
    supervisor(user,check)
    prior=KOTCancellation.objects.filter(request_id=request_id,line__pos_check=check).first()
    if prior:
        if prior.line_id!=line_id or prior.requested_by_id!=employee.pk or prior.reason!=reason:
            raise ValidationError("Request identifier already used.")
        return prior,False
    require_no_payment(check)
    rows=list(check.order_lines.select_for_update().values("id","quantity","unit_price_snapshot","line_total","voided_at"))
    if bill_fingerprint(check,rows)!=expected:
        raise ValidationError("Bill changed; refresh before requesting cancellation.")
    line=POSOrderLine.objects.select_for_update().filter(pk=line_id,pos_check=check,voided_at__isnull=True).first()
    if not line or not line.kitchen_ticket_id:
        raise ValidationError("Select an active dispatched kitchen item.")
    ticket=KitchenOrderTicket.objects.select_for_update().get(pk=line.kitchen_ticket_id)
    if ticket.status not in ("new","seen"):
        raise ValidationError("Preparation started; use approved wastage or reversal procedures.")
    if line.kitchen_cancellations.filter(status__in=("pending","approved")).exists():
        raise ValidationError("An active cancellation already exists.")
    try:
        with transaction.atomic():
            row=KOTCancellation.objects.create(line=line,request_id=request_id,reason=reason,requested_by=employee)
    except IntegrityError as exc:
        raise ValidationError("Cancellation request already recorded.") from exc
    return row,True

@transaction.atomic
def review_cancellation(user,ticket,*,cancellation_id,decision,note):
    employee=require_property(user,ticket.branch_id)
    require_outlet(employee,ticket.outlet)
    if not user.groups.filter(name="Chef").exists() or not user.has_perm("hospitality.change_kitchenorderticket"):
        raise PermissionDenied("Assigned chef approval required.")
    if decision not in ("approved","rejected") or not isinstance(note,str) or not 8<=len(note.strip())<=250:
        raise ValidationError("Decision and 8–250 character explanation required.")
    Branch.objects.select_for_update().get(pk=ticket.branch_id)
    check=POSCheck.objects.select_for_update().get(pk=ticket.pos_check_id)
    ticket=KitchenOrderTicket.objects.select_for_update().get(pk=ticket.pk)
    require_no_payment(check)
    row=KOTCancellation.objects.select_for_update().filter(pk=as_uuid(cancellation_id),line__kitchen_ticket=ticket,line__pos_check=check).first()
    if not row or row.status!="pending":
        raise ValidationError("Pending cancellation not found for this ticket.")
    if row.requested_by_id==employee.pk:
        raise PermissionDenied("Independent chef acknowledgement required.")
    if ticket.status not in ("new","seen"):
        raise ValidationError("Preparation has started.")
    line=POSOrderLine.objects.select_for_update().get(pk=row.line_id)
    if line.voided_at:
        raise ValidationError("Item already voided.")
    row.status=decision;row.reviewed_by=employee;row.reviewed_at=timezone.now();row.review_note=note.strip()
    row.save(update_fields=("status","reviewed_by","reviewed_at","review_note"))
    if decision=="approved":
        line.voided_at=timezone.now();line.voided_by=employee;line.void_reason=("KOT cancellation: "+row.reason)[:250]
        line.save(update_fields=("voided_at","voided_by","void_reason","updated_at"))
        if not ticket.source_lines.filter(voided_at__isnull=True).exists():
            ticket.status=KitchenOrderTicket.STATUS_CANCELLED;ticket.status_changed_by=employee
            ticket.save(update_fields=("status","status_changed_by","updated_at"))
    return row
