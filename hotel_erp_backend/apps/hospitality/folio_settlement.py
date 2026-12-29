"""Finance-controlled charge-level receipts, deposit applications and normal checkout.

No provider calls, cash-till receipts, tax invoices, refunds or early-stay amendments.
"""
import uuid
from decimal import Decimal
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError, PermissionDenied
from apps.departments.models import Branch
from apps.finance.ledger_models import LedgerAccount, LedgerLine, LedgerJournal
from apps.finance.ledger_service import prepare_journal
from .models import (GuestFolio, Reservation, Room, AccommodationNight, POSAccountCharge,
    ReservationDeposit, FolioSettlement, GuestCheckout, POSCheck, POSElectronicEvidence)
ZERO=Decimal('0.00')
def total(q):
    return q.aggregate(t=Sum('amount'))['t'] or ZERO
def used_charge(row,posted=False):
    q=row.settlements.all() if isinstance(row,AccommodationNight) else row.folio_settlements.all()
    old=None if isinstance(row,AccommodationNight) else row.deposit_allocations.all()
    if posted:
        q=q.filter(journal__status='posted')
        if old is not None:old=old.filter(journal__status='posted')
    return total(q)+(total(old) if old is not None else ZERO)
def used_deposit(row,posted=False):
    q=row.folio_settlements.all();old=row.allocations.all()
    if posted:q=q.filter(journal__status='posted');old=old.filter(journal__status='posted')
    return total(q)+total(old)
def charge_rows(folio):
    nights=list(folio.accommodation_nights.select_related('journal').order_by('night'))
    charges=list(folio.pos_charges.select_related('journal','pos_check').order_by('business_date','pk'))
    return nights+charges
def original_ar(row,branch):
    lines=list(row.journal.lines.filter(account__kind='asset',account__is_cash=False,debit__gt=0,credit=0).select_related('account'))
    if row.journal.branch_id!=branch or row.journal.status!='posted' or len(lines)!=1 or lines[0].debit!=row.gross or lines[0].account.branch_id!=branch or not lines[0].account.is_active:
        raise ValidationError('Original posted receivable is missing or invalid.')
    return lines[0].account
def valid_charge(row,folio):
    if isinstance(row,AccommodationNight):
        return row.folio_id==folio.pk and row.agreement.reservation_id==folio.reservation_id
    return row.folio_id==folio.pk and row.method=='room_charge' and row.customer_id==folio.reservation.customer_id and row.pos_check.branch_id==folio.branch_id and row.pos_check.status=='settled' and row.session.branch_id==folio.branch_id
def ledger_available(account,credit=False,exclude=None):
    q=LedgerLine.objects.filter(account=account,journal__branch_id=account.branch_id)
    if exclude:q=q.exclude(journal_id=exclude)
    p=q.filter(journal__status='posted').aggregate(d=Sum('debit'),c=Sum('credit'))
    net=(p['c'] or ZERO)-(p['d'] or ZERO) if credit else (p['d'] or ZERO)-(p['c'] or ZERO)
    return net-(q.exclude(journal__status='posted').aggregate(t=Sum('debit' if credit else 'credit'))['t'] or ZERO)
def deposit_valid(d,folio):
    return d.reservation_id==folio.reservation_id and d.session.branch_id==folio.branch_id and d.journal.branch_id==folio.branch_id and d.journal.status=='posted' and d.liability_account.branch_id==folio.branch_id and d.liability_account.kind=='liability' and d.liability_account.is_active
class SettleInput(serializers.Serializer):
    folio=serializers.UUIDField()
    target=serializers.UUIDField()
    target_kind=serializers.ChoiceField(choices=('night','pos'))
    billing_window=serializers.UUIDField(required=False,allow_null=True,default=None)
    billing_request_id=serializers.UUIDField(required=False,allow_null=True,default=None)
    amount=serializers.DecimalField(max_digits=15,decimal_places=2,min_value=Decimal('.01'))
    deposit=serializers.UUIDField(required=False,allow_null=True,default=None)
    reference=serializers.CharField(max_length=100,required=False,allow_blank=True,default='')
    bank_account=serializers.CharField(max_length=50,required=False,allow_blank=True,default='')
    verified=serializers.BooleanField(required=False,default=False)
    evidence=serializers.CharField(min_length=12,max_length=250)
