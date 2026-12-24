"""Cash advances and noncash allocation to matching posted native receivables."""
from decimal import Decimal
from uuid import UUID
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError, PermissionDenied, NotFound
from apps.departments.models import Branch
from apps.finance.ledger_models import LedgerAccount, LedgerJournal, LedgerLine
from apps.finance.ledger_validation import validate_lines
from apps.finance.models import CashFlow, PaymentMethod
from apps.hospitality.models import CashierSession, Reservation, POSReservation, ReservationDeposit, ReservationDepositAllocation, POSAccountCharge
from apps.hospitality.services import require_property, require_outlet
from apps.hospitality.cash_config import cash_config
from apps.hospitality.settlement_preflight import money_amount
from apps.materials_control.models import FiscalPeriod
from core.constants.choices import CashFlowType

ZERO=Decimal("0.00")

def uuid_value(value):
    try:
        return UUID(str(value))
    except (ValueError,TypeError):
        raise ValidationError("Select a valid identifier.")

def note_value(value):
    if not isinstance(value,str) or not 8<=len(value.strip())<=250:
        raise ValidationError("Record an 8–250 character deposit note or evidence.")
    return value.strip()

def sum_amount(rows):
    return rows.aggregate(total=Sum("amount"))["total"] or ZERO

def remaining(row):
    return row.amount-sum_amount(row.allocations.all())-sum_amount(row.folio_settlements.all())

def booking_remaining(booking):
    return sum((remaining(row) for row in booking.cash_deposits.all()),ZERO)

def require_no_unapplied_deposit(check):
    if check.pos_reservation_id and booking_remaining(check.pos_reservation)>ZERO:
        raise ValidationError("This reservation has an unapplied deposit. Use the approved receivable allocation workflow; do not collect the full bill again.")

def policy(session,kind):
    cfg=cash_config(session.outlet_id)
    p=cfg.get("deposits") if cfg else None
    if not isinstance(p,dict) or p.get("enabled") is not True or p.get("advance_liability_tax_policy_approved") is not True:
        return None
    if kind=="accommodation" and p.get("accommodation_enabled") is not True:
        return None
    if kind not in ("restaurant","accommodation"):
        return None
    return cfg,p

def own_till(user,session):
    employee=require_property(user,session.branch_id)
    require_outlet(employee,session.outlet)
    if not user.groups.filter(name="Cashier").exists() or not user.has_perm("hospitality.change_cashiersession") or session.cashier_id!=employee.pk:
        raise PermissionDenied("Only the owning assigned cashier may collect deposits.")
    return employee

def deposit_options(user,session):
    own_till(user,session)
    if session.status!="open":
        return []
    result=[]
    if policy(session,"restaurant"):
        for row in POSReservation.objects.filter(branch_id=session.branch_id,outlet_id=session.outlet_id,status__in=("reserved","seated")).order_by("booked_for","pk")[:200]:
            result.append({"id":str(row.pk),"kind":"restaurant","label":row.reference,"unapplied":format(booking_remaining(row),".2f")})
    if policy(session,"accommodation"):
        for row in Reservation.objects.filter(branch_id=session.branch_id,status__in=("reserved","checked_in"),customer__is_active=True).order_by("arrival_date","pk")[:200]:
            result.append({"id":str(row.pk),"kind":"accommodation","label":row.reference,"unapplied":format(booking_remaining(row),".2f")})
    return result

def deposit_payload(row):
    allocated=sum_amount(row.allocations.all())+sum_amount(row.folio_settlements.all())
    posted=sum_amount(row.allocations.filter(journal__status="posted"))+sum_amount(row.folio_settlements.filter(journal__status="posted"))
    booking=row.pos_reservation or row.reservation
    return {"id":str(row.pk),"reference":row.reference,"booking":booking.reference,
        "kind":"restaurant" if row.pos_reservation_id else "accommodation","amount":format(row.amount,".2f"),
        "allocated":format(allocated,".2f"),"posted_allocations":format(posted,".2f"),
        "available":format(row.amount-allocated,".2f"),"currency":"UGX","business_date":row.business_date.isoformat(),
        "journal_status":row.journal.status,"note":row.note,"notice":"Internal advance deposit receipt; not sales revenue or a fiscal invoice."}

def open_period(branch_id,today):
    periods=list(FiscalPeriod.objects.select_for_update().filter(branch_id=branch_id,start_date__lte=today,end_date__gte=today))
    if len(periods)!=1 or periods[0].status!=FiscalPeriod.STATUS_OPEN:
        raise ValidationError("Exactly one open fiscal period required.")
    if LedgerJournal.objects.filter(branch_id=branch_id,is_opening=True,status="posted",business_date__lt=today).count()!=1:
        raise ValidationError("Verified posted opening balance required.")
    return periods[0]

