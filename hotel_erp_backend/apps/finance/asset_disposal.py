"""Month-end asset disposal with original posted carrying value and independent GL review."""
import uuid
from datetime import timedelta
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from apps.departments.models import Branch
from apps.hospitality.models import MaintenanceWorkOrder
from .asset_models import FixedAsset, AssetDisposal
from .asset_calculation import ZERO, month_end, next_month_end, monthly_charge
from .asset_service import asset_report
from .ledger_models import LedgerAccount, LedgerJournal, LedgerLine
from .ledger_service import _scope, prepare_journal
from .financial_reports import FinancialBase, checked
from .customer_receipts import authorized
from .receivables import money

PREFIX='asset-disposal:'


class Input(serializers.Serializer):
    asset=serializers.UUIDField()
    method=serializers.ChoiceField(choices=('write_off','sale'))
    disposal_date=serializers.DateField()
    receipt_journal=serializers.UUIDField(required=False,allow_null=True,default=None)
    clearing_account=serializers.CharField(max_length=50,allow_blank=True,required=False,default='')
    result_account=serializers.CharField(max_length=50,allow_blank=True,required=False,default='')
    evidence=serializers.CharField(min_length=12,max_length=500)
    confirmed=serializers.BooleanField()


def carrying(asset,day):
    if day!=month_end(day) or day>timezone.localdate() or day<=asset.opening_date:
        raise ValidationError('Use an actual completed month end after acquisition/opening.')
    if asset.acquisition_journal_id and (asset.acquisition_journal.status!='posted' or asset.acquisition_journal.business_date>day):
        raise ValidationError('Posted acquisition required.')
    if MaintenanceWorkOrder.objects.filter(asset=asset,status__in=('reported','assigned','in_progress','awaiting_verification')).exists():
        raise ValidationError('Resolve active maintenance orders before disposal.')
    prior=list(asset.depreciations.select_related('journal').order_by('period_end'))
    accumulated=asset.opening_depreciation
    last=month_end(asset.opening_date)
    for dep in prior:
        if dep.journal.status!='posted' or dep.period_end>day or dep.period_end!=next_month_end(last) or dep.journal.branch_id!=asset.branch_id or dep.journal.business_date!=dep.period_end:
            raise ValidationError('Resolve pending, future or nonsequential depreciation before disposal.')
        expected=monthly_charge(asset.cost,accumulated,asset.residual_value,asset.annual_rate)
        if expected!=dep.amount or dep.journal.lines.count()!=2 or set(dep.journal.lines.values_list('account_id','debit','credit'))!={(asset.expense_account_id,expected,ZERO),(asset.accumulated_account_id,ZERO,expected)}:
            raise ValidationError('Depreciation journal does not match registered policy.')
        accumulated+=dep.amount
        last=dep.period_end
    if last<day and monthly_charge(asset.cost,accumulated,asset.residual_value,asset.annual_rate)>0:
        raise ValidationError('Post all required depreciation through the disposal month.')
    return accumulated


def validate_register(actor,asset,day):
    opening=LedgerJournal.objects.filter(branch_id=asset.branch_id,is_opening=True,status='posted').first()
    if not opening or day<=opening.business_date:
        raise ValidationError('Verified opening balance required.')
    report=asset_report(actor=actor,branch_id=asset.branch_id,start=opening.business_date+timedelta(days=1),end=day)
    if any(r['difference'] not in ('0','0.00','-0.00') for r in report['asset_reconciliation']):
        raise ValidationError('Reconcile the fixed asset register to mapped GL accounts before disposal.')


def available_credit(account,day,exclude=None):
    lines=LedgerLine.objects.filter(account=account,journal__branch_id=account.branch_id)
    if exclude:lines=lines.exclude(journal_id=exclude)
    p=lines.filter(journal__status='posted',journal__business_date__lte=day).aggregate(d=Sum('debit'),c=Sum('credit'))
    pending=lines.exclude(journal__status='posted').aggregate(d=Sum('debit'))['d'] or ZERO
    return (p['c'] or ZERO)-(p['d'] or ZERO)-pending