class CheckoutInput(serializers.Serializer):
    folio=serializers.UUIDField()
    note=serializers.CharField(min_length=8,max_length=250)
def settlement_details(folio):
    from apps.front_office_billing.services import routing_for_charge
    charges=charge_rows(folio)
    rows=[dict(id=str(r.pk),kind='night' if isinstance(r,AccommodationNight) else 'pos',
        label=str(r.night) if isinstance(r,AccommodationNight) else r.reference,
        gross=str(r.gross),outstanding=str(r.gross-used_charge(r)),status=r.journal.status,billing_routed=bool(routing_for_charge(r)))
        for r in charges if valid_charge(r,folio) and r.journal.branch_id==folio.branch_id]
    deposits=[dict(id=str(d.pk),reference=d.reference,available=str(d.amount-used_deposit(d)),status=d.journal.status)
        for d in folio.reservation.cash_deposits.select_related('journal','session','liability_account') if deposit_valid(d,folio)]
    receipts=[dict(id=str(r.pk),reference=r.reference,kind='deposit' if r.deposit_id else 'bank',amount=str(r.amount),status=r.journal.status)
        for r in folio.settlements.select_related('journal').order_by('created_at','pk')]
    # Include the original POS deposit allocations in the statement register.
    from .models import ReservationDepositAllocation
    receipts.extend(dict(id=str(r.pk),reference=r.deposit.reference+' → '+r.charge.reference,kind='deposit',amount=str(r.amount),status=r.journal.status)
        for r in ReservationDepositAllocation.objects.filter(charge__folio=folio,deposit__reservation=folio.reservation,journal__branch_id=folio.branch_id).select_related('deposit','charge','journal').order_by('created_at','pk'))
    return dict(charges=rows,deposits=deposits,settlements=receipts)
