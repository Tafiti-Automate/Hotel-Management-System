"""Exact, reporting-only shared expense allocation with maker/checker approval."""
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from apps.departments.models import Branch
from apps.audit_logs.services import record_audit
from .financial_reports import FinancialBase
from .client_finance_reports import role,output
from .ledger_models import LedgerLine, ReportingDepartment, LedgerDepartmentAttribution, LedgerDepartmentSplit, SharedCostAllocation


class ShareInput(serializers.Serializer):
    department=serializers.UUIDField()
    weight=serializers.DecimalField(max_digits=15,decimal_places=4,min_value=Decimal('0.0001'))


class ProposalInput(serializers.Serializer):
    line=serializers.UUIDField()
    basis=serializers.ChoiceField(choices=('percentage','consumption'))
    unit=serializers.CharField(max_length=40,allow_blank=True,default='')
    shares=ShareInput(many=True,min_length=2,max_length=50)
    evidence=serializers.CharField(min_length=12,max_length=500)


def exact_shares(amount, weights):
    """Integer largest-remainder allocation; stable tie break by department ID."""
    cents=int(amount*100)
    units={k:int(v*10000) for k,v in weights.items()}
    total=sum(units.values())
    if cents<=0 or not total or any(v<=0 for v in units.values()):
        raise ValidationError('Positive expense and weights required.')
    parts={k:divmod(cents*v,total) for k,v in units.items()}
    remaining=cents-sum(q for q,_ in parts.values())
    winners=set(sorted(parts,key=lambda k:(-parts[k][1],k))[:remaining])
    return {k:Decimal(q+int(k in winners))/100 for k,(q,_) in parts.items()}


def eligible(branch,pk):
    line=LedgerLine.objects.filter(pk=pk,journal__branch_id=branch,account__branch_id=branch,
        account__kind='expense',journal__status='posted',journal__is_opening=False).exclude(
        journal__source_key__startswith='payroll-accrual:').select_related('journal','account').first()
    if not line or line.debit<=0 or line.credit!=0:
        raise ValidationError('Select a posted positive expense debit, excluding payroll.')
    if LedgerDepartmentAttribution.objects.filter(line=line).exists() or LedgerDepartmentSplit.objects.filter(line=line).exists():
        raise ValidationError('Expense already has department attribution.')
    return line


def proposal_row(row):
    return dict(id=str(row.pk),line=str(row.line_id),journal=row.line.journal.source_key,
        account=row.line.account.code,amount=str(row.line.debit),basis=row.basis,unit=row.unit,
        shares=row.shares,evidence=row.evidence,status=row.status,review_note=row.review_note,
        prepared_by=row.prepared_by.get_username(),reviewed_by=row.reviewed_by.get_username() if row.reviewed_by_id else None)


class SharedCostProposals(FinancialBase):
    @transaction.atomic
    def post(self,request):
        branch=self.scope(request)['branch_id'];role(request,'Financial Manager')
        s=ProposalInput(data=request.data);s.is_valid(raise_exception=True);v=s.validated_data
        Branch.objects.select_for_update().get(pk=branch)
        line=eligible(branch,v['line'])
        weights={str(x['department']):x['weight'] for x in v['shares']}
        if len(weights)!=len(v['shares']):raise ValidationError('Duplicate department.')
        if v['basis']=='percentage' and sum(weights.values())!=100:
            raise ValidationError('Percentages must total exactly 100.')
        if v['basis']=='consumption' and not v['unit']:
            raise ValidationError('Record the actual consumption unit and evidence.')
        depts={str(d.pk):d for d in ReportingDepartment.objects.filter(branch_id=branch,pk__in=weights)}
        if set(depts)!=set(weights):raise ValidationError('All departments must belong to your property.')
        amounts=exact_shares(line.debit,weights)
        shares=[dict(department=k,code=depts[k].code,name=depts[k].name,weight=str(weights[k]),amount=format(amounts[k],'.2f')) for k in sorted(weights)]
        prior=SharedCostAllocation.objects.filter(line=line,status__in=('draft','approved')).first()
        if prior:
            if prior.prepared_by_id==request.user.pk and prior.shares==shares and prior.basis==v['basis'] and prior.unit==v['unit'] and prior.evidence==v['evidence']:
                return output({'id':str(prior.pk),'status':prior.status})
            raise ValidationError('An active allocation proposal already exists.')
        row=SharedCostAllocation.objects.create(line=line,basis=v['basis'],unit=v['unit'],shares=shares,evidence=v['evidence'],prepared_by=request.user)
        record_audit(action='shared_cost_prepared',entity_type='finance.SharedCostAllocation',entity_id=str(row.pk),actor=request.user,metadata={'line':str(line.pk),'basis':row.basis})
        return output({'id':str(row.pk),'status':row.status},201)


class SharedCostDecision(FinancialBase):
    @transaction.atomic
    def post(self,request,allocation_id):
        branch=self.scope(request)['branch_id'];role(request,'General Manager')
        class Input(serializers.Serializer):
            decision=serializers.ChoiceField(choices=('approved','rejected'))
            note=serializers.CharField(min_length=12,max_length=500)
        s=Input(data=request.data);s.is_valid(raise_exception=True);v=s.validated_data
        Branch.objects.select_for_update().get(pk=branch)
        row=SharedCostAllocation.objects.select_for_update().filter(pk=allocation_id,line__journal__branch_id=branch).first()
        if not row or row.prepared_by_id==request.user.pk:raise ValidationError('Independent property review required.')
        if row.status==v['decision'] and row.reviewed_by_id==request.user.pk and row.review_note==v['note']:
            return output({'status':row.status})
        if row.status!='draft':raise ValidationError('Only draft proposals may be reviewed.')
        if v['decision']=='approved':
            line=eligible(branch,row.line_id)
            weights={x['department']:Decimal(x['weight']) for x in row.shares}
            amounts=exact_shares(line.debit,weights)
            depts={str(d.pk):d for d in ReportingDepartment.objects.filter(branch_id=branch,pk__in=weights)}
            if set(depts)!=set(weights) or len(weights)!=len(row.shares) or (row.basis=='percentage' and sum(weights.values())!=100):
                raise ValidationError('Allocation no longer valid.')
            for x in row.shares:
                d=depts[x['department']]
                if x['code']!=d.code or x['name']!=d.name or Decimal(x['amount'])!=amounts[x['department']]:
                    raise ValidationError('Allocation snapshot changed; reject and prepare again.')
            LedgerDepartmentSplit.objects.bulk_create([
                LedgerDepartmentSplit(line=line,department=depts[k],code_snapshot=depts[k].code,
                    name_snapshot=depts[k].name,debit=amount,credit=0,evidence='Shared cost '+str(row.pk))
                for k,amount in amounts.items() if amount>0])
        row.status=v['decision'];row.review_note=v['note'];row.reviewed_by=request.user;row.reviewed_at=timezone.now()
        row.save(update_fields=['status','review_note','reviewed_by','reviewed_at'])
        record_audit(action='shared_cost_'+row.status,entity_type='finance.SharedCostAllocation',entity_id=str(row.pk),actor=request.user,metadata={'line':str(row.line_id)})
        return output({'status':row.status})
