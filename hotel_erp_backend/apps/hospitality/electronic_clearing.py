"""Full receipt allocation to a verified bank credit, with documented provider fees."""
import uuid
from decimal import Decimal
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied,ValidationError
from rest_framework.response import Response
from apps.departments.models import Branch
from apps.finance.ledger_models import LedgerAccount,LedgerJournal,LedgerLine
from apps.finance.ledger_service import _period,approve_journal,post_journal
from apps.finance.ledger_validation import validate_lines
from apps.finance.financial_reports import FinancialBase,checked
from .models import POSElectronicReceipt,POSElectronicEvidence,ElectronicClearingPayout,ElectronicClearingAllocation,MembershipReceipt,FolioSettlement,CustomerCreditReceipt
from .electronic_receipt import validate_post as validate_receipt
ZERO=Decimal('0.00')
CHANNELS=('mobile_money','card','bank_transfer')
def role(request,expected):
    if request.user.is_superuser or not request.user.groups.filter(name__in=expected).exists():raise PermissionDenied('Assigned Finance or General Manager role required.')
def fmt(v):return format(v,'.2f')
def sum_field(q,key):return q.aggregate(t=Sum(key))['t'] or ZERO
def available(account,day,exclude=None):
    q=LedgerLine.objects.filter(account=account,journal__branch_id=account.branch_id)
    if exclude:q=q.exclude(journal_id=exclude)
    posted=q.filter(journal__status='posted',journal__business_date__lte=day)
    # Do not spend credits already reserved by any draft/approved journal.
    return sum_field(posted,'debit')-sum_field(posted,'credit')-sum_field(q.exclude(journal__status='posted'),'credit')
def valid_source(r,branch,day,channel,clearing):
    if r.pos_check.branch_id!=branch or r.session.branch_id!=branch or r.clearing_account_id!=clearing.pk or r.evidence.channel!=channel or r.business_date>day or r.journal.status!='posted' or r.journal.branch_id!=branch or r.journal.business_date!=r.business_date:
        raise ValidationError('Every receipt must be posted, eligible on the payout date, and use the same original clearing account and channel.')
    try:validate_receipt(r.journal)
    except DjangoValidationError as exc:raise ValidationError(exc.messages) from exc
    return r.gross-r.cash_amount
def rows_for(p):
    rows=[(p.bank_account,p.bank_amount,ZERO),(p.clearing_account,ZERO,p.gross)]
    if p.fee:rows.append((p.fee_account,p.fee,ZERO))
    return rows
def check_accounts(p):
    for account,kind,cash in [(p.bank_account,'asset',True),(p.clearing_account,'asset',False)]+([(p.fee_account,'expense',False)] if p.fee else []):
        if not account or account.branch_id!=p.branch_id or account.kind!=kind or account.is_cash!=cash or not account.is_active:
            raise ValidationError('Active property accounts of the required classification are mandatory.')
    if bool(p.fee)!=bool(p.fee_account_id):raise ValidationError('Fee account mismatch.')
def validate_post(journal):
    p=ElectronicClearingPayout.objects.filter(journal=journal,branch_id=journal.branch_id).select_related('bank_account','clearing_account','fee_account').first()
    try:
        if not p or journal.source_key!='native-pos-clearing:'+str(p.pk) or journal.business_date!=p.business_date or journal.cash_activity!='operating':
            raise ValidationError('Payout journal source mismatch.')
        check_accounts(p)
        allocations=list(p.allocations.select_related('receipt__journal','receipt__evidence','receipt__session','receipt__pos_check'))
        if not allocations or p.gross!=p.bank_amount+p.fee or p.gross!=sum((a.amount for a in allocations),ZERO):raise ValidationError('Payout allocation total mismatch.')
        for a in allocations:
            if a.amount!=valid_source(a.receipt,p.branch_id,p.business_date,p.channel,p.clearing_account):raise ValidationError('Receipt allocation differs from original electronic portion.')
        if p.gross>available(p.clearing_account,p.business_date,exclude=journal.pk):raise ValidationError('Insufficient clearing ledger balance at payout date.')
        expected=rows_for(p)
        if journal.lines.count()!=len(expected) or set(journal.lines.values_list('account_id','debit','credit'))!={(a.pk,d,c) for a,d,c in expected}:raise ValidationError('Payout journal lines differ from verified allocations.')
    except ValidationError as exc:raise DjangoValidationError(str(exc.detail)) from exc