def receipt_proceeds(receipt,clearing,branch,day,exclude=None,receipt_exclude=None):
    if not receipt or not clearing or clearing.branch_id!=branch or clearing.kind!='liability' or clearing.is_cash or not clearing.is_active:
        raise ValidationError('Select a dedicated active disposal-clearing liability.')
    if receipt.branch_id!=branch or receipt.status!='posted' or receipt.is_opening or receipt.business_date>day or receipt.cash_activity!='investing':
        raise ValidationError('Posted investing bank receipt by disposal date required.')
    # Receipt must have been separately prepared using the approved manual journal workflow.
    if receipt.source_key.startswith(('native-pos-','pms-','member-','customer-credit-','asset-')):
        raise ValidationError('Use a dedicated verified asset sale receipt, not another operational payment.')
    q=AssetDisposal.objects.filter(receipt_journal=receipt)
    if receipt_exclude:q=q.exclude(pk=receipt_exclude)
    if q.exists():raise ValidationError('Sale receipt already allocated.')
    lines=list(receipt.lines.select_related('account'))
    credits=[l for l in lines if l.account_id==clearing.pk and l.credit>0 and l.debit==0]
    bank=[l for l in lines if l.account.branch_id==branch and l.account.is_cash and l.account.kind=='asset' and l.debit>0 and l.credit==0]
    if len(lines)!=2 or len(credits)!=1 or len(bank)!=1 or credits[0].credit!=bank[0].debit:
        raise ValidationError('Receipt must contain only the bank debit and equal disposal-clearing credit.')
    proceeds=credits[0].credit
    if proceeds>available_credit(clearing,day,exclude):raise ValidationError('Insufficient unapplied disposal-clearing balance.')
    return proceeds


def disposal_lines(asset,accumulated,proceeds,clearing,result):
    gain=proceeds-(asset.cost-accumulated)
    if gain:
        kind='revenue' if gain>0 else 'expense'
        if not result or result.branch_id!=asset.branch_id or result.kind!=kind or result.is_cash or not result.is_active or result.pk==asset.expense_account_id:
            raise ValidationError('Choose a separate active disposal gain or loss account of the correct classification.')
    elif result:
        raise ValidationError('No gain/loss account is needed when result is zero.')
    rows=[(asset.cost_account,ZERO,asset.cost)]
    if accumulated:rows.append((asset.accumulated_account,accumulated,ZERO))
    if proceeds:rows.append((clearing,proceeds,ZERO))
    if gain>0:rows.append((result,ZERO,gain))
    elif gain<0:rows.append((result,-gain,ZERO))
    if len({a.pk for a,_,_ in rows})!=len(rows) or any(a.branch_id!=asset.branch_id or not a.is_active for a,_,_ in rows):
        raise ValidationError('Disposal accounts must be distinct, active and property scoped.')
    return rows


@transaction.atomic
def prepare(actor,branch_id,**v):
    authorized(actor,True)
    _scope(actor,branch_id,('Financial Manager',))
    Branch.objects.select_for_update().get(pk=branch_id)
    asset=FixedAsset.objects.select_for_update().filter(pk=v['asset'],branch_id=branch_id).first()
    if not asset or not v['confirmed'] or AssetDisposal.objects.filter(asset=asset).exists():
        raise ValidationError('Active asset, unique disposal and confirmed evidence required.')
    day=v['disposal_date']
    accumulated=carrying(asset,day)
    validate_register(actor,asset,day)
    receipt=clearing=None
    proceeds=ZERO
    if v['method']=='sale':
        receipt=LedgerJournal.objects.filter(branch_id=branch_id,pk=v['receipt_journal']).first()
        clearing=LedgerAccount.objects.filter(branch_id=branch_id,code=v['clearing_account']).first()
        proceeds=receipt_proceeds(receipt,clearing,branch_id,day)
    elif v['receipt_journal'] or v['clearing_account']:
        raise ValidationError('Write-off must not contain a sale receipt.')
    result=LedgerAccount.objects.filter(branch_id=branch_id,code=v['result_account']).first() if v['result_account'] else None
    if v['result_account'] and not result:raise ValidationError('Unknown result account.')
    rows=disposal_lines(asset,accumulated,proceeds,clearing,result)
    key=uuid.uuid4()
    journal=prepare_journal(actor=actor,branch_id=branch_id,source_key=PREFIX+str(key),business_date=day,
        evidence='Disposal '+asset.tag+' · '+v['evidence'],lines=[(a.code,d,c) for a,d,c in rows])
    return AssetDisposal.objects.create(id=key,asset=asset,journal=journal,method=v['method'],disposal_date=day,
        cost=asset.cost,accumulated=accumulated,proceeds=proceeds,receipt_journal=receipt,clearing_account=clearing,
        result_account=result,evidence=v['evidence'])


