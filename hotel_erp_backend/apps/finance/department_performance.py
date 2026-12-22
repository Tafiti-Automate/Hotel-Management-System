"""Disjoint client-summary P&L bridge and payroll coverage. No extra GL postings."""
from collections import defaultdict
from datetime import date
from decimal import Decimal
from django.core.exceptions import ValidationError as DjangoValidationError
from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from apps.departments.models import Branch
from core.combined_workspace import branch_sector
from apps.employees.models import PayrollPeriod
from .financial_reports import FinancialBase, DateInput
from .customer_receipts import authorized
from .ledger_models import LedgerAccount, LedgerJournal, LedgerLine
from .hotel_profitability import policy, period_values, calculation, ROWS, REVENUE, DEPTS, EXPENSES
from .profitability_budgets import budget_amounts
from .payroll_ledger import source
from .asset_calculation import month_end

ZERO=Decimal('0.00')
LABELS={n:label for n,label,_ in ROWS}
GROUPS=sorted(EXPENSES)


def money(v):return format(v,'.2f') if v is not None else None


def split(mapping,amounts):
    groups={g:dict(revenue=ZERO,expenses=ZERO) for g in GROUPS}
    for code,kind,debit,credit in amounts:
        rule=mapping[code];row=rule['row']
        if kind=='revenue' and row in REVENUE:
            groups[rule['department']]['revenue']+=credit-debit
        else:
            # Non-operating revenues are displayed as signed reductions in
            # expenses, exactly as the client summary does.
            groups[row]['expenses']+=debit-credit
    return groups


def payroll_trace(branch,start,end,mapping,*,groups=GROUPS,labels=LABELS):
    coverage=[];trace=[];notes=[];linked=defaultdict(lambda:ZERO);complete=True
    # Month-end is the accrual date. No partial month payroll estimate.
    periods=PayrollPeriod.objects.filter(branch_id=branch,status='posted',
        year__range=(start.year,end.year)).select_related('gl_accrual__journal').order_by('year','month')
    for p in periods:
        day=month_end(date(p.year,p.month,1))
        if not start<=day<=end:continue
        r=dict(period=p.label,hr_cost='',posted_cost='',status='source_review_required')
        coverage.append(r)
        try:
            day,totals,depts,digest=source(p)
            gross=totals['gross_pay']+totals['nssf_employer']
            r['hr_cost']=money(gross)
            link=getattr(p,'gl_accrual',None)
            if not link:
                r['status']='not_linked';complete=False;continue
            j=link.journal
            if j.branch_id!=branch or j.business_date!=day or j.source_key!='payroll-accrual:'+str(link.pk) or digest!=link.source_digest:
                raise ValueError('Payroll source fingerprint or journal mismatch.')
            if j.status!='posted':
                r['status']='journal_'+j.status;complete=False;continue
            expenses=defaultdict(lambda:ZERO)
            staged=[]
            for key,g in depts.items():
                m=link.mapping['departments'][key]
                for k in ('gross','employer'):
                    if g[k]<=0:continue
                    code=m[k]
                    rule=mapping.get(code) if mapping is not None else None
                    group=rule['row'] if rule and rule.get('row') in groups else None
                    expenses[code]+=g[k]
                    staged.append(dict(period=p.label,department=g['name'],expense_type=k,account=code,
                        mapped_group=labels[group] if group is not None else 'UNMAPPED',amount=money(g[k]),group=group,value=g[k]))
            lines=list(j.lines.select_related('account'))
            actual=defaultdict(lambda:ZERO)
            for l in lines:
                if l.account.branch_id!=branch:raise ValueError('Cross-property payroll account.')
                if l.account.kind=='expense':
                    if l.credit or l.debit<=0:raise ValueError('Unexpected payroll expense credit.')
                    actual[l.account.code]+=l.debit
            if dict(actual)!=dict(expenses) or sum(actual.values(),ZERO)!=gross:
                raise ValueError('Payroll expense mapping differs from posted GL.')
            r['posted_cost']=money(gross);r['status']='posted'
            if any(t['group'] is None for t in staged):
                r['status']='posted_unmapped';complete=False
            for t in staged:
                group=t.pop('group');value=t.pop('value')
                if group is not None:linked[group]+=value
                trace.append(t)
        except (DjangoValidationError,ValueError,KeyError,TypeError,AttributeError):
            complete=False
            notes.append({'label':'Payroll '+p.label+' requires source or account reconciliation; its linked-cost classification is excluded.'})
    # Detect forged or orphaned native payroll references; GL amounts remain in
    # P&L, but are never silently identified as valid payroll source.
    orphan=LedgerJournal.objects.filter(branch_id=branch,status='posted',business_date__range=(start,end),
        source_key__startswith='payroll-accrual:',payrollaccrual__isnull=True).count()
    if orphan:
        complete=False;notes.append({'label':f'{orphan} posted payroll journal(s) have no linked payroll accrual.'})
    return coverage,trace,linked,complete,notes


