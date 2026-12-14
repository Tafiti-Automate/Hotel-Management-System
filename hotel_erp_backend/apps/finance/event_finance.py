"""Verified bank advances and application to original, posted event POS receivables."""
import uuid
from decimal import Decimal
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError,NotFound
from apps.departments.models import Branch
from apps.hospitality.models import FacilityBooking
from apps.hospitality.folio_settlement import ledger_available
from .financial_reports import FinancialBase,checked
from .customer_receipts import authorized,conflict,inspect
from .ledger_models import LedgerAccount,LedgerJournal
from .ledger_service import prepare_journal
from .event_finance_models import EventAdvance,EventAdvanceAllocation

ZERO=Decimal('0.00')
KINDS=('conference','banquet','event_hall')


def money(v):return format(v,'.2f')


def total(q,posted=False):
    if posted:q=q.filter(journal__status='posted')
    return q.aggregate(n=Sum('amount'))['n'] or ZERO


def bookings(branch):
    return FacilityBooking.objects.filter(branch_id=branch,facility__branch_id=branch,facility__kind__in=KINDS,customer__isnull=False).select_related('facility','customer','event_authorization')


def booking_valid(b):
    return b.status in ('reserved','in_use','completed') and b.customer_id and b.facility.branch_id==b.branch_id and b.facility.kind in KINDS and not b.membership_invoice_id


def allocation_matches_charge(row,charge,branch):
    a=row.advance;b=a.booking
    j=row.journal
    return bool(charge.method=='event_charge' and charge.authorization_id and b.event_authorization_id==charge.authorization_id
        and b.customer_id==charge.customer_id and b.branch_id==branch and advance_valid(a)
        and a.journal.status=='posted' and j.branch_id==branch and j.business_date>=a.journal.business_date
        and j.business_date>=charge.business_date and row.amount>0 and j.source_key=='event-apply:'+str(row.pk)
        and not j.is_opening and not j.cash_activity and row.receivable.branch_id==branch
        and row.receivable.kind=='asset' and not row.receivable.is_cash
        and j.lines.count()==2 and set(j.lines.values_list('account_id','debit','credit'))=={(a.liability_id,row.amount,ZERO),(row.receivable_id,ZERO,row.amount)}
        and total(a.applications.all())<=a.amount)


def advance_valid(a):
    j=a.journal;b=a.booking
    return bool(booking_valid(b) and j.branch_id==b.branch_id and j.source_key=='event-advance:'+str(a.pk)
        and not j.is_opening and j.cash_activity=='operating'
        and a.bank_account.branch_id==b.branch_id and a.bank_account.kind=='asset' and a.bank_account.is_cash
        and a.liability.branch_id==b.branch_id and a.liability.kind=='liability' and not a.liability.is_cash
        and a.amount>0 and j.lines.count()==2
        and set(j.lines.values_list('account_id','debit','credit'))=={(a.bank_account_id,a.amount,ZERO),(a.liability_id,ZERO,a.amount)})


class AdvanceInput(serializers.Serializer):
    action=serializers.ChoiceField(choices=('advance',))
    amount=serializers.DecimalField(max_digits=15,decimal_places=2,min_value=Decimal('.01'))
    reference=serializers.CharField(min_length=3,max_length=100)
    bank=serializers.CharField(max_length=50)
    liability=serializers.CharField(max_length=50)
    evidence=serializers.CharField(min_length=12,max_length=500)
    verified=serializers.BooleanField()


class ApplyInput(serializers.Serializer):
    action=serializers.ChoiceField(choices=('apply',))
    amount=serializers.DecimalField(max_digits=15,decimal_places=2,min_value=Decimal('.01'))
    advance=serializers.UUIDField()
    charge=serializers.UUIDField()
    evidence=serializers.CharField(min_length=12,max_length=500)


def account(branch,code,kind,cash):
    a=LedgerAccount.objects.filter(branch_id=branch,code=code,kind=kind,is_cash=cash,is_active=True).first()
    if not a:raise ValidationError('Select an active property account of the required classification.')
    return a