@transaction.atomic
def settle(request,employee,v):
    if not request.user.groups.filter(name='Financial Manager').exists():raise PermissionDenied('Financial Manager required.')
    branch=employee.branch_id
    Branch.objects.select_for_update().get(pk=branch)
    folio=GuestFolio.objects.select_for_update().filter(pk=v['folio'],branch_id=branch,status='open',reservation__status='checked_in',reservation__branch_id=branch).first()
    if not folio:raise ValidationError('Open in-house folio required.')
    model=AccommodationNight if v['target_kind']=='night' else POSAccountCharge
    row=model.objects.select_for_update().filter(pk=v['target'],folio=folio).first()
    if not row or not valid_charge(row,folio):raise ValidationError('Matching posted folio charge required.')
    ar=original_ar(row,branch);amount=v['amount']
    from apps.front_office_billing.services import validate_window_for_settlement, link_window_settlement
    window_allocation=validate_window_for_settlement(row,v)
    if amount>row.gross-used_charge(row) or amount>ledger_available(ar):
        raise ValidationError('Amount exceeds outstanding charge or available ledger receivable.')
    d=None
    key=uuid.uuid4()
    if v['deposit']:
        d=ReservationDeposit.objects.select_for_update().filter(pk=v['deposit'],reservation=folio.reservation).first()
        if not d or not deposit_valid(d,folio) or amount>d.amount-used_deposit(d) or amount>ledger_available(d.liability_account,True):
            raise ValidationError('Posted matching deposit with sufficient available liability required.')
        debit=d.liability_account;reference='APPLY-'+key.hex.upper()
        if v['reference'] or v['bank_account'] or v['verified']:raise ValidationError('Do not enter bank details for a deposit application.')
    else:
        if not v['verified'] or not v['reference'].strip():raise ValidationError('Verify bank statement funds and confirm no prior posting.')
        reference=v['reference'].strip().upper()
        if FolioSettlement.objects.filter(branch_id=branch,reference=reference,deposit__isnull=True).exists():
            raise ValidationError('Bank reference already used for a guest payment.')
        from .models import MembershipReceipt,ElectronicClearingPayout,CustomerCreditReceipt
        from apps.finance.event_finance_models import EventAdvance
        if EventAdvance.objects.filter(booking__branch_id=branch,reference__iexact=reference).exists():raise ValidationError('Reference already used for an event advance.')
        if CustomerCreditReceipt.objects.filter(branch_id=branch,reference__iexact=reference).exists():raise ValidationError('Reference already used for a customer credit receipt.')
        if ElectronicClearingPayout.objects.filter(branch_id=branch,reference__iexact=reference).exists():raise ValidationError('Reference already used for an electronic clearing payout.')
        if MembershipReceipt.objects.filter(branch_id=branch,reference__iexact=reference).exists():
            raise ValidationError('Reference already used for a membership payment.')
        if POSElectronicEvidence.objects.filter(pos_check__branch_id=branch,channel='bank_transfer',reference__iexact=reference,status__in=('pending','matched','settled')).exists():
            raise ValidationError('Reference already recorded as POS bank-transfer evidence; reconcile before posting.')
        debit=LedgerAccount.objects.filter(branch_id=branch,code=v['bank_account'],kind='asset',is_cash=True,is_active=True).first()
        if not debit:raise ValidationError('Select the verified bank cash-equivalent ledger.')
    today=timezone.localdate()
    if row.journal.business_date>today or (d and d.journal.business_date>today):
        raise ValidationError('Cannot settle a future-dated source.')
    if LedgerJournal.objects.filter(branch_id=branch,is_opening=True,status='posted',business_date__lt=today).count()!=1:
        raise ValidationError('Verified opening balance required.')
    try:
        journal=prepare_journal(actor=request.user,branch_id=branch,source_key='pms-settlement:'+str(key),business_date=today,
            evidence=folio.reservation.reference+' · '+reference+' · '+v['evidence'],lines=[(debit.code,amount,ZERO),(ar.code,ZERO,amount)],cash_activity='' if d else 'operating')
    except DjangoValidationError as exc:raise ValidationError(exc.messages) from exc
    settlement=FolioSettlement.objects.create(id=key,folio=folio,night=row if v['target_kind']=='night' else None,charge=row if v['target_kind']=='pos' else None,deposit=d,journal=journal,receivable=ar,debit_account=debit,amount=amount,reference=reference,branch_id=branch)
    link_window_settlement(settlement,window_allocation,v.get('billing_request_id'))
    return settlement
def validate_settlement_post(journal):
    s=FolioSettlement.objects.filter(journal=journal,branch_id=journal.branch_id).select_related('folio__reservation','night','charge','deposit','receivable','debit_account').first()
    try:
        if not s or journal.source_key!='pms-settlement:'+str(s.pk) or s.folio.branch_id!=journal.branch_id or s.folio.status!='open' or s.folio.reservation.status!='checked_in':
            raise ValidationError('Invalid folio settlement linkage.')
        row=s.night or s.charge
        if not row or not valid_charge(row,s.folio) or original_ar(row,journal.branch_id).pk!=s.receivable_id or used_charge(row)>row.gross:
            raise ValidationError('Original receivable or charge allocation is invalid.')
        from apps.front_office_billing.services import validate_window_posting
        validate_window_posting(s)
        if s.amount>ledger_available(s.receivable,exclude=journal.pk):raise ValidationError('Insufficient posted receivable.')
        if s.deposit_id:
            if not deposit_valid(s.deposit,s.folio) or s.debit_account_id!=s.deposit.liability_account_id or used_deposit(s.deposit)>s.deposit.amount or s.amount>ledger_available(s.debit_account,True,exclude=journal.pk):
                raise ValidationError('Deposit source or remaining liability invalid.')
        elif not s.debit_account.is_cash or s.debit_account.kind!='asset':raise ValidationError('Invalid bank account.')
        if set(journal.lines.values_list('account_id','debit','credit'))!={(s.debit_account_id,s.amount,ZERO),(s.receivable_id,ZERO,s.amount)} or journal.lines.count()!=2:
            raise ValidationError('Settlement journal does not match source.')
    except ValidationError as exc:raise DjangoValidationError(str(exc.detail)) from exc
