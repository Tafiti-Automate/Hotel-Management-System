"""Single-charge verified bank receipt allocation; GL approval remains independent."""
import uuid
from decimal import Decimal
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from apps.departments.models import Branch
from apps.hospitality.models import (POSAccountCharge, CustomerCreditReceipt, MembershipReceipt,
    FolioSettlement, ElectronicClearingPayout, POSElectronicEvidence)
from apps.hospitality.folio_settlement import ledger_available
from .financial_reports import FinancialBase, checked
from .ledger_models import LedgerAccount, LedgerJournal
from .ledger_service import prepare_journal
from .receivables import original_account, allocated, bounded, money

ZERO=Decimal('0.00')
PREFIX='customer-credit-receipt:'


def authorized(user, write=False):
    roles=('Financial Manager',) if write else ('Financial Manager','General Manager')
    if user.is_superuser or user.groups.filter(name='System Administrator').exists() or not user.groups.filter(name__in=roles).exists():
        raise PermissionDenied('Assigned Finance role required.')


def sources(branch):
    return POSAccountCharge.objects.filter(pos_check__branch_id=branch, method__in=('credit_sale','event_charge'),
        journal__branch_id=branch,journal__status='posted',journal__business_date__lte=timezone.localdate(),
        customer__isnull=False).select_related('journal','customer','pos_check','session','authorization')


def inspect(charge, branch):
    if (charge.method not in ('credit_sale','event_charge') or not charge.customer_id or charge.folio_id
        or charge.pos_check.branch_id!=branch or charge.pos_check.status!='settled'
        or charge.session.branch_id!=branch or charge.journal.branch_id!=branch
        or charge.journal.status!='posted' or charge.journal.business_date!=charge.business_date
        or charge.business_date>timezone.localdate() or charge.folio_settlements.exists() or charge.deposit_allocations.exists()):
        raise ValidationError('Invalid original posted customer charge.')
    if charge.method=='event_charge':
        a=charge.authorization
        if not a or a.method!='event_charge' or a.branch_id!=branch or a.customer_id!=charge.customer_id or a.outlet_id!=charge.pos_check.outlet_id:
            raise ValidationError('Event charge does not match original authorization.')
    try:
        account=original_account(charge,branch,charge.gross)
        rows=list(charge.credit_receipts.select_related('journal'))
        from .event_finance_models import EventAdvanceAllocation
        from .event_finance import allocation_matches_charge
        advances=list(EventAdvanceAllocation.objects.filter(charge=charge).select_related('journal','advance__booking','advance__journal'))
        if any(not allocation_matches_charge(r,charge,branch) for r in advances):
            raise ValueError('Invalid event advance allocation.')
        if any(r.receivable_id!=account.pk for r in advances):
            raise ValueError('Event allocation receivable differs from original charge.')
        if any(r.receivable_id!=account.pk or r.branch_id!=branch for r in rows):
            raise ValueError('Invalid linked receipt.')
        posted,pending=allocated(rows+advances,branch,timezone.localdate(),account)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    if not account.is_active or posted+pending>charge.gross:
        raise ValidationError('Receivable inactive or overallocated.')
    return account,charge.gross-posted-pending


def conflict(branch, reference, exclude=None, *, event_exclude=None):
    from .event_finance_models import EventAdvance
    event_refs=EventAdvance.objects.filter(booking__branch_id=branch,reference__iexact=reference)
    if event_exclude:event_refs=event_refs.exclude(pk=event_exclude)
    if event_refs.exists():return True
    q=CustomerCreditReceipt.objects.filter(branch_id=branch,reference__iexact=reference)
    if exclude:q=q.exclude(pk=exclude)
    return (q.exists()
        or MembershipReceipt.objects.filter(branch_id=branch,reference__iexact=reference).exists()
        or FolioSettlement.objects.filter(branch_id=branch,reference__iexact=reference,deposit__isnull=True).exists()
        or ElectronicClearingPayout.objects.filter(branch_id=branch,reference__iexact=reference).exists()
        or POSElectronicEvidence.objects.filter(pos_check__branch_id=branch,channel='bank_transfer',
              reference__iexact=reference,status__in=('pending','matched','settled')).exists())


class Input(serializers.Serializer):
    charge=serializers.UUIDField()
    amount=serializers.DecimalField(max_digits=15,decimal_places=2,min_value=Decimal('.01'))
    bank_account=serializers.CharField(max_length=50)
    reference=serializers.CharField(max_length=100,min_length=3)
    evidence=serializers.CharField(max_length=500,min_length=12)
    verified=serializers.BooleanField()


