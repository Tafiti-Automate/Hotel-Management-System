"""Room service operations. Delivery is not a payment or folio posting."""
from uuid import UUID
from django.db import transaction, IntegrityError
from django.utils import timezone
from rest_framework.exceptions import ValidationError, PermissionDenied
from apps.departments.models import Branch
from apps.hospitality.models import POSCheck, Reservation, Room, GuestFolio, PropertyGuest
from apps.hospitality.services import require_property, require_outlet
from apps.hospitality.pos_documents import preferences
from apps.inventory.models import StoreLocation

def parse_uuid(value):
    try:
        return UUID(str(value))
    except (ValueError,TypeError):
        raise ValidationError("Valid identifier required.")

def assigned_outlet(user,outlet_id):
    outlet=StoreLocation.objects.filter(pk=parse_uuid(outlet_id),is_active=True).first()
    if not outlet:
        raise PermissionDenied("Assigned active outlet required.")
    employee=require_property(user,outlet.branch_id)
    require_outlet(employee,outlet)
    if not user.groups.filter(name__in=("Waiter","Bartender","Bar Supervisor","Cashier")).exists():
        raise PermissionDenied("Room service operator required.")
    return outlet,employee

def eligible_folios(branch_id):
    return GuestFolio.objects.filter(branch_id=branch_id,status="open",
        reservation__branch_id=branch_id,reservation__status=Reservation.STATUS_CHECKED_IN,
        reservation__room__branch_id=branch_id,reservation__room__status=Room.STATUS_OCCUPIED,
        reservation__room__is_active=True,reservation__customer__is_active=True,
        reservation__customer_id__in=PropertyGuest.objects.filter(branch_id=branch_id).values("customer_id"))

def room_options(user,outlet_id):
    outlet,_=assigned_outlet(user,outlet_id)
    rows=eligible_folios(outlet.branch_id).select_related("reservation__room").order_by("reservation__room__number")
    # No guest name or contact data is exposed to kitchen/POS selection.
    return [{"id":str(row.pk),"room":row.reservation.room.number,
        "open_check":str(POSCheck.objects.filter(reservation_id=row.reservation_id,outlet=outlet,status="open").values_list("pk",flat=True).first() or "")}
        for row in rows]

@transaction.atomic
def open_room_service(user,*,outlet_id,folio_id,request_id,note):
    outlet,employee=assigned_outlet(user,outlet_id)
    if not user.has_perm("hospitality.add_poscheck"):
        raise PermissionDenied("This role cannot open room service orders.")
    folio_id,request_id=parse_uuid(folio_id),parse_uuid(request_id)
    if not isinstance(note,str) or len(note.strip())>250:
        raise ValidationError("Room service note must be at most 250 characters.")
    note=note.strip()
    Branch.objects.select_for_update().get(pk=outlet.branch_id)
    from apps.hospitality.day_close import require_open_day
    require_open_day(outlet.pk)
    folio=eligible_folios(outlet.branch_id).filter(pk=folio_id).first()
    if not folio:
        raise ValidationError("Select an occupied room with an open guest folio at this property.")
    reservation=Reservation.objects.select_for_update().get(pk=folio.reservation_id)
    reference="RS-"+request_id.hex
    existing=POSCheck.objects.filter(reference=reference,branch_id=outlet.branch_id,outlet=outlet).first()
    if existing:
        if existing.reservation_id!=reservation.pk or existing.opened_by_id!=employee.pk or existing.notes!=note:
            raise ValidationError("Request identifier already used for different details.")
        return existing,False
    existing=POSCheck.objects.filter(reservation=reservation,outlet=outlet,status="open").first()
    if existing:
        raise ValidationError("An open room service check exists. Resume it instead.")
    try:
        with transaction.atomic():
            check=POSCheck.objects.create(branch_id=outlet.branch_id,outlet=outlet,reservation=reservation,
                reference=reference,table_reference="Room "+reservation.room.number,notes=note,
                opened_by=employee,assigned_waiter=employee,created_by=user,
                footer_snapshot=preferences(outlet.pk)["footer_note"])
    except IntegrityError as exc:
        raise ValidationError("Room service request already exists; refresh the room list.") from exc
    return check,True

@transaction.atomic
def confirm_delivery(user,check,note):
    employee=require_property(user,check.branch_id)
    require_outlet(employee,check.outlet)
    if not user.groups.filter(name__in=("Waiter","Bartender","Bar Supervisor")).exists() or not user.has_perm("hospitality.change_poscheck"):
        raise PermissionDenied("Assigned room service operator required.")
    if not isinstance(note,str) or not 8<=len(note.strip())<=250:
        raise ValidationError("Record an 8–250 character delivery confirmation.")
    note=note.strip()
    Branch.objects.select_for_update().get(pk=check.branch_id)
    check=POSCheck.objects.select_for_update().get(pk=check.pk)
    if not check.reservation_id or check.status!="open":
        raise ValidationError("An open room service check is required.")
    if check.room_service_delivered_at:
        if check.room_service_delivered_by_id==employee.pk and check.room_service_delivery_note==note:
            return check
        raise ValidationError("Delivery was already recorded.")
    if not eligible_folios(check.branch_id).filter(reservation_id=check.reservation_id).exists():
        raise ValidationError("Guest room or folio is no longer eligible.")
    from apps.hospitality.electronic_evidence import require_unheld
    require_unheld(check)
    lines=check.order_lines.filter(voided_at__isnull=True)
    if not lines.exists() or lines.exclude(kitchen_ticket__status="ready").exists() or lines.filter(kitchen_ticket__isnull=True).exists():
        raise ValidationError("All active items must be dispatched and ready before confirming delivery.")
    check.room_service_delivered_at=timezone.now()
    check.room_service_delivered_by=employee
    check.room_service_delivery_note=note
    check.save(update_fields=("room_service_delivered_at","room_service_delivered_by","room_service_delivery_note","updated_at"))
    return check