def prepare_advance(actor,b,v):
    if b.status!='reserved' or not v['verified'] or b.quote<=0:
        raise ValidationError('Reserved event, documented positive quote and verified bank evidence required.')
    ref=v['reference'].strip().upper()
    if len(ref)<3 or conflict(b.branch_id,ref):raise ValidationError('Invalid or already used bank reference.')
    if total(b.financial_advances.all())+v['amount']>b.quote:
        raise ValidationError('Advances including pending receipts exceed the recorded quote.')
    bank=account(b.branch_id,v['bank'],'asset',True)
    liability=account(b.branch_id,v['liability'],'liability',False)
    key=uuid.uuid4();amount=v['amount']
    j=checked(prepare_journal,actor=actor,branch_id=b.branch_id,source_key='event-advance:'+str(key),
        business_date=timezone.localdate(),evidence=b.contact_reference+' · '+ref+' · '+v['evidence'],
        lines=[(bank.code,amount,ZERO),(liability.code,ZERO,amount)],cash_activity='operating')
    a=EventAdvance.objects.create(id=key,booking=b,journal=j,bank_account=bank,liability=liability,reference=ref,amount=amount)
    return advance_row(a)


def prepare_application(actor,b,v):
    if not b.event_authorization_id:raise ValidationError('Link approved event credit first.')
    a=b.financial_advances.filter(pk=v['advance']).select_related('journal','liability','bank_account').first()
    charge=b.event_authorization.charges.filter(pk=v['charge']).first()
    if not a or not charge or a.journal.status!='posted' or a.journal.business_date>timezone.localdate() or not advance_valid(a):
        raise ValidationError('Matching posted advance and event charge required.')
    ar,available=inspect(charge,b.branch_id);amount=v['amount']
    if amount>available or amount>a.amount-total(a.applications.all()) or amount>ledger_available(ar) or amount>ledger_available(a.liability,True):
        raise ValidationError('Allocation exceeds available charge, advance or GL balance.')
    if not a.liability.is_active:raise ValidationError('Advance liability account inactive.')
    key=uuid.uuid4()
    j=checked(prepare_journal,actor=actor,branch_id=b.branch_id,source_key='event-apply:'+str(key),
        business_date=timezone.localdate(),evidence=b.contact_reference+' · '+a.reference+' → '+charge.reference+' · '+v['evidence'],
        lines=[(a.liability.code,amount,ZERO),(ar.code,ZERO,amount)])
    r=EventAdvanceAllocation.objects.create(id=key,advance=a,charge=charge,journal=j,receivable=ar,amount=amount)
    return apply_row(r)


def validate_event_post(journal):
    try:
        branch=journal.branch_id
        if journal.source_key.startswith('event-advance:'):
            a=EventAdvance.objects.filter(journal=journal,booking__branch_id=branch).select_related('booking','liability','bank_account').first()
            if (not a or not advance_valid(a) or a.booking.status not in ('reserved','in_use','completed') or not a.bank_account.is_active
                or not a.liability.is_active or total(a.booking.financial_advances.all())>a.booking.quote
                or conflict(branch,a.reference,event_exclude=a.pk)):
                raise ValidationError('Event advance or bank evidence is invalid.')
        else:
            r=EventAdvanceAllocation.objects.filter(journal=journal,advance__booking__branch_id=branch).select_related('advance__booking','advance__journal','advance__liability','charge').first()
            if not r or journal.source_key!='event-apply:'+str(r.pk) or journal.is_opening or journal.cash_activity:
                raise ValidationError('Missing event allocation source.')
            a=r.advance
            if not allocation_matches_charge(r,r.charge,branch) or not advance_valid(a) or total(a.applications.all())>a.amount:
                raise ValidationError('Event advance or original charge mismatch.')
            ar,_=inspect(r.charge,branch)
            if (ar.pk!=r.receivable_id or r.amount>ledger_available(ar,exclude=journal.pk)
                or r.amount>ledger_available(a.liability,True,exclude=journal.pk) or not a.liability.is_active
                or journal.lines.count()!=2 or set(journal.lines.values_list('account_id','debit','credit'))!={(a.liability_id,r.amount,ZERO),(ar.pk,ZERO,r.amount)}):
                raise ValidationError('Event allocation journal or available liability invalid.')
    except ValidationError as exc:
        raise DjangoValidationError(str(exc.detail)) from exc


def advance_row(a):
    return dict(id=str(a.pk),reference=a.reference,amount=money(a.amount),status=a.journal.status,journal=str(a.journal_id),
        posted_applied=money(total(a.applications.all(),True)),available=money(a.amount-total(a.applications.all())),liability=a.liability.code)


def apply_row(r):
    return dict(id=str(r.pk),reference=r.advance.reference,charge=r.charge.reference,amount=money(r.amount),status=r.journal.status,journal=str(r.journal_id))


