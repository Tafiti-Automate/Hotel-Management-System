"""Supervisor-controlled draft bill operations; preserve original line evidence.

Do not move dispatched KOT lines, change financial records, or reprice items.
A split child is a separate check with a descriptive table reference, not a
second active occupancy of the same table.
"""
from decimal import Decimal
from hashlib import sha256
import json
from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError, PermissionDenied

from apps.departments.models import Branch
from apps.employees.models import Employee
from apps.hospitality.models import POSBillOperation, POSCheck, POSOrderLine, POSTable, POSReservation
from apps.hospitality.services import require_property, require_outlet
from apps.hospitality.electronic_evidence import require_unheld
from apps.hospitality.settlement_preflight import bill_fingerprint
from apps.materials_control.models import OutletAssignment

ACTIONS=("split","merge","transfer_table","transfer_waiter","cancel")


def as_uuid(value):
    try:
        return UUID(str(value))
    except (TypeError,ValueError):
        raise ValidationError("Invalid or missing operation identifier.")


def supervisor(user,check):
    employee=require_property(user,check.branch_id)
    require_outlet(employee,check.outlet)
    if not user.groups.filter(name="Bar Supervisor").exists() or not user.has_perm("hospitality.change_poscheck"):
        raise PermissionDenied("Bar Supervisor permission required.")
    return employee


def active_lines(check):
    return list(check.order_lines.select_for_update().filter(voided_at__isnull=True).order_by("pk"))


def fingerprint(check,rows):
    return bill_fingerprint(check,[{"id":r.pk,"quantity":r.quantity,"unit_price_snapshot":r.unit_price_snapshot,
        "line_total":r.line_total,"voided_at":r.voided_at} for r in rows])


def total(rows):
    return sum((row.line_total for row in rows),Decimal("0.00"))


def summary(check,rows):
    return {"id":str(check.pk),"reference":check.reference,"status":check.status,
        "table":str(check.table_id or ""),"table_reference":check.table_reference,
        "waiter":str(check.assigned_waiter_id or check.opened_by_id),
        "total":format(total(rows),".2f"),"lines":[str(row.pk) for row in rows]}


def editable(check):
    if check.status!=POSCheck.STATUS_OPEN:
        raise ValidationError("Only open checks can be adjusted.")
    require_unheld(check)
    if hasattr(check,"cash_receipt") or hasattr(check,"account_charge"):
        raise ValidationError("Financially recorded checks cannot be adjusted.")


def undelivered(rows):
    if any(row.kitchen_ticket_id for row in rows):
        raise ValidationError("Dispatched kitchen items require the kitchen-aware adjustment workflow.")


def retire_line(row,employee,reason):
    row.voided_at=timezone.now();row.voided_by=employee;row.void_reason=reason[:250]
    row.save(update_fields=("voided_at","voided_by","void_reason","updated_at"))


def move_lines(rows,destination,user,employee,event):
    mapping=[]
    for row in rows:
        clone=POSOrderLine.objects.create(pos_check=destination,recipe_id=row.recipe_id,
            client_reference="MOVE-"+row.pk.hex,item_name_snapshot=row.item_name_snapshot,
            quantity=row.quantity,unit_price_snapshot=row.unit_price_snapshot,line_total=row.line_total,
            order_note=row.order_note,entered_by_id=row.entered_by_id,created_by=user)
        retire_line(row,employee,"Moved by "+event)
        mapping.append({"original":str(row.pk),"replacement":str(clone.pk),"amount":format(row.line_total,".2f")})
    return mapping


def operation_payload(event):
    return {"id":str(event.pk),"action":event.action,"source":str(event.source_id),
        "destination":str(event.destination_id or ""),"reason":event.reason,"evidence":event.evidence,
        "created_at":event.created_at.isoformat()}


def waiter_options(check):
    rows=Employee.objects.filter(branch_id=check.branch_id,is_active=True,user__is_active=True,
        user__groups__name__in=("Waiter","Bartender"),
        pk__in=OutletAssignment.objects.filter(outlet_id=check.outlet_id,is_active=True).values("employee_id")).select_related("user").distinct().order_by("user__username")
    return [{"id":str(row.pk),"name":row.user.get_full_name().strip() or row.user.username} for row in rows]