def validate_disposal_post(journal):
    row=AssetDisposal.objects.filter(journal=journal,asset__branch_id=journal.branch_id).select_related('asset','receipt_journal','clearing_account','result_account').first()
    if not row or journal.source_key!=PREFIX+str(row.pk) or journal.business_date!=row.disposal_date or journal.cash_activity or journal.is_opening:
        raise ValidationError('Invalid disposal journal linkage.')
    asset=row.asset
    accumulated=carrying(asset,row.disposal_date)
    validate_register(journal.prepared_by,asset,row.disposal_date)
    proceeds=receipt_proceeds(row.receipt_journal,row.clearing_account,journal.branch_id,row.disposal_date,exclude=journal.pk,receipt_exclude=row.pk) if row.method=='sale' else ZERO
    if (row.cost,row.accumulated,row.proceeds)!=(asset.cost,accumulated,proceeds):
        raise ValidationError('Disposal carrying value or receipt changed.')
    rows=disposal_lines(asset,accumulated,proceeds,row.clearing_account,row.result_account)
    if journal.lines.count()!=len(rows) or set(journal.lines.values_list('account_id','debit','credit'))!={(a.pk,d,c) for a,d,c in rows}:
        raise ValidationError('Disposal journal lines do not match source.')


def output(r):
    return dict(id=str(r.pk),journal=str(r.journal_id),tag=r.asset.tag,name=r.asset.name,method=r.method,
        disposal_date=r.disposal_date.isoformat(),cost=money(r.cost),accumulated=money(r.accumulated),
        net_book_value=money(r.cost-r.accumulated),proceeds=money(r.proceeds),gain_loss=money(r.proceeds-r.cost+r.accumulated),
        status=r.journal.status,evidence=r.evidence)


class AssetDisposals(FinancialBase):
    def get(self,request):
        scope=self.scope(request);authorized(request.user);branch=scope['branch_id']
        assets=FixedAsset.objects.filter(branch_id=branch,disposal__isnull=True).filter(Q(acquisition_journal__isnull=True)|Q(acquisition_journal__status='posted'))
        receipts=LedgerJournal.objects.filter(branch_id=branch,status='posted',is_opening=False,cash_activity='investing',asset_sale_receipt__isnull=True)
        result=Response(dict(asset_disposals=[output(r) for r in AssetDisposal.objects.filter(asset__branch_id=branch).select_related('asset','journal').order_by('-disposal_date','pk')[:500]],
            disposal_assets=[dict(id=str(a.pk),tag=a.tag,name=a.name) for a in assets.order_by('tag')[:500]],
            disposal_accounts=list(LedgerAccount.objects.filter(branch_id=branch,is_active=True,is_cash=False,kind__in=('liability','revenue','expense')).order_by('code').values('code','name','kind')),
            disposal_receipts=[dict(id=str(j.pk),source_key=j.source_key,business_date=j.business_date.isoformat()) for j in receipts.order_by('-business_date','pk')[:500]]))
        result['Cache-Control']='no-store';return result
    def post(self,request):
        scope=self.scope(request);form=Input(data=request.data);form.is_valid(raise_exception=True)
        return Response(output(checked(prepare,**scope,**form.validated_data)),status=201)
