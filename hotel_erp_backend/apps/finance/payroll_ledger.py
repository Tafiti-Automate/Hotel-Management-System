"""Prepare one noncash accrual from the immutable, posted HR payroll register."""
import hashlib
import json
import uuid
from collections import defaultdict
from datetime import date
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from apps.departments.models import Branch
from apps.employees.models import PayrollPeriod
from .asset_calculation import month_end,ZERO
from .financial_reports import FinancialBase,checked
from .customer_receipts import authorized
from .ledger_models import LedgerAccount,LedgerJournal,LedgerLine
from .ledger_service import prepare_journal
from .payroll_ledger_models import PayrollAccrual

PREFIX='payroll-accrual:'
EARNINGS=('eligible_basic_pay','arrears','leave_transport','baggage_allowance','service_charge','housing_allowance','other_earnings')
DEDUCTIONS=('nssf_employee','paye','local_service_tax','union_dues','staff_debtors','salary_advance','other_deductions')
CREDITS={'nssf_total':'liability','paye':'liability','local_service_tax':'liability','union_dues':'liability',
         'staff_debtors':'asset','salary_advance':'asset','other_deductions':'liability','net_pay':'liability'}
FIELDS=(*EARNINGS,*DEDUCTIONS,'overtime_pay','gross_pay','nssf_employer','nssf_total','total_deductions','net_pay')
MAX_ENTRIES=5000


def fmt(v):return format(v,'.2f')


def source(period):
    if (period.status!='posted' or not period.posted_at or not period.approved_at or not period.submitted_at
        or not period.posted_by_id or not period.approved_by_id or not period.submitted_by_id
        or period.approved_by_id==period.submitted_by_id):
        raise ValidationError('Independently approved and finalized HR payroll required.')
    day=month_end(date(period.year,period.month,1))
    if day>timezone.localdate():raise ValidationError('Payroll month must be complete.')
    entries=list(period.entries.select_related('department').prefetch_related('advance_repayments__advance').order_by('pk')[:MAX_ENTRIES+1])
    if not entries or len(entries)>MAX_ENTRIES:raise ValidationError('Payroll must contain between 1 and 5,000 entries.')
    totals=defaultdict(lambda:ZERO);depts={};digest=[]
    for e in entries:
        v={k:getattr(e,k) for k in FIELDS}
        if any(not n.is_finite() or n<0 for n in v.values()):raise ValidationError('Invalid finalized payroll amounts.')
        if (sum((v[k] for k in EARNINGS),ZERO)!=e.gross_pay or sum((v[k] for k in DEDUCTIONS),ZERO)!=e.total_deductions
            or e.gross_pay-e.total_deductions!=e.net_pay or e.nssf_employee+e.nssf_employer!=e.nssf_total
            or e.overtime_pay>e.other_earnings):
            raise ValidationError('Payroll gross, deductions, overtime or net pay do not reconcile.')
        repayments=list(e.advance_repayments.all())
        if sum((r.amount for r in repayments),ZERO)!=e.salary_advance or any(r.advance.employee_id!=e.employee_id for r in repayments):
            raise ValidationError('Salary advance repayment records do not reconcile.')
        key=str(e.department_id)
        group=depts.setdefault(key,dict(name=e.department.name,gross=ZERO,employer=ZERO,basic=ZERO,overtime=ZERO,allowances=ZERO))
        group['gross']+=e.gross_pay;group['employer']+=e.nssf_employer
        group['basic']+=e.eligible_basic_pay;group['overtime']+=e.overtime_pay
        group['allowances']+=e.gross_pay-e.eligible_basic_pay-e.overtime_pay
        for k,n in v.items():totals[k]+=n
        digest.append([str(e.pk),str(e.employee_id),key,[fmt(v[k]) for k in FIELDS],
            sorted((str(r.pk),str(r.advance_id),fmt(r.amount)) for r in repayments)])
    fingerprint=hashlib.sha256(json.dumps([str(period.pk),period.statutory_rule_version,digest],separators=(',',':')).encode()).hexdigest()
    return day,totals,depts,fingerprint


def account(branch,code,kind):
    a=LedgerAccount.objects.filter(branch_id=branch,code=code,kind=kind,is_active=True,is_cash=False).first()
    if not a:raise ValidationError('Select active noncash property accounts with the required classification.')
    return a


def credit_available(a,day,exclude=None):
    q=LedgerLine.objects.filter(account=a,journal__branch_id=a.branch_id)
    if exclude:q=q.exclude(journal_id=exclude)
    p=q.filter(journal__status='posted',journal__business_date__lte=day).aggregate(d=Sum('debit'),c=Sum('credit'))
    return (p['d'] or ZERO)-(p['c'] or ZERO)-(q.exclude(journal__status='posted').aggregate(c=Sum('credit'))['c'] or ZERO)