def booking_row(b):
    return dict(id=str(b.pk),title=b.title,customer=b.customer.name,facility=b.facility.name,status=b.status,quote=money(b.quote),reference=b.contact_reference)


def statement(b):
    advances=list(b.financial_advances.select_related('journal','liability','bank_account').order_by('created_at'))
    applications=list(EventAdvanceAllocation.objects.filter(advance__booking=b).select_related('journal','advance','charge').order_by('created_at'))
    charges=[];issues=[];gross=net=tax=cogs=paid=reserved=ZERO
    auth=b.event_authorization
    if auth:
        for c in auth.charges.select_related('journal','customer','pos_check','session').order_by('business_date','pk'):
            if c.journal.status!='posted':
                issues.append('Unposted charge '+c.reference);continue
            try:_,available=inspect(c,b.branch_id)
            except ValidationError:
                issues.append('Invalid posted charge '+c.reference);continue
            payments=total(c.credit_receipts.all(),True)
            allocations=total(c.event_advance_allocations.all(),True)
            outstanding=c.gross-payments-allocations
            gross+=c.gross;net+=c.net;tax+=c.tax;cogs+=c.cogs;paid+=payments+allocations
            reserved+=outstanding-available
            charges.append(dict(id=str(c.pk),reference=c.reference,gross=money(c.gross),net=money(c.net),tax=money(c.tax),
                direct_payments=money(payments),advance_applied=money(allocations),outstanding=money(outstanding),available=money(available)))
    posted_advance=sum((a.amount for a in advances if a.journal.status=='posted'),ZERO)
    posted_applied=sum((r.amount for r in applications if r.journal.status=='posted'),ZERO)
    if any(not advance_valid(a) for a in advances):issues.append('Advance evidence requires review.')
    final=b.status=='completed' and bool(auth and auth.status=='closed') and bool(charges) and not issues
    pending=any(a.journal.status!='posted' for a in advances) or any(r.journal.status!='posted' for r in applications) or reserved>0
    settled=final and not pending and gross==paid and posted_advance==posted_applied
    return dict(booking=booking_row(b),authorization_status=auth.status if auth else 'unlinked',charges=charges,
        advances=[advance_row(a) for a in advances],applications=[apply_row(r) for r in applications],issues=issues,
        summary=dict(gross=money(gross),net=money(net),tax=money(tax),cogs=money(cogs),pos_gross_margin=money(net-cogs),
            settled=money(paid),outstanding=money(gross-paid),pending_allocations=money(reserved),
            posted_advances=money(posted_advance),unapplied_advance=money(posted_advance-posted_applied),
            state='settled' if settled else 'final_charge_register' if final else 'provisional'))


class EventFinanceCentre(FinancialBase):
    def get(self,request):
        scope=self.scope(request);authorized(request.user)
        response=Response(dict(bookings=[booking_row(b) for b in bookings(scope['branch_id']).order_by('-start_at')[:500]]))
        response['Cache-Control']='no-store';return response


class EventFinanceDetail(FinancialBase):
    @transaction.atomic
    def get(self,request,booking_id):
        scope=self.scope(request);authorized(request.user);branch=scope['branch_id']
        Branch.objects.select_for_update().get(pk=branch)
        b=bookings(branch).filter(pk=booking_id).first()
        if not b:raise NotFound('Event booking not found.')
        response=Response(dict(**statement(b),accounts=list(LedgerAccount.objects.filter(branch_id=branch,is_active=True).values('code','name','kind','is_cash'))))
        response['Cache-Control']='no-store';return response

    @transaction.atomic
    def post(self,request,booking_id):
        scope=self.scope(request);authorized(request.user,True);branch=scope['branch_id']
        Branch.objects.select_for_update().get(pk=branch)
        b=bookings(branch).filter(pk=booking_id).first()
        if not b or not booking_valid(b):raise ValidationError('Active registered event booking required.')
        if not LedgerJournal.objects.filter(branch_id=branch,is_opening=True,status='posted',business_date__lt=timezone.localdate()).exists():
            raise ValidationError('Verified opening balance required.')
        form=(AdvanceInput if request.data.get('action')=='advance' else ApplyInput)(data=request.data)
        form.is_valid(raise_exception=True);v=form.validated_data
        result=prepare_advance(request.user,b,v) if v['action']=='advance' else prepare_application(request.user,b,v)
        return Response(result,status=201)