class PayoutInput(serializers.Serializer):
    receipts=serializers.ListField(child=serializers.UUIDField(),min_length=1,max_length=100)
    reference=serializers.CharField(max_length=100)
    business_date=serializers.DateField()
    bank_account=serializers.CharField(max_length=50)
    fee_account=serializers.CharField(max_length=50,allow_blank=True,required=False,default='')
    bank_amount=serializers.DecimalField(max_digits=18,decimal_places=2,min_value=Decimal('.01'))
    fee=serializers.DecimalField(max_digits=18,decimal_places=2,min_value=ZERO)
    evidence=serializers.CharField(min_length=12,max_length=500)
    verified=serializers.BooleanField()
def account(branch,code,kind,cash):
    a=LedgerAccount.objects.filter(branch_id=branch,code=code,kind=kind,is_cash=cash,is_active=True).first()
    if not a:raise ValidationError('Select an active eligible property ledger account.')
    return a
def receipt_data(r):
    return dict(id=str(r.pk),receipt=r.receipt_number,reference=r.evidence.reference,date=r.business_date.isoformat(),channel=r.evidence.channel,outlet=r.pos_check.outlet.name,clearing=r.clearing_account.code,clearing_id=str(r.clearing_account_id),amount=fmt(r.gross-r.cash_amount))
def payout_data(p):
    return dict(id=str(p.pk),reference=p.reference,date=p.business_date.isoformat(),channel=p.channel,clearing=p.clearing_account.code,bank=p.bank_account.code,fee_account=p.fee_account.code if p.fee_account_id else '',gross=fmt(p.gross),bank_amount=fmt(p.bank_amount),fee=fmt(p.fee),evidence=p.evidence,journal_id=str(p.journal_id),status=p.journal.status,receipt_count=p.allocations.count(),prepared_by=p.journal.prepared_by.get_username())