def checkout_blockers(folio):
    from .accommodation_billing import actual_nights
    r=folio.reservation;reasons=[]
    today=timezone.localdate()
    if folio.status!='open' or r.status!='checked_in':reasons.append('Open checked-in folio required.')
    if r.departure_date!=today:reasons.append('Only scheduled departures today are supported; amend early departures or overstays separately.')
    if not r.checked_in_at or timezone.localtime(r.checked_in_at).date()!=r.arrival_date:reasons.append('Arrival date and actual check-in differ; review billing policy.')
    expected=set(actual_nights(r))
    nights=list(folio.accommodation_nights.all())
    if not hasattr(r,'rate_agreement'):reasons.append('Finance must confirm the agreed room rate.')
    if not expected or {n.night for n in nights}!=expected:reasons.append('All completed contracted nights must be billed.')
    if not r.room_id or r.room.branch_id!=folio.branch_id or r.room.status!='occupied' or not r.room.is_active:reasons.append('Valid occupied room required.')
    if r.room_id and Reservation.objects.filter(room_id=r.room_id,status='checked_in').exclude(pk=r.pk).exists():reasons.append('Another in-house reservation occupies this room.')
    if POSCheck.objects.filter(reservation=r).exclude(status__in=('settled','void')).exists():reasons.append('Unsettled room-service checks remain.')
    if POSElectronicEvidence.objects.filter(pos_check__reservation=r,status__in=('pending','matched')).exists():reasons.append('Resolve electronic room-service evidence.')
    if POSCheck.objects.filter(reservation=r,status='settled').exclude(account_charge__folio=folio,account_charge__method='room_charge').exists():reasons.append('Settled room-service check lacks its folio charge.')
    for row in charge_rows(folio):
        if not valid_charge(row,folio) or row.journal.branch_id!=folio.branch_id or row.journal.status!='posted' or used_charge(row,True)!=row.gross or used_charge(row)!=row.gross:
            reasons.append('All folio charges must be valid, posted and fully settled.');break
    for d in r.cash_deposits.select_related('journal','session','liability_account'):
        if not deposit_valid(d,folio) or used_deposit(d,True)!=d.amount or used_deposit(d)!=d.amount:
            reasons.append('All deposits must be posted and fully allocated.');break
    from .supporting_departments import minibar_pending
    if minibar_pending(folio):reasons.append('Resolve outstanding minibar observations before checkout.')
    if folio.settlements.exclude(journal__status='posted').exists():reasons.append('Pending settlement journals remain.')
    return reasons
@transaction.atomic
def checkout(request,employee,v):
    from .accommodation_billing import folio_summary
    if not request.user.groups.filter(name__in=('Front Office Manager','Receptionist')).exists() or not request.user.has_perm('hospitality.change_reservation'):
        raise PermissionDenied('Authorized front office checkout role required.')
    branch=employee.branch_id
    Branch.objects.select_for_update().get(pk=branch)
    folio=GuestFolio.objects.select_for_update().filter(pk=v['folio'],branch_id=branch,reservation__branch_id=branch).first()
    if not folio:raise ValidationError('Folio not found in your property.')
    prior=GuestCheckout.objects.filter(folio=folio).first()
    if prior:
        if prior.note!=v['note']:raise ValidationError('Checkout was already completed with different confirmation details.')
        return prior
    r=Reservation.objects.select_for_update().get(pk=folio.reservation_id)
    reasons=checkout_blockers(folio)
    if reasons:raise ValidationError(reasons)
    room=Room.objects.select_for_update().get(pk=r.room_id)
    snapshot=folio_summary(folio)
    if Decimal(snapshot['posted_balance'])!=ZERO:raise ValidationError('Posted folio balance must be zero.')
    snapshot['status']='closed'
    record=GuestCheckout.objects.create(folio=folio,closed_by=employee,room_number=room.number,note=v['note'],snapshot=snapshot)
    folio.status='closed';folio.save(update_fields=['status','updated_at'])
    r.status='checked_out';r.save(update_fields=['status','updated_at'])
    room.status='vacant';room.housekeeping_status='dirty';room.save(update_fields=['status','housekeeping_status','updated_at'])
    from .housekeeping import turnover
    turnover(room,request.user,'Guest checkout completed.')
    return record