@transaction.atomic
def prepare(actor,branch_id,**v):
    authorized(actor,True)
    Branch.objects.select_for_update().get(pk=branch_id)
    charge=sources(branch_id).filter(pk=v['charge']).first()
    if not charge or not v['verified']:
        raise ValidationError('Posted charge and verified bank statement funds required.')
    ar,available=inspect(charge,branch_id)
    reference=v['reference'].strip().upper()
    if len(reference)<3 or conflict(branch_id,reference):
        raise ValidationError('Invalid or previously used external reference.')
    bank=LedgerAccount.objects.filter(branch_id=branch_id,code=v['bank_account'],is_cash=True,kind='asset',is_active=True).first()
    if not bank or v['amount']>available or v['amount']>ledger_available(ar):
        raise ValidationError('Valid bank ledger and sufficient unallocated receivable required.')
    today=timezone.localdate()
    if not LedgerJournal.objects.filter(branch_id=branch_id,is_opening=True,status='posted',business_date__lt=today).exists():
        raise ValidationError('Verified opening balance required.')
    key=uuid.uuid4()
    journal=checked(prepare_journal,actor=actor,branch_id=branch_id,source_key=PREFIX+str(key),
        business_date=today,evidence=reference+' · '+charge.reference+' · '+v['evidence'],
        lines=[(bank.code,v['amount'],ZERO),(ar.code,ZERO,v['amount'])],cash_activity='operating')
    return CustomerCreditReceipt.objects.create(id=key,branch_id=branch_id,charge=charge,journal=journal,
        bank_account=bank,receivable=ar,reference=reference,amount=v['amount'])


def validate_receipt_post(journal):
    try:
        row=CustomerCreditReceipt.objects.filter(journal=journal,branch_id=journal.branch_id).select_related('charge','bank_account','receivable').first()
        if not row or journal.source_key!=PREFIX+str(row.pk) or journal.is_opening or journal.cash_activity!='operating':
            raise ValidationError('Missing or invalid receipt linkage.')
        ar,_=inspect(row.charge,journal.branch_id)
        if (ar.pk!=row.receivable_id or row.bank_account.branch_id!=journal.branch_id or not row.bank_account.is_active
            or not row.bank_account.is_cash or row.bank_account.kind!='asset' or row.amount<=0
            or journal.business_date<row.charge.business_date or journal.business_date>timezone.localdate()
            or conflict(journal.branch_id,row.reference,row.pk)
            or row.amount>ledger_available(ar,exclude=journal.pk)
            or journal.lines.count()!=2 or set(journal.lines.values_list('account_id','debit','credit'))!={(row.bank_account_id,row.amount,ZERO),(ar.pk,ZERO,row.amount)}):
            raise ValidationError('Receipt journal, external reference or available receivable invalid.')
    except ValidationError as exc:
        raise DjangoValidationError(str(exc.detail)) from exc


def output(r):
    return dict(id=str(r.pk),journal=str(r.journal_id),customer=r.charge.customer.name,charge=r.charge.reference,
        reference=r.reference,amount=money(r.amount),bank_account=r.bank_account.code,
        business_date=r.journal.business_date.isoformat(),status=r.journal.status,evidence=r.journal.evidence)


class CustomerCreditReceipts(FinancialBase):
    def get(self,request):
        scope=self.scope(request);authorized(request.user)
        branch=scope['branch_id'];targets=[];notices=[]
        for charge in bounded(sources(branch).order_by('business_date','pk')):
            try:ar,available=inspect(charge,branch)
            except ValidationError:
                notices.append({'label':'Excluded invalid charge '+charge.reference});continue
            if available>0:
                targets.append(dict(id=str(charge.pk),reference=charge.reference,customer=charge.customer.name,available=money(available)))
        rows=bounded(CustomerCreditReceipt.objects.filter(branch_id=branch).select_related('charge__customer','journal','bank_account').order_by('-created_at','pk'))
        result=Response(dict(customer_credit_receipts=[output(r) for r in rows],credit_targets=targets,
            credit_banks=list(LedgerAccount.objects.filter(branch_id=branch,is_cash=True,kind='asset',is_active=True).order_by('code').values('code','name')),
            notices=notices))
        result['Cache-Control']='no-store';return result

    def post(self,request):
        scope=self.scope(request);data=Input(data=request.data);data.is_valid(raise_exception=True)
        row=prepare(**scope,**data.validated_data)
        return Response(output(row),status=201)