class ClearingCentre(FinancialBase):
    def get(self,request):
        role(request,('Financial Manager','General Manager'))
        branch=self.scope(request)['branch_id']
        source=POSElectronicReceipt.objects.filter(pos_check__branch_id=branch,journal__branch_id=branch,journal__status='posted')
        unallocated=source.filter(clearing_allocation__isnull=True)
        pending=source.filter(clearing_allocation__payout__journal__status__in=('draft','approved'))
        settled=source.filter(clearing_allocation__payout__journal__status='posted')
        def electronic(q):return fmt(sum_field(q,'gross')-sum_field(q,'cash_amount'))
        source_accounts=LedgerAccount.objects.filter(branch_id=branch,pk__in=source.values('clearing_account_id')).order_by('code')
        balances=[]
        for a in source_accounts:
            s=source.filter(clearing_account=a)
            outstanding=s.exclude(clearing_allocation__payout__journal__status='posted')
            lines=LedgerLine.objects.filter(account=a,journal__branch_id=branch,journal__status='posted',journal__business_date__lte=timezone.localdate())
            gl=sum_field(lines,'debit')-sum_field(lines,'credit')
            native=sum_field(outstanding,'gross')-sum_field(outstanding,'cash_amount')
            balances.append(dict(code=a.code,name=a.name,posted_gl=fmt(gl),native_outstanding=fmt(native),difference=fmt(gl-native),pending=electronic(pending.filter(clearing_account=a))))
        receipts=unallocated.select_related('pos_check__outlet','evidence','clearing_account').order_by('business_date','pk')[:500]
        payouts=ElectronicClearingPayout.objects.filter(branch_id=branch).select_related('journal__prepared_by','clearing_account','bank_account','fee_account').order_by('-business_date','-created_at')[:200]
        r=Response(dict(receipts=[receipt_data(x) for x in receipts],unallocated_count=unallocated.count(),payouts=[payout_data(x) for x in payouts],balances=balances,
            totals=dict(unallocated=electronic(unallocated),pending=electronic(pending),reconciled=electronic(settled)),
            accounts=list(LedgerAccount.objects.filter(branch_id=branch,is_active=True).filter(kind__in=('asset','expense')).order_by('code').values('code','name','kind','is_cash'))))
        r['Cache-Control']='no-store';return r
    @transaction.atomic
    def post(self,request):
        role(request,('Financial Manager',))
        branch=self.scope(request)['branch_id']
        form=PayoutInput(data=request.data);form.is_valid(raise_exception=True);v=form.validated_data
        if not v['verified'] or v['business_date']>timezone.localdate():raise ValidationError('Verify actual bank credit and provider settlement statement; future dates are prohibited.')
        if len(set(v['receipts']))!=len(v['receipts']):raise ValidationError('Duplicate receipt selection.')
        Branch.objects.select_for_update().get(pk=branch)
        reference=v['reference'].strip().upper()
        from apps.finance.event_finance_models import EventAdvance
        if EventAdvance.objects.filter(booking__branch_id=branch,reference__iexact=reference).exists():raise ValidationError('Reference already used for an event advance.')
        if CustomerCreditReceipt.objects.filter(branch_id=branch,reference__iexact=reference).exists():raise ValidationError('Reference already used for a customer credit receipt.')
        if ElectronicClearingPayout.objects.filter(branch_id=branch,reference__iexact=reference).exists():raise ValidationError('Bank credit reference already allocated; do not post twice.')
        if MembershipReceipt.objects.filter(branch_id=branch,reference__iexact=reference).exists() or FolioSettlement.objects.filter(branch_id=branch,deposit__isnull=True,reference__iexact=reference).exists():raise ValidationError('Bank reference already used by another payment workflow.')
        receipts=list(POSElectronicReceipt.objects.select_for_update().filter(pk__in=v['receipts'],pos_check__branch_id=branch).order_by('pk'))
        if len(receipts)!=len(v['receipts']):raise ValidationError('Receipt not found in assigned property.')
        if ElectronicClearingAllocation.objects.filter(receipt__in=receipts).exists():raise ValidationError('Receipt already allocated to a payout.')
        if POSElectronicEvidence.objects.filter(pos_check__branch_id=branch,channel='bank_transfer',reference__iexact=reference,status__in=('pending','matched','settled')).exclude(pk__in=[r.evidence_id for r in receipts]).exists():raise ValidationError('Reference belongs to another bank-transfer receipt or pending evidence.')
        first=receipts[0];clearing=first.clearing_account;channel=first.evidence.channel
        if channel not in CHANNELS:raise ValidationError('Unsupported payment channel.')
        amounts=[valid_source(r,branch,v['business_date'],channel,clearing) for r in receipts]
        gross=sum(amounts,ZERO)
        if gross!=v['bank_amount']+v['fee']:raise ValidationError('Bank credit plus documented fee must exactly equal selected electronic receipt amounts.')
        if not v['fee'] and v['fee_account']:raise ValidationError('Do not select a fee account for a zero fee.')
        bank=account(branch,v['bank_account'],'asset',True)
        fee_account=account(branch,v['fee_account'],'expense',False) if v['fee'] else None
        key=uuid.uuid4()
        p=ElectronicClearingPayout(id=key,branch_id=branch,channel=channel,reference=reference,business_date=v['business_date'],clearing_account=clearing,bank_account=bank,fee_account=fee_account,gross=gross,bank_amount=v['bank_amount'],fee=v['fee'],evidence=v['evidence'])
        check_accounts(p)
        if gross>available(clearing,p.business_date):raise ValidationError('Insufficient available clearing ledger balance. Reconcile prior postings.')
        period=checked(_period,branch_id=branch,business_date=p.business_date)
        if not LedgerJournal.objects.filter(branch_id=branch,is_opening=True,status='posted',business_date__lt=p.business_date).exists():raise ValidationError('Verified opening balance required.')
        rows=rows_for(p)
        try:validate_lines([(a.kind,a.is_cash,d,c) for a,d,c in rows],cash_activity='operating')
        except ValueError as exc:raise ValidationError(str(exc)) from exc
        p.journal=LedgerJournal.objects.create(branch_id=branch,period=period,source_key='native-pos-clearing:'+str(key),business_date=p.business_date,evidence=reference+' · '+p.evidence,cash_activity='operating',prepared_by=request.user)
        LedgerLine.objects.bulk_create([LedgerLine(journal=p.journal,account=a,debit=d,credit=c) for a,d,c in rows])
        p.save(force_insert=True)
        ElectronicClearingAllocation.objects.bulk_create([ElectronicClearingAllocation(payout=p,receipt=r,amount=a) for r,a in zip(receipts,amounts)])
        return Response(payout_data(p),status=201)
class ClearingDetail(FinancialBase):
    def get(self,request,payout_id):
        role(request,('Financial Manager','General Manager'))
        from rest_framework.exceptions import NotFound
        p=ElectronicClearingPayout.objects.filter(branch_id=self.scope(request)['branch_id'],pk=payout_id).first()
        if not p:raise NotFound('Payout not found.')
        r=Response({**payout_data(p),'receipts':[receipt_data(a.receipt) for a in p.allocations.select_related('receipt__evidence','receipt__pos_check__outlet','receipt__clearing_account').order_by('receipt__business_date','pk')]})
        r['Cache-Control']='no-store';return r
