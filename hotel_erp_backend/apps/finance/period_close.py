"""Independent monthly close using the existing operational fiscal-period lock."""
import hashlib
import json
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.exceptions import ValidationError as ApiValidationError
from apps.departments.models import Branch
from apps.employees.models import PayrollPeriod
from apps.materials_control.models import FiscalPeriod
from .financial_reports import FinancialBase,checked
from .customer_receipts import authorized
from .ledger_models import LedgerAccount,LedgerJournal,LedgerLine
from .ledger_service import _scope
from .asset_models import FixedAsset
from .asset_calculation import ZERO,month_end,next_month_end,monthly_charge
from .asset_service import asset_report
from .bank_statement_models import BankStatementBatch
from .bank_statements import report as bank_report
from .reconciliation_models import AccountReconciliation
from .reconciliation_service import snapshot as account_snapshot
from .receivables import receivables
from .payroll_ledger import source as payroll_source
from .period_close_models import FinancialPeriodReview

EVIDENCE=('customer','supplier','inventory','payroll','other')


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),default=str).encode()).hexdigest()


def ledger_evidence(branch,end):
    h=hashlib.sha256()
    balances={}
    journal_totals={}
    invalid=False
    for j in LedgerJournal.objects.filter(branch_id=branch,business_date__lte=end).order_by('pk').values_list('pk','period_id','business_date','source_key','status','is_opening','cash_activity','approved_by_id','posted_by_id'):
        h.update((json.dumps(j,default=str)+'\n').encode())
        if j[4]=='posted':journal_totals[j[0]]=[ZERO,0]
    q=LedgerLine.objects.filter(journal__branch_id=branch,journal__business_date__lte=end).order_by('pk').values_list('pk','journal_id','journal__status','account_id','account__branch_id','account__code','account__kind','account__is_cash','debit','credit')
    for pk,jid,status,aid,owner,code,kind,cash,debit,credit in q.iterator():
        h.update((json.dumps([pk,jid,status,aid,owner,code,kind,cash,debit,credit],default=str)+'\n').encode())
        if owner!=branch:invalid=True
        if status=='posted':
            balances[code]=balances.get(code,ZERO)+debit-credit
            journal_totals[jid][0]+=debit-credit
            journal_totals[jid][1]+=1
    invalid=invalid or any(v[0]!=0 or v[1]<2 for v in journal_totals.values())
    return h.hexdigest(),{k:format(v,'.2f') for k,v in sorted(balances.items())},invalid


