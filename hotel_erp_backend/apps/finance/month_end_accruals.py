"""Shared month-end accrual readiness for hotel day lock and fiscal close.

Do not create or reopen journals here. The native journal and HR workflows
remain responsible for independent approval and posting.
"""
from django.core.exceptions import ValidationError
from django.db.models import Q
from apps.employees.models import PayrollPeriod,PayrollProfile
from .asset_models import FixedAsset
from .asset_calculation import ZERO,month_end,next_month_end,monthly_charge


def payroll_readiness(branch,day):
    from .payroll_ledger import source
    blockers=[];state=[]
    p=PayrollPeriod.objects.filter(branch_id=branch,year=day.year,month=day.month).select_related('gl_accrual__journal').first()
    if not p:
        if PayrollProfile.objects.filter(employee__branch_id=branch,employee__is_active=True,is_active=True).exists():
            blockers.append('Create and finalize monthly payroll for active payroll profiles before locking month end.')
        return blockers,state
    try:
        cutoff,totals,departments,fingerprint=source(p)
        link=getattr(p,'gl_accrual',None)
        if (not link or link.journal.status!='posted' or link.journal.branch_id!=branch
            or cutoff!=day or link.journal.business_date!=day or link.source_digest!=fingerprint
            or link.journal.source_key!='payroll-accrual:'+str(link.pk)
            or link.totals!={k:format(v,'.2f') for k,v in totals.items()}):
            blockers.append('Finalize monthly payroll and post its valid GL accrual before locking month end.')
        else:
            state=[str(p.pk),str(link.pk),fingerprint,str(link.journal_id)]
    except (ValidationError,ValueError,TypeError):
        blockers.append('Monthly payroll source is not finalized or does not reconcile.')
    return blockers,state


def depreciation_readiness(branch,day):
    blockers=[];state=[]
    assets=FixedAsset.objects.filter(branch_id=branch,opening_date__lte=day).filter(
        Q(acquisition_journal__isnull=True)|Q(acquisition_journal__status='posted',acquisition_journal__business_date__lte=day)
    ).prefetch_related('depreciations__journal__lines').select_related('disposal__journal').order_by('pk')
    for a in assets:
        d=getattr(a,'disposal',None)
        if d and d.journal.status=='posted' and d.disposal_date<=day:
            if d.journal.branch_id!=branch or d.journal.business_date!=d.disposal_date:
                blockers.append('Invalid posted disposal: '+a.tag)
            state.append([str(a.pk),'disposed',str(d.pk),str(d.journal_id)])
            continue
        acc=a.opening_depreciation;last=month_end(a.opening_date);history=[]
        try:
            for dep in sorted(a.depreciations.all(),key=lambda x:x.period_end):
                if dep.period_end>day:continue
                expected=monthly_charge(a.cost,acc,a.residual_value,a.annual_rate)
                lines=list(dep.journal.lines.all())
                if (dep.journal.status!='posted' or dep.journal.branch_id!=branch or dep.journal.business_date!=dep.period_end
                    or dep.period_end!=next_month_end(last) or dep.amount!=expected
                    or len(lines)!=2 or {(l.account_id,l.debit,l.credit) for l in lines}!={(a.expense_account_id,expected,ZERO),(a.accumulated_account_id,ZERO,expected)}):
                    blockers.append('Invalid or pending depreciation: '+a.tag);break
                acc+=dep.amount;last=dep.period_end
                history.append([str(dep.pk),str(dep.journal_id),str(dep.period_end),format(dep.amount,'.2f')])
            if last<day and monthly_charge(a.cost,acc,a.residual_value,a.annual_rate)>0:
                blockers.append('Post depreciation due through month end: '+a.tag)
        except (ValidationError,ValueError,TypeError):
            blockers.append('Invalid registered depreciation policy: '+a.tag)
        state.append([str(a.pk),str(a.opening_date),format(a.cost,'.2f'),format(a.opening_depreciation,'.2f'),
            format(a.residual_value,'.2f'),format(a.annual_rate,'.2f'),str(a.cost_account_id),str(a.expense_account_id),str(a.accumulated_account_id),history])
    return blockers,state
