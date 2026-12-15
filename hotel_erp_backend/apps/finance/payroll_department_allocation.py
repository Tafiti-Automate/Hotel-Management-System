"""Exact payroll allocation from validated finalized entries, never live employee profiles."""
from collections import defaultdict
from decimal import Decimal
from django.db.models import Sum
from .ledger_models import DepartmentSourceMapping, LedgerDepartmentAttribution, LedgerDepartmentSplit
from .payroll_ledger_models import PayrollAccrual

ZERO=Decimal('0.00')


def allocate_payroll(journal):
    # Posting already validates the original payroll fingerprint and account mapping
    # under the property lock. Keep the allocation all-or-nothing.
    if journal.status!='posted' or journal.is_opening:
        return 0
    link=PayrollAccrual.objects.filter(journal=journal,period__branch_id=journal.branch_id).select_related('period').first()
    if not link or journal.source_key!='payroll-accrual:'+str(link.pk):
        return 0
    if LedgerDepartmentAttribution.objects.filter(line__journal=journal).exists() or LedgerDepartmentSplit.objects.filter(line__journal=journal).exists():
        return 0
    from .payroll_ledger import CREDITS
    fields=('gross_pay','nssf_employer',*CREDITS)
    # nssf_employer is not itself a credit key; NSSF total contains both portions.
    grouped=list(link.period.entries.values('department_id').annotate(**{f+'_sum':Sum(f) for f in fields}))
    if not grouped:
        return 0
    keys=['payroll:'+str(g['department_id']) for g in grouped]
    mappings={m.scope_key:m for m in DepartmentSourceMapping.objects.filter(branch_id=journal.branch_id,
        scope_key__in=keys,status='approved',department__branch_id=journal.branch_id,
        effective_date__lte=journal.business_date,reviewed_by__isnull=False,reviewed_at__isnull=False).select_related('department')
        if m.prepared_by_id!=m.reviewed_by_id}
    if set(mappings)!=set(keys):
        return 0
    by_account=defaultdict(lambda:[ZERO,ZERO])
    departments={}
    evidence=defaultdict(set)
    def add(code,mapping,debit=ZERO,credit=ZERO):
        if not debit and not credit:return
        k=(code,mapping.department_id)
        departments[mapping.department_id]=mapping.department
        by_account[k][0]+=debit;by_account[k][1]+=credit
        evidence[k].add(str(mapping.pk))
    for g in grouped:
        key=str(g['department_id']);mapping=mappings['payroll:'+key]
        expense=link.mapping['departments'][key]
        for kind,field in (('gross','gross_pay'),('employer','nssf_employer')):
            value=g[field+'_sum'] or ZERO
            if value:add(expense[kind],mapping,debit=value)
        for kind in CREDITS:
            value=g[kind+'_sum'] or ZERO
            if value:add(link.mapping['credits'][kind],mapping,credit=value)
    lines=list(journal.lines.select_related('account'))
    accounts={l.account.code:l for l in lines}
    if len(accounts)!=len(lines) or set(accounts)!={code for code,_ in by_account}:
        return 0
    sums=defaultdict(lambda:[ZERO,ZERO])
    for (code,_),(d,c) in by_account.items():
        sums[code][0]+=d;sums[code][1]+=c
    if any(l.account.branch_id!=journal.branch_id or sums[code]!=[l.debit,l.credit] for code,l in accounts.items()):
        return 0
    splits=[]
    for (code,department_id),(d,c) in by_account.items():
        department=departments[department_id]
        # Evidence references immutable approved mapping(s) and source digest.
        # A single reporting department may aggregate several HR departments.
        refs=sorted(evidence[(code,department_id)])
        import hashlib
        digest=hashlib.sha256('|'.join(refs).encode()).hexdigest()
        splits.append(LedgerDepartmentSplit(line=accounts[code],department=department,
           code_snapshot=department.code,name_snapshot=department.name,debit=d,credit=c,
           evidence='Payroll '+str(link.pk)+' · source '+link.source_digest+' · mapping digest '+digest))
    LedgerDepartmentSplit.objects.bulk_create(splits)
    return len(splits)