@transaction.atomic
def operate(user,source,*,action,request_id,expected,reason,target=None,lines=None,destination_expected=None):
    employee=supervisor(user,source)
    request_id=as_uuid(request_id)
    if action not in ACTIONS or not isinstance(reason,str) or not 8<=len(reason.strip())<=250:
        raise ValidationError("Select an operation and provide an 8–250 character reason.")
    reason=reason.strip()
    if lines is not None and not isinstance(lines,list):
        raise ValidationError("Line selection must be a list.")
    if lines is not None and len(lines)>200:
        raise ValidationError("Select at most 200 order lines at once.")
    ids=sorted(str(as_uuid(x)) for x in (lines or []))
    if len(ids)!=len(set(ids)):
        raise ValidationError("Duplicate order line selection.")
    if action!="split" and ids:
        raise ValidationError("Only split operations accept line selection.")
    target_id=as_uuid(target) if target else None
    request_hash=sha256(json.dumps([action,str(target_id),ids,expected,destination_expected,reason],separators=(",",":")).encode()).hexdigest()
    Branch.objects.select_for_update().get(pk=source.branch_id)
    source=POSCheck.objects.select_for_update().get(pk=source.pk)
    supervisor(user,source)
    prior=POSBillOperation.objects.filter(source=source,request_id=request_id).first()
    if prior:
        if prior.request_hash!=request_hash or prior.actor_id!=employee.pk:
            raise ValidationError("Operation request was already used for different details.")
        return prior,False
    editable(source)
    rows=active_lines(source)
    if expected!=fingerprint(source,rows):
        raise ValidationError("Source bill changed. Refresh it before adjusting.")
    before=summary(source,rows)
    destination=None
    evidence={"before":before}
    if action=="split":
        if not ids or len(ids)>=len(rows):
            raise ValidationError("Select some, but not all, active order lines.")
        chosen=[r for r in rows if str(r.pk) in ids]
        if len(chosen)!=len(ids):
            raise ValidationError("Selected items do not belong to the active source bill.")
        undelivered(chosen)
        if source.pos_reservation_id or source.reservation_id:
            raise ValidationError("Linked reservation bills require a dedicated split policy.")
        destination=POSCheck.objects.create(branch_id=source.branch_id,outlet_id=source.outlet_id,
            reference="SPLIT-"+request_id.hex,table_reference=(source.table_reference or "Walk-in")[:24]+" / S",
            membership_id=source.membership_id,opened_by_id=source.opened_by_id,
            assigned_waiter_id=source.assigned_waiter_id,created_by=user)
        evidence["line_moves"]=move_lines(chosen,destination,user,employee,"split "+str(request_id))
    elif action=="merge":
        if not target_id or target_id==source.pk:
            raise ValidationError("Choose a different destination check.")
        destination=POSCheck.objects.select_for_update().filter(pk=target_id,branch_id=source.branch_id,outlet_id=source.outlet_id).first()
        if not destination:
            raise ValidationError("Destination check is outside the assigned outlet.")
        editable(destination)
        if source.membership_id!=destination.membership_id or any((source.pos_reservation_id,source.reservation_id,destination.pos_reservation_id,destination.reservation_id)):
            raise ValidationError("Merge requires matching membership and no linked reservations.")
        dest_rows=active_lines(destination)
        if destination_expected!=fingerprint(destination,dest_rows):
            raise ValidationError("Destination bill changed. Refresh it before merging.")
        if not rows:
            raise ValidationError("Source has no active items.")
        undelivered(rows)
        evidence["destination_before"]=summary(destination,dest_rows)
        evidence["line_moves"]=move_lines(rows,destination,user,employee,"merge "+str(request_id))
        source.status=POSCheck.STATUS_VOID
        source.save(update_fields=("status","updated_at"))
    elif action=="transfer_table":
        if source.pos_reservation_id or source.reservation_id:
            raise ValidationError("Linked reservations require a dedicated table-move workflow.")
        undelivered(rows)
        table=POSTable.objects.select_for_update().filter(pk=target_id,branch_id=source.branch_id,outlet_id=source.outlet_id,is_active=True).first()
        if not table or table.pk==source.table_id:
            raise ValidationError("Choose another active table in this outlet.")
        if POSCheck.objects.filter(table=table,status=POSCheck.STATUS_OPEN).exists():
            raise ValidationError("Destination table is occupied.")
        if POSReservation.objects.filter(table=table,status__in=(POSReservation.STATUS_RESERVED,POSReservation.STATUS_SEATED)).exists():
            raise ValidationError("Destination table has a reservation; resolve it first.")
        source.table=table;source.table_reference=table.code
        try:
            with transaction.atomic():
                source.save(update_fields=("table","table_reference","updated_at"))
        except IntegrityError as exc:
            raise ValidationError("Destination table was occupied concurrently.") from exc
    elif action=="transfer_waiter":
        if str(target_id) not in {row["id"] for row in waiter_options(source)}:
            raise ValidationError("Choose an active waiter or bartender assigned to this outlet.")
        if target_id==(source.assigned_waiter_id or source.opened_by_id):
            raise ValidationError("Check is already assigned to this operator.")
        source.assigned_waiter_id=target_id
        source.save(update_fields=("assigned_waiter","updated_at"))
    elif action=="cancel":
        if source.pos_reservation_id or source.reservation_id:
            raise ValidationError("Linked reservations require their own cancellation workflow.")
        undelivered(rows)
        for row in rows:
            retire_line(row,employee,"Cancelled: "+reason)
        source.status=POSCheck.STATUS_VOID
        source.save(update_fields=("status","updated_at"))
    evidence["after"]=summary(source,active_lines(source))
    if destination:
        evidence["destination_after"]=summary(destination,active_lines(destination))
    event=POSBillOperation.objects.create(source=source,destination=destination,action=action,
        request_id=request_id,request_hash=request_hash,reason=reason,actor=employee,evidence=evidence)
    return event,True
