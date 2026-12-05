"""Maker/checker monthly budgets, explicitly entered for every mapped P&L account."""
from calendar import monthrange
from datetime import date
from decimal import Decimal, InvalidOperation
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError,PermissionDenied,NotFound
from apps.departments.models import Branch
from .ledger_models import LedgerAccount
from .ledger_service import _scope
from .profitability_budget_models import ProfitabilityBudget

ZERO=Decimal("0.00")

def note_value(value):
    if not isinstance(value,str) or not 12<=len(value.strip())<=500:
        raise ValidationError("Provide 12–500 characters of budget evidence.")
    return value.strip()

def template(branch_id):
    from .hotel_profitability import policy,calculation
    mapping=policy(branch_id)
    if not mapping:
        raise ValidationError("Approved property profitability mapping required before budgeting.")
    accounts={a.code:a for a in LedgerAccount.objects.filter(branch_id=branch_id,kind__in=("revenue","expense"))}
    if set(mapping)-set(accounts) or any(a.is_active and code not in mapping for code,a in accounts.items()):
        raise ValidationError("Map every active P&L account and remove unknown codes before budgeting.")
    _,invalid=calculation({},mapping,[(code,accounts[code].kind,ZERO,ZERO) for code in mapping])
    if invalid:
        raise ValidationError("Invalid summary mapping: "+", ".join(invalid))
    snapshot={code:{"kind":accounts[code].kind,"rule":rule} for code,rule in sorted(mapping.items())}
    rows=[{"code":code,"name":accounts[code].name,"kind":accounts[code].kind,"summary_row":rule["row"],"department":rule.get("department"),"detail_row":rule.get("detail_row")}
          for code,rule in sorted(mapping.items())]
    return snapshot,rows

def normalized_amounts(values,snapshot):
    if not isinstance(values,dict) or set(values)!=set(snapshot):
        raise ValidationError("Enter a value for every listed account. Use explicit zero where approved.")
    result={}
    for code,value in values.items():
        if isinstance(value,bool) or not isinstance(value,(int,str)):
            raise ValidationError("Budget amounts must be decimal strings or integers.")
        try:
            amount=Decimal(str(value))
            if not amount.is_finite() or abs(amount)>Decimal("9999999999999999.99") or amount!=amount.quantize(Decimal(".01")):
                raise ValueError
        except (InvalidOperation,ValueError):
            raise ValidationError("Invalid budget amount for "+code)
        result[code]=format(amount,".2f")
    return result

def budget_payload(row):
    return {"id":str(row.pk),"month":row.month.isoformat(),"status":row.status,"amounts":row.amounts,
        "account_count":len(row.amounts),"evidence":row.evidence,"prepared_by":row.prepared_by.get_username(),
        "reviewed_by":row.reviewed_by.get_username() if row.reviewed_by_id else "",
        "reviewed_at":row.reviewed_at.isoformat() if row.reviewed_at else "",
        "review_note":row.review_note}

@transaction.atomic
def submit_budget(*,actor,branch_id,month,amounts,evidence):
    _scope(actor,branch_id)
    if not actor.groups.filter(name="Financial Manager").exists():
        raise PermissionDenied("Financial Manager prepares monthly budgets.")
    if month.day!=1:
        raise ValidationError("Choose the first day of the budget month.")
    evidence=note_value(evidence)
    Branch.objects.select_for_update().get(pk=branch_id)
    snapshot,_=template(branch_id)
    values=normalized_amounts(amounts,snapshot)
    existing=ProfitabilityBudget.objects.filter(branch_id=branch_id,month=month,status__in=("pending","approved")).first()
    if existing:
        if existing.prepared_by_id==actor.pk and existing.amounts==values and existing.mapping_snapshot==snapshot and existing.evidence==evidence:
            return existing,False
        raise ValidationError("An active budget already exists for this month. Approved budgets cannot be overwritten.")
    row=ProfitabilityBudget.objects.create(branch_id=branch_id,month=month,amounts=values,mapping_snapshot=snapshot,
        evidence=evidence,prepared_by=actor)
    return row,True

@transaction.atomic
def review_budget(*,actor,branch_id,budget_id,decision,note):
    _scope(actor,branch_id)
    if not actor.groups.filter(name="General Manager").exists():
        raise PermissionDenied("Independent General Manager approval required.")
    note=note_value(note)
    Branch.objects.select_for_update().get(pk=branch_id)
    row=ProfitabilityBudget.objects.select_for_update().filter(pk=budget_id,branch_id=branch_id).first()
    if not row:
        raise NotFound("Budget not found in this property.")
    if row.prepared_by_id==actor.pk:
        raise PermissionDenied("Independent budget review required.")
    if decision not in ("approved","rejected") or row.status!="pending":
        raise ValidationError("Only pending budgets can be approved or rejected.")
    if decision=="approved":
        snapshot,_=template(branch_id)
        if row.mapping_snapshot!=snapshot:
            raise ValidationError("Account mapping changed. Reject and prepare a fresh budget.")
        normalized_amounts(row.amounts,snapshot)
    row.status=decision;row.reviewed_by=actor;row.reviewed_at=timezone.now();row.review_note=note
    row.save(update_fields=("status","reviewed_by","reviewed_at","review_note"))
    return row

def budget_amounts(branch_id,start,end):
    # Never compare a partial-month actual with a whole-month budget.
    if start.day!=1 or end.day!=monthrange(end.year,end.month)[1]:
        return None,"Budget unavailable for a partial month; no assumed daily proration."
    try:
        snapshot,_=template(branch_id)
    except ValidationError:
        return None,"Approved complete account mapping required for budgets."
    months=[]
    day=start
    while day<=end:
        months.append(day)
        day=date(day.year+int(day.month==12),1 if day.month==12 else day.month+1,1)
    records={row.month:row for row in ProfitabilityBudget.objects.filter(branch_id=branch_id,month__in=months,status="approved")}
    if any(month not in records for month in months):
        return None,"Missing approved budget for one or more included months."
    totals={code:ZERO for code in snapshot}
    for month in months:
        row=records[month]
        if row.mapping_snapshot!=snapshot:
            return None,"Approved budget mapping differs from current account mapping."
        values=normalized_amounts(row.amounts,snapshot)
        for code,value in values.items():
            totals[code]+=Decimal(value)
    # Natural balances: revenue credit positive, expenses debit positive.
    result=[]
    for code,amount in totals.items():
        kind=snapshot[code]["kind"]
        signed=amount if kind=="expense" else -amount
        result.append((code,kind,max(signed,ZERO),max(-signed,ZERO)))
    return result,"Approved full-month budgets; no ledger entries created."