def retail_branch_performance(branch_id,start,end):
    """Consolidated retail branch P&L, not inferred department allocations.

    The hotel client's row numbers are not a chart of accounts for retail.
    Roll up all posted in-scope P&L accounts once, and separately validate
    linked payroll evidence using the existing source reconciliation.
    """
    group=0
    label='Supermarket operations (branch total)'
    accounts=LedgerAccount.objects.filter(branch_id=branch_id)
    mapping={code:{'row':group} for code in accounts.filter(kind='expense').values_list('code',flat=True)}
    coverage,trace,linked,complete,notes=payroll_trace(
        branch_id,start,end,mapping,groups=(group,),labels={group:label})
    output=dict(department_performance=[],performance_totals=[],payroll_coverage=coverage,
                payroll_department_trace=trace,notices=notes)
    notes.extend([
        {'label':'Posted retail branch revenue and expenses only. No hotel account mapping or assumed department allocation is used.'},
        {'label':'Payroll is a subset of posted expenses, not an additional deduction. Absence of finalized payroll does not prove salary expense completeness.'},
        {'label':'Department attribution and approved retail budget comparisons are not included in this branch-level report. Unposted journals are excluded.'},
    ])
    opening=LedgerJournal.objects.filter(branch_id=branch_id,is_opening=True,status='posted').first()
    if opening is None or opening.business_date>start:
        notes.insert(0,{'label':'Verified opening balance does not cover this reporting period.'})
        return output
    journals=LedgerJournal.objects.filter(branch_id=branch_id,status='posted',is_opening=False,
                                          business_date__range=(start,end))
    if not journals.exists():
        notes.insert(0,{'label':'No posted journals for this period.'})
        return output
    lines=LedgerLine.objects.filter(journal__in=journals)
    if lines.exclude(account__branch_id=branch_id).exists():
        raise ValidationError('Cross-property ledger account detected.')
    revenue=expense=ZERO
    for row in lines.filter(account__kind__in=('revenue','expense')).values('account__kind').annotate(d=Sum('debit'),c=Sum('credit')):
        if row['account__kind']=='revenue':
            revenue+=row['c']-row['d']
        else:
            expense+=row['d']-row['c']
    contribution=revenue-expense
    payroll=linked[group] if complete else None
    output['department_performance']=[dict(
        id='retail-branch-total',group=label,revenue=money(revenue),expenses=money(expense),
        linked_payroll=money(payroll),other_net_expenses=money(expense-payroll) if payroll is not None else None,
        contribution=money(contribution),margin_pct=money(contribution/revenue*100) if revenue>0 else None,
        budget_contribution=None,variance=None)]
    output['performance_totals']=[dict(revenue=money(revenue),expenses=money(expense),linked_payroll=money(payroll),
        contribution=money(contribution),budget_contribution=None,variance=None)]
    if not complete:
        notes.append({'label':'Linked payroll subtotal and residual expense breakdown are suppressed until all finalized payroll sources in scope are linked and valid.'})
    return output