def journal_rows(branch,day,totals,depts,mapping,exclude=None):
    if set(mapping)!= {'departments','credits'} or not isinstance(mapping['departments'],dict) or not isinstance(mapping['credits'],dict):
        raise ValidationError('Explicit department and deduction mappings required.')
    if set(mapping['departments'])!=set(depts):raise ValidationError('Map every department in the finalized snapshot.')
    needed={k for k in CREDITS if totals[k]>0}
    if set(mapping['credits'])!=needed:raise ValidationError('Map exactly the nonzero payroll credit categories.')
    rows=defaultdict(lambda:[ZERO,ZERO]);objects={}
    def add(a,d=ZERO,c=ZERO):
        objects[a.pk]=a;rows[a.pk][0]+=d;rows[a.pk][1]+=c
    for key,g in depts.items():
        m=mapping['departments'][key]
        expected={k for k in ('gross','employer') if g[k]>0}
        if not isinstance(m,dict) or set(m)!=expected:raise ValidationError('Map each nonzero department expense.')
        for k in expected:add(account(branch,m[k],'expense'),d=g[k])
    credit_ids=set()
    for k in sorted(needed):
        a=account(branch,mapping['credits'][k],CREDITS[k])
        if a.pk in credit_ids:raise ValidationError('Use distinct accounts for each deduction or payable category.')
        credit_ids.add(a.pk)
        if a.kind=='asset' and totals[k]>credit_available(a,day,exclude):
            raise ValidationError('Insufficient reconciled staff debtor or advance asset balance.')
        add(a,c=totals[k])
    if len(rows)<2 or len(rows)>200 or any(d and c for d,c in rows.values()):raise ValidationError('Invalid or excessive payroll journal lines.')
    return [(objects[k],d,c) for k,(d,c) in sorted(rows.items(),key=lambda pair:objects[pair[0]].code)]


class Input(serializers.Serializer):
    period=serializers.UUIDField()
    mapping=serializers.JSONField()
    evidence=serializers.CharField(min_length=12,max_length=500)
    confirmed=serializers.BooleanField()


@transaction.atomic
def prepare(actor,branch_id,**v):
    authorized(actor,True)
    Branch.objects.select_for_update().get(pk=branch_id)
    p=PayrollPeriod.objects.select_for_update().filter(pk=v['period'],branch_id=branch_id).first()
    if not p or not v['confirmed'] or PayrollAccrual.objects.filter(period=p).exists():
        raise ValidationError('Select unlinked posted payroll and confirm no prior accrual.')
    day,totals,depts,digest=source(p)
    opening=LedgerJournal.objects.filter(branch_id=branch_id,status='posted',is_opening=True,business_date__lt=day).first()
    if not opening:raise ValidationError('Verified opening ledger required.')
    lines=journal_rows(branch_id,day,totals,depts,v['mapping'])
    key=uuid.uuid4()
    j=prepare_journal(actor=actor,branch_id=branch_id,source_key=PREFIX+str(key),business_date=day,
        evidence='Finalized payroll '+p.label+' · '+v['evidence'],lines=[(a.code,d,c) for a,d,c in lines])
    return PayrollAccrual.objects.create(id=key,period=p,journal=j,mapping=v['mapping'],source_digest=digest,
        totals={k:fmt(n) for k,n in totals.items()},evidence=v['evidence'])


def validate_accrual_post(journal):
    link=PayrollAccrual.objects.filter(journal=journal,period__branch_id=journal.branch_id).select_related('period').first()
    if not link or journal.source_key!=PREFIX+str(link.pk) or journal.is_opening or journal.cash_activity:
        raise ValidationError('Missing payroll accrual source.')
    day,totals,depts,digest=source(link.period)
    if day!=journal.business_date or digest!=link.source_digest or link.totals!={k:fmt(n) for k,n in totals.items()}:
        raise ValidationError('Finalized payroll source changed after preparation.')
    lines=journal_rows(journal.branch_id,day,totals,depts,link.mapping,exclude=journal.pk)
    if journal.lines.count()!=len(lines) or set(journal.lines.values_list('account_id','debit','credit'))!={(a.pk,d,c) for a,d,c in lines}:
        raise ValidationError('Journal lines no longer match payroll source.')


def output(r):
    return dict(id=str(r.pk),period=r.period.label,journal=str(r.journal_id),status=r.journal.status,
        gross=r.totals['gross_pay'],employer_nssf=r.totals['nssf_employer'],net=r.totals['net_pay'],evidence=r.evidence)


class PayrollAccrualCentre(FinancialBase):
    def get(self,request):
        scope=self.scope(request);authorized(request.user);branch=scope['branch_id']
        options=[];notices=[]
        for p in PayrollPeriod.objects.filter(branch_id=branch,status='posted',gl_accrual__isnull=True).order_by('-year','-month')[:100]:
            try:day,totals,depts,_=source(p)
            except ValidationError:
                notices.append('Payroll '+p.label+' needs source review.');continue
            options.append(dict(id=str(p.pk),label=p.label,day=day.isoformat(),totals={k:fmt(n) for k,n in totals.items()},
                departments=[dict(id=k,name=g['name'],**{f:fmt(n) for f,n in g.items() if f!='name'}) for k,g in depts.items()],
                credits=[dict(key=k,kind=kind,amount=fmt(totals[k])) for k,kind in CREDITS.items() if totals[k]>0]))
        result=Response(dict(periods=options,accruals=[output(r) for r in PayrollAccrual.objects.filter(period__branch_id=branch).select_related('period','journal').order_by('-period__year','-period__month')[:100]],
            accounts=list(LedgerAccount.objects.filter(branch_id=branch,is_active=True,is_cash=False,kind__in=('expense','asset','liability')).order_by('code').values('code','name','kind')),notices=notices))
        result['Cache-Control']='no-store';return result
    def post(self,request):
        scope=self.scope(request);data=Input(data=request.data);data.is_valid(raise_exception=True)
        return Response(output(checked(prepare,**scope,**data.validated_data)),status=201)