def create_journal(user,branch_id,period,source,evidence,rows,activity=""):
    try:
        validate_lines([(a.kind,a.is_cash,d,c) for a,d,c in rows],cash_activity=activity)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    journal=LedgerJournal.objects.create(branch_id=branch_id,period=period,business_date=timezone.localdate(),
        source_key=source,evidence=evidence,cash_activity=activity,prepared_by=user)
    LedgerLine.objects.bulk_create([LedgerLine(journal=journal,account=a,debit=d,credit=c) for a,d,c in rows])
    return journal

@transaction.atomic
def collect(user,session,*,kind,booking_id,request_id,amount,note,confirmed):
    own_till(user,session)
    if confirmed is not True:
        raise ValidationError("Confirm actual cash received.")
    booking_id,request_id=uuid_value(booking_id),uuid_value(request_id)
    amount,note=money_amount(amount),note_value(note)
    if amount<=ZERO:
        raise ValidationError("Positive deposit required.")
    Branch.objects.select_for_update().get(pk=session.branch_id)
    session=CashierSession.objects.select_for_update().get(pk=session.pk)
    own_till(user,session)
    prior=ReservationDeposit.objects.filter(request_id=request_id).first()
    if prior:
        target=prior.pos_reservation_id if kind=="restaurant" else prior.reservation_id if kind=="accommodation" else None
        if prior.session_id!=session.pk or target!=booking_id or prior.amount!=amount or prior.note!=note:
            raise ValidationError("Deposit request identifier already used.")
        return prior,False
    today=timezone.localdate()
    from apps.hospitality.day_close import require_open_day
    require_open_day(session.outlet_id, today)
    if session.status!="open" or timezone.localdate(session.opened_at)!=today:
        raise ValidationError("Today's open till required.")
    configured=policy(session,kind)
    if not configured:
        raise ValidationError("Deposit collection is not enabled for this booking type.")
    cfg,p=configured
    if kind=="restaurant":
        booking=POSReservation.objects.select_for_update().filter(pk=booking_id,branch_id=session.branch_id,outlet_id=session.outlet_id,status__in=("reserved","seated")).first()
        target={"pos_reservation":booking}
    else:
        booking=Reservation.objects.select_for_update().filter(pk=booking_id,branch_id=session.branch_id,status__in=("reserved","checked_in"),customer__is_active=True).first()
        target={"reservation":booking}
    if not booking:
        raise ValidationError("Eligible booking not found in the assigned property or outlet.")
    limit=money_amount(p.get("max_per_booking"))
    if sum_amount(booking.cash_deposits.all())+amount>limit:
        raise ValidationError("Approved cumulative booking deposit limit exceeded.")
    period=open_period(session.branch_id,today)
    account_cfg=cfg.get("accounts")
    cash_code=account_cfg.get("cash") if isinstance(account_cfg,dict) else None
    cash=LedgerAccount.objects.select_for_update().filter(branch_id=session.branch_id,code=cash_code,is_active=True,kind="asset",is_cash=True).first()
    liability=LedgerAccount.objects.select_for_update().filter(branch_id=session.branch_id,code=p.get("liability_account"),is_active=True,kind="liability",is_cash=False).first()
    method=PaymentMethod.objects.filter(name=cfg.get("cash_payment_method"),is_active=True).first()
    if not cash or not liability or not method:
        raise ValidationError("Configure approved cash, deposit liability and payment method.")
    reference="POS-DEP-"+request_id.hex.upper()
    try:
        with transaction.atomic():
            journal=create_journal(user,session.branch_id,period,"native-pos-deposit:"+str(request_id),reference+" "+booking.reference+" "+note,[(cash,amount,ZERO),(liability,ZERO,amount)],"operating")
            flow=CashFlow.objects.create(store=session.outlet,amount=amount,transaction_type=CashFlowType.INFLOW,payment_method=method,reference=reference,note="Reservation advance, not sales revenue.",created_by=user)
            row=ReservationDeposit.objects.create(session=session,journal=journal,cashflow=flow,liability_account=liability,request_id=request_id,reference=reference,amount=amount,note=note,business_date=today,**target)
    except IntegrityError as exc:
        raise ValidationError("Deposit identifier already recorded; refresh before retrying.") from exc
    return row,True

def matching_charges(deposit):
    q=POSAccountCharge.objects.filter(pos_check__branch_id=deposit.session.branch_id,journal__status="posted")
    if deposit.reservation_id:
        return q.filter(method="room_charge",folio__reservation_id=deposit.reservation_id,customer_id=deposit.reservation.customer_id)
    booking=deposit.pos_reservation
    if not booking.membership_id:
        return q.none()
    return q.filter(method="credit_sale",pos_check__pos_reservation_id=booking.pk,customer_id=booking.membership.customer_id)