def close_snapshot(period,actor):
    branch,start,end=period.branch_id,period.start_date,period.end_date
    sections={}
    def item(key,blockers,data=None):
        sections[key]={'blockers':list(blockers),'evidence':data if data is not None else {}}
    issue=[]
    opening=LedgerJournal.objects.filter(branch_id=branch,is_opening=True,status='posted',business_date__lt=start).first()
    if period.status!='open':issue.append('Fiscal period is not open.')
    if start.day!=1 or end!=month_end(start) or end>timezone.localdate():issue.append('Use a completed full calendar month.')
    if not opening:issue.append('Verified posted opening must precede the month.')
    if FiscalPeriod.objects.filter(branch_id=branch,start_date__lte=end,end_date__gte=start).exclude(pk=period.pk).exists():
        issue.append('Overlapping fiscal period.')
    if opening and FiscalPeriod.objects.filter(branch_id=branch,status='open',end_date__lt=start,end_date__gt=opening.business_date).exists():
        issue.append('Close earlier native accounting periods first.')
    item('period',issue,{'start':str(start),'end':str(end),'opening':str(opening.pk) if opening else ''})
    checklist=period.pre_close_checklist()
    item('operations',checklist['blockers'],checklist)
    ld,balances,invalid=ledger_evidence(branch,end)
    pending=LedgerJournal.objects.filter(branch_id=branch,business_date__lte=end).exclude(status='posted').count()
    mismatched=LedgerJournal.objects.filter(branch_id=branch,business_date__range=(start,end)).exclude(period_id=period.pk).count()
    issue=[]
    if pending:issue.append(f'{pending} journal(s) at or before cutoff are unposted.')
    if mismatched or invalid:issue.append('Invalid ledger period, cross-property entry or unbalanced journal.')
    item('ledger',issue,{'digest':ld,'balances':balances,'unposted':pending})
    issue=[];cash=[]
    if opening:
        accounts=LedgerAccount.objects.filter(branch_id=branch,is_cash=True).filter(Q(is_active=True)|Q(ledgerline__journal__business_date__lte=end,ledgerline__journal__status='posted')).distinct().order_by('code')
        for a in accounts:
            try:
                balance,fingerprint=account_snapshot(a,end)
                b=BankStatementBatch.objects.filter(account=a,end=end,status='confirmed').first()
                if b:
                    report,current=bank_report(b)
                    s=report['summary']
                    valid=not report['stale'] and current==fingerprint and s==b.approved_summary and not s['unmatched_bank_count'] and not s['invalid_matches'] and Decimal(s['difference'])==0
                    evidence=str(b.pk)
                else:
                    r=AccountReconciliation.objects.filter(account=a,as_of=end,source_type='cash',confirmed_at__isnull=False,ledger_digest=fingerprint,ledger_balance=balance,source_balance=balance).exclude(confirmed_by_id=None).order_by('-confirmed_at').first()
                    valid=bool(r and r.prepared_by_id!=r.confirmed_by_id);evidence=str(r.pk) if r else ''
                if not valid:issue.append('Missing or stale confirmed bank statement or physical cash count: '+a.code)
                cash.append({'account':a.code,'balance':format(balance,'.2f'),'digest':fingerprint,'evidence':evidence,'valid':valid})
            except (ValidationError,ApiValidationError) as exc:
                issue.append('Cash account '+a.code+' requires reconciliation.')
    item('cash',issue,cash)
    issue=[]
    valuation=period.inventory_valuation_reconciliation()
    if valuation['unvalued_count']:issue.append('Inventory movements contain missing historical valuations.')
    if valuation['transfer_period_warnings']:issue.append('Inventory transfer valuations or timing require resolution.')
    item('inventory',issue,valuation)
    issue=[]
    ar={}
    if opening:
        try:
            ar=receivables(branch,end)
            if ar['ar_exceptions'] or any(Decimal(r['difference'])!=0 for r in ar['ar_summary']):
                issue.append('Native customer receivable differences or source exceptions remain.')
            ar={'accounts':ar['ar_summary'],'exceptions':ar['ar_exceptions']}
        except (ApiValidationError,ValidationError):
            issue.append('Native receivables require review.')
    item('receivables',issue,ar)
    issue=[];pay=[]
    p=PayrollPeriod.objects.filter(branch_id=branch,year=end.year,month=end.month).first()
    if p:
        try:
            day,totals,depts,fingerprint=payroll_source(p)
            link=getattr(p,'gl_accrual',None)
            if not link or link.journal.status!='posted' or link.journal.branch_id!=branch or link.journal.business_date!=day or link.source_digest!=fingerprint:
                issue.append('Finalize payroll and post its valid GL accrual.')
            else:
                pay=[str(p.pk),str(link.pk),fingerprint,str(link.journal_id)]
        except ValidationError:issue.append('Payroll source is not finalized or does not reconcile.')
    item('payroll',issue,pay)
    issue=[];assets=[]
    if opening:
        try:
            r=asset_report(actor=actor,branch_id=branch,start=start,end=end)
            if any(Decimal(a['difference'])!=0 for a in r['asset_reconciliation']):
                issue.append('Fixed asset mapped balances differ from GL.')
            for a in FixedAsset.objects.filter(branch_id=branch,opening_date__lte=end).filter(Q(acquisition_journal__isnull=True)|Q(acquisition_journal__status='posted')).prefetch_related('depreciations__journal').select_related('disposal__journal'):
                d=getattr(a,'disposal',None)
                if d and d.journal.status=='posted' and d.disposal_date<=end:continue
                acc=a.opening_depreciation;last=month_end(a.opening_date)
                for dep in sorted(a.depreciations.all(),key=lambda x:x.period_end):
                    if dep.period_end>end:continue
                    if dep.journal.status!='posted' or dep.period_end!=next_month_end(last) or dep.amount!=monthly_charge(a.cost,acc,a.residual_value,a.annual_rate):
                        issue.append('Invalid or pending depreciation: '+a.tag);break
                    acc+=dep.amount;last=dep.period_end
                if last<end and monthly_charge(a.cost,acc,a.residual_value,a.annual_rate)>0:
                    issue.append('Depreciation due through cutoff: '+a.tag)
            assets=r['asset_reconciliation']
        except (ValidationError,ValueError):issue.append('Fixed asset register requires review.')
    item('assets',issue,assets)
    return {'sections':sections,'can_submit':not any(s['blockers'] for s in sections.values())}


def get_period(branch,key,lock=False):
    q=FiscalPeriod.objects.filter(branch_id=branch,pk=key)
    if lock:q=q.select_for_update()
    p=q.first()
    if not p:raise NotFound('Fiscal period not found in assigned property.')
    return p