@transaction.atomic
def performance(actor,branch_id,start,end):
    if start>end or end>timezone.localdate() or (end-start).days>366:
        raise ValidationError('Choose an actual reporting period of at most 367 days.')
    Branch.objects.select_for_update().get(pk=branch_id)
    profile=getattr(settings,'AXIS_DEPLOYMENT_PROFILE','hospitality')
    if profile=='retail_preview' or (profile=='combined' and branch_sector(branch_id)=='retail'):
        return retail_branch_performance(branch_id,start,end)
    mapping=policy(branch_id)
    accounts={a.code:a.kind for a in LedgerAccount.objects.filter(branch_id=branch_id)}
    opening=LedgerJournal.objects.filter(branch_id=branch_id,is_opening=True,status='posted').first()
    result,status,amounts=period_values(branch_id,mapping,accounts,start,end,opening)
    coverage,trace,linked,complete,notes=payroll_trace(branch_id,start,end,mapping)
    notes.insert(0,{'label':status})
    notes.append({'label':'Payroll coverage includes finalized HR periods whose month-end falls in the selected range; absence of finalized payroll is not proof that salaries are complete. Posted linked payroll is already included in total GL expense. Non-operating income is shown as negative expense; groups are disjoint client summary categories, not independent cost centres.'})
    notes.append({'label':'Internal laundry/cafeteria allocations, unposted inventory consumption and other operational costs are not imputed. Client-approved mapping and source reconciliation remain required.'})
    output=dict(department_performance=[],performance_totals=[],payroll_coverage=coverage,payroll_department_trace=trace,notices=notes)
    if result is None:return output
    groups=split(mapping,amounts)
    budget,status=budget_amounts(branch_id,start,end)
    notes.append({'label':status})
    budget_groups=None
    if budget is not None:
        b,missing=calculation(accounts,mapping,budget)
        if b is not None and not missing:budget_groups=split(mapping,budget)
    for key,g in groups.items():
        actual=g['revenue']-g['expenses']
        b=budget_groups[key] if budget_groups is not None else None
        planned=b['revenue']-b['expenses'] if b is not None else None
        output['department_performance'].append(dict(id=str(key),group=LABELS[key],revenue=money(g['revenue']),
            expenses=money(g['expenses']),linked_payroll=money(linked[key]) if complete else None,
            other_net_expenses=money(g['expenses']-linked[key]) if complete else None,
            contribution=money(actual),margin_pct=money(actual/g['revenue']*100) if g['revenue']>0 else None,
            budget_contribution=money(planned),variance=money(actual-planned) if planned is not None else None))
    revenue=sum((g['revenue'] for g in groups.values()),ZERO);expense=sum((g['expenses'] for g in groups.values()),ZERO)
    if revenue-expense!=result[57]:raise ValidationError('Department bridge does not reconcile to posted net profit.')
    planned=sum((g['revenue']-g['expenses'] for g in budget_groups.values()),ZERO) if budget_groups is not None else None
    output['performance_totals']=[dict(revenue=money(revenue),expenses=money(expense),linked_payroll=money(sum(linked.values(),ZERO)) if complete else None,
        contribution=money(revenue-expense),budget_contribution=money(planned),variance=money(revenue-expense-planned) if planned is not None else None)]
    if not complete:notes.append({'label':'Linked payroll subtotal and residual expense breakdown are suppressed until all finalized payroll sources in scope are linked and valid. Posted GL contribution remains unchanged.'})
    return output


class DepartmentPerformance(FinancialBase):
    def get(self,request):
        scope=self.scope(request);authorized(request.user)
        dates=DateInput(data=request.query_params);dates.is_valid(raise_exception=True)
        response=Response(performance(**scope,**dates.validated_data));response['Cache-Control']='no-store';return response
