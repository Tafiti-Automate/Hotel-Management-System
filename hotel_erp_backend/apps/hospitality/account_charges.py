"""Native noncash POS targets. Limits are explicitly approved configuration.

Until payment allocations exist, cumulative native charges are treated as
outstanding; never infer a credit balance from the global customer master.
"""
from decimal import Decimal
from uuid import UUID

from django.db.models import Sum
from rest_framework.exceptions import ValidationError

from apps.customers.models import Customer
from apps.hospitality.models import GuestFolio, POSAccountCharge, POSMembership, Reservation
from apps.hospitality.settlement_preflight import money_amount


def account_config(cfg, method):
    value = cfg.get(method) if cfg else None
    return value if isinstance(value, dict) and value.get("enabled") is True else None


def account_targets(check, cfg):
    result = []
    if check.reservation_id:
        room=account_config(cfg,"room_charge")
        if check.room_service_delivered_at and room and isinstance(room.get("limits"),dict):
            from apps.hospitality.room_service import eligible_folios
            for folio in eligible_folios(check.branch_id).filter(reservation_id=check.reservation_id):
                if str(folio.pk) in room["limits"]:
                    result.append({"method":"room_charge","id":str(folio.pk),"label":check.table_reference})
        return result
    credit = account_config(cfg, "credit_sale")
    if credit and isinstance(credit.get("limits"), dict):
        members = POSMembership.objects.filter(branch_id=check.branch_id, is_active=True, customer__is_active=True)
        for member in members.select_related("customer").order_by("customer__name"):
            if str(member.customer_id) in credit["limits"]:
                result.append({"method":"credit_sale", "id":str(member.customer_id),
                               "label":member.membership_number+" · "+member.customer.name})
    room = account_config(cfg, "room_charge")
    if room and isinstance(room.get("limits"), dict):
        folios = GuestFolio.objects.filter(branch_id=check.branch_id, status="open",
            reservation__branch_id=check.branch_id, reservation__status=Reservation.STATUS_CHECKED_IN,
            reservation__customer__is_active=True).select_related("reservation__room","reservation__customer")
        for folio in folios:
            if str(folio.pk) in room["limits"]:
                result.append({"method":"room_charge", "id":str(folio.pk),
                    "label":folio.reservation.room.number+" · "+folio.reservation.customer.name})
    from apps.hospitality.models import POSSettlementAuthorization
    from apps.hospitality.settlement_authorizations import SPECIAL_METHODS
    from django.utils import timezone
    today=timezone.localdate()
    for row in POSSettlementAuthorization.objects.filter(branch_id=check.branch_id,outlet_id=check.outlet_id,status="approved",starts_on__lte=today,ends_on__gte=today,method__in=SPECIAL_METHODS).order_by("label"):
        if account_config(cfg,row.method):
            result.append({"method":row.method,"id":str(row.pk),"label":row.label})
    return result


def resolve_target(check, cfg, method, target_id, gross):
    config = account_config(cfg, method)
    if not config or not isinstance(config.get("limits"), dict):
        raise ValidationError("This account settlement method is not enabled.")
    try:
        target_id = UUID(str(target_id))
    except (ValueError, TypeError):
        raise ValidationError("Select a valid approved settlement account.")
    limits = config["limits"]
    if str(target_id) not in limits:
        raise ValidationError("Target has no approved charge limit.")
    limit = money_amount(limits[str(target_id)])
    folio = None
    charges = POSAccountCharge.objects.filter(pos_check__branch_id=check.branch_id, method=method)
    if method == "credit_sale":
        if not POSMembership.objects.filter(branch_id=check.branch_id, customer_id=target_id, is_active=True).exists():
            raise ValidationError("An active property membership is required.")
        customer = Customer.objects.select_for_update().filter(pk=target_id,is_active=True).first()
        if not customer or (check.membership_id and check.membership.customer_id != customer.pk):
            raise ValidationError("Credit customer does not match this bill.")
        charges = charges.filter(customer=customer)
    elif method == "room_charge":
        folio = GuestFolio.objects.select_for_update().filter(pk=target_id,branch_id=check.branch_id,status="open").first()
        if not folio:
            raise ValidationError("Open folio at this property required.")
        reservation = Reservation.objects.select_for_update().filter(pk=folio.reservation_id,
            branch_id=check.branch_id,status=Reservation.STATUS_CHECKED_IN,customer__is_active=True).first()
        if not reservation or (check.reservation_id and check.reservation_id != reservation.pk):
            raise ValidationError("The folio must match an active checked-in reservation.")
        customer = reservation.customer
        if check.membership_id and check.membership.customer_id != customer.pk:
            raise ValidationError("Room guest does not match the membership on this bill.")
        charges = charges.filter(folio=folio)
    else:
        raise ValidationError("Unsupported account method.")
    used = charges.aggregate(total=Sum("gross"))["total"] or Decimal("0.00")
    if gross + used > limit:
        raise ValidationError("Approved account charge limit would be exceeded.")
    code = config.get("receivable_account")
    if not isinstance(code,str) or not code:
        raise ValidationError("Configure the property receivable ledger account.")
    return customer, folio, code


def charge_payload(charge):
    return {"reference":charge.reference,"check":str(charge.pos_check_id),
            "method":charge.method,"target":str(charge.authorization_id or charge.folio_id or charge.customer_id),
            "business_date":charge.business_date.isoformat(),"currency":"UGX",
            "pax":charge.pos_check.pax,"footer_note":charge.pos_check.footer_snapshot,
            "gross":format(charge.gross,".2f"),"net":format(charge.net,".2f"),
            "tax":format(charge.tax,".2f"),"journal_status":charge.journal.status,
            "status":"charged","recognized_revenue":format(Decimal("0") if charge.method in ("house_use","complimentary") else charge.net,".2f"),
            "notice":"Internal consumption recorded at cost; no revenue or payment." if charge.method in ("house_use","complimentary") else "Prepaid liability redeemed; no new payment received." if charge.method=="meal_plan" else "Receivable recorded. No payment received. Not a fiscal tax invoice."}