def allocation_options(deposit):
    from apps.front_office_billing.services import routing_for_charge
    return [{"id":str(row.pk),"reference":row.reference,"available":format(row.gross-sum_amount(row.deposit_allocations.all())-sum_amount(row.folio_settlements.all()),".2f")}
            for row in matching_charges(deposit).order_by("business_date","pk") if row.gross>sum_amount(row.deposit_allocations.all()) and not (row.folio_id and routing_for_charge(row))]

def allocation_payload(row):
    return {"id":str(row.pk),"deposit":row.deposit.reference,"charge":row.charge.reference,"amount":format(row.amount,".2f"),"journal_status":row.journal.status,"notice":"Advance allocated to receivable; no additional cash or revenue recorded."}

@transaction.atomic
def allocate(user,branch_id,deposit_id,*,charge_id,request_id,amount,note):
    require_property(user,branch_id)
    if not user.groups.filter(name="Financial Manager").exists():
        raise PermissionDenied("Financial Manager allocation required.")
    charge_id,request_id=uuid_value(charge_id),uuid_value(request_id)
    amount,note=money_amount(amount),note_value(note)
    if amount<=ZERO:
        raise ValidationError("Positive allocation required.")
    Branch.objects.select_for_update().get(pk=branch_id)
    deposit=ReservationDeposit.objects.select_for_update().filter(pk=deposit_id,session__branch_id=branch_id).first()
    if not deposit:
        raise NotFound("Deposit not found in this property.")
    prior=ReservationDepositAllocation.objects.filter(request_id=request_id).first()
    if prior:
        if prior.deposit_id!=deposit.pk or prior.charge_id!=charge_id or prior.amount!=amount or prior.note!=note or prior.journal.prepared_by_id!=user.pk:
            raise ValidationError("Allocation request identifier already used.")
        return prior,False
    if deposit.journal.status!="posted" or amount>remaining(deposit):
        raise ValidationError("Posted deposit and sufficient unapplied balance required.")
    charge=matching_charges(deposit).select_for_update().filter(pk=charge_id).first()
    if charge and charge.folio_id and charge.folio.status!='open':raise ValidationError('Guest folio already closed.')
    if not charge or amount>charge.gross-sum_amount(charge.deposit_allocations.all())-sum_amount(charge.folio_settlements.all()):
        raise ValidationError("Matching posted receivable and sufficient outstanding amount required.")
    from apps.front_office_billing.services import reject_legacy_allocation_for_routed_charge
    reject_legacy_allocation_for_routed_charge(charge)
    liability=LedgerAccount.objects.select_for_update().filter(pk=deposit.liability_account_id,branch_id=branch_id,kind="liability",is_active=True,is_cash=False).first()
    receivable_lines=list(charge.journal.lines.filter(account__kind="asset",account__is_cash=False,debit__gt=0,credit=0).select_related("account"))
    if not liability or len(receivable_lines)!=1 or receivable_lines[0].debit!=charge.gross:
        raise ValidationError("Original deposit or receivable account is invalid.")
    receivable=receivable_lines[0].account
    if not receivable.is_active or receivable.branch_id!=branch_id:
        raise ValidationError("Original receivable account no longer eligible.")
    def ledger_available(account,credit_balance):
        rows=LedgerLine.objects.filter(account=account,journal__branch_id=branch_id)
        posted=rows.filter(journal__status="posted").aggregate(d=Sum("debit"),c=Sum("credit"))
        pending=rows.exclude(journal__status="posted").aggregate(v=Sum("debit" if credit_balance else "credit"))["v"] or ZERO
        return ((posted["c"] or ZERO)-(posted["d"] or ZERO) if credit_balance else (posted["d"] or ZERO)-(posted["c"] or ZERO))-pending
    if amount>ledger_available(liability,True) or amount>ledger_available(receivable,False):
        raise ValidationError("Posted ledger balances net of pending allocations are insufficient.")
    from apps.hospitality.day_close import require_open_day
    require_open_day(deposit.session.outlet_id)
    require_open_day(charge.pos_check.outlet_id)
    period=open_period(branch_id,timezone.localdate())
    try:
        with transaction.atomic():
            journal=create_journal(user,branch_id,period,"native-pos-deposit-apply:"+str(request_id),deposit.reference+" to "+charge.reference+" "+note,[(liability,amount,ZERO),(receivable,ZERO,amount)])
            row=ReservationDepositAllocation.objects.create(deposit=deposit,charge=charge,journal=journal,request_id=request_id,amount=amount,note=note)
    except IntegrityError as exc:
        raise ValidationError("Allocation identifier already recorded.") from exc
    return row,True