def validate_close_review(period,actor,review_id):
    # Also invoked by the legacy model close method, preventing a bypass.
    if not review_id:
        raise ValidationError('Use the Financial Period Closing Centre; native GL requires independent review.')
    _scope(actor,period.branch_id,('General Manager',))
    authorized(actor)
    r=FinancialPeriodReview.objects.select_for_update().filter(pk=review_id,period=period,status='submitted').first()
    if not r or r.prepared_by_id==actor.pk:
        raise ValidationError('Use an independently prepared Financial Period Closing Centre review.')
    current=close_snapshot(period,actor)
    if not current['can_submit'] or digest(current)!=r.digest:
        raise ValidationError('Close evidence changed or blockers exist. Reject and prepare a new review.')
    return r


class Evidence(serializers.Serializer):
    evidence=serializers.DictField(child=serializers.CharField(min_length=12,max_length=500))


class Decision(serializers.Serializer):
    decision=serializers.ChoiceField(choices=('approve','reject'))
    note=serializers.CharField(min_length=12,max_length=500)


def row(p):
    return dict(id=str(p.pk),name=p.name,start=str(p.start_date),end=str(p.end_date),status=p.status,close_note=p.close_note)


def review_row(r):
    return dict(id=str(r.pk),status=r.status,evidence=r.evidence,snapshot=r.snapshot,digest=r.digest,
        prepared_by=r.prepared_by.get_username(),reviewed_by=r.reviewed_by.get_username() if r.reviewed_by_id else '',review_note=r.review_note)


class PeriodCloseCentre(FinancialBase):
    def get(self,request):
        scope=self.scope(request);authorized(request.user)
        result=Response(dict(periods=[row(p) for p in FiscalPeriod.objects.filter(branch_id=scope['branch_id']).order_by('-start_date')[:100]]))
        result['Cache-Control']='no-store';return result


class PeriodCloseDetail(FinancialBase):
    @transaction.atomic
    def get(self,request,period_id):
        scope=self.scope(request);authorized(request.user)
        Branch.objects.select_for_update().get(pk=scope['branch_id'])
        p=get_period(scope['branch_id'],period_id)
        history=[review_row(r) for r in p.financial_reviews.select_related('prepared_by','reviewed_by').order_by('-prepared_at')]
        current=close_snapshot(p,request.user) if p.status=='open' else None
        result=Response(dict(period=row(p),current=current,reviews=history,evidence_fields=list(EVIDENCE)))
        result['Cache-Control']='no-store';return result

    @transaction.atomic
    def post(self,request,period_id):
        scope=self.scope(request);authorized(request.user,True)
        form=Evidence(data=request.data);form.is_valid(raise_exception=True)
        evidence=form.validated_data['evidence']
        if set(evidence)!=set(EVIDENCE):raise ApiValidationError('Every manual reconciliation category requires documentary evidence.')
        Branch.objects.select_for_update().get(pk=scope['branch_id'])
        p=get_period(scope['branch_id'],period_id,True)
        current=close_snapshot(p,request.user)
        if not current['can_submit'] or p.financial_reviews.filter(status__in=('submitted','approved')).exists():
            raise ApiValidationError('Resolve all blockers and existing review first.')
        r=FinancialPeriodReview.objects.create(period=p,evidence=evidence,snapshot=current,digest=digest(current),prepared_by=request.user)
        return Response(review_row(r),status=201)


class PeriodCloseDecision(FinancialBase):
    @transaction.atomic
    def post(self,request,period_id):
        scope=self.scope(request);authorized(request.user)
        if not request.user.groups.filter(name='General Manager').exists():raise PermissionDenied('Independent General Manager decision required.')
        form=Decision(data=request.data);form.is_valid(raise_exception=True)
        Branch.objects.select_for_update().get(pk=scope['branch_id'])
        p=get_period(scope['branch_id'],period_id,True)
        r=p.financial_reviews.select_for_update().filter(status='submitted').first()
        if not r or r.prepared_by_id==request.user.pk or p.status!='open':
            raise ApiValidationError('Independent pending review required.')
        v=form.validated_data
        if v['decision']=='approve':
            checked(p.close,actor=request.user,note=v['note'],review_id=r.pk)
            r.refresh_from_db()
        else:
            r.status='rejected';r.reviewed_by=request.user;r.reviewed_at=timezone.now();r.review_note=v['note']
            r.save(update_fields=('status','reviewed_by','reviewed_at','review_note'))
        return Response(review_row(r))
