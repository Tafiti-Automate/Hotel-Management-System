"""Approved source-account profiles. No posting, tax policy or payment activation."""
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError, PermissionDenied, NotFound
from rest_framework.response import Response
from apps.departments.models import Branch
from apps.inventory.models import StoreLocation
from apps.materials_control.models import GLAccountMapping
from .ledger_models import LedgerAccount, OperationalAccountMapping
from .financial_reports import FinancialBase

# A slot's classification is a minimum guard, not evidence of tax/accounting policy.
def slot(label,kind,cash=False):
    return dict(label=label,kind=kind,is_cash=cash)
PROFILES={
    'accommodation':dict(label='Accommodation nightly charges',outlet=False,mode='integrated',slots={
        'receivable':slot('Guest receivables','asset'),'revenue':slot('Accommodation revenue','revenue'),'tax':slot('Output tax liability','liability')}),
    'membership_invoice':dict(label='Membership subscription invoices',outlet=False,mode='integrated',slots={
        'receivable':slot('Membership receivables','asset'),'deferred':slot('Deferred membership fees','liability')}),
    **{f'membership_{channel}':dict(label=f'Membership {label} receipts',outlet=False,mode='integrated',slots={'cash':slot('Verified cash equivalent','asset',True)}) for channel,label in [('bank','bank'),('mobile_money','mobile money'),('card','card')]},
    'pos_cash':dict(label='Native POS settlement (per outlet)',outlet=True,mode='deployment_opt_in',slots={
        'cash':slot('Cash till account','asset',True),'revenue':slot('Outlet sales revenue','revenue'),
        'tax':slot('Output tax liability','liability'),'cogs':slot('Cost of sales','expense'),'inventory':slot('Outlet inventory','asset')}),
    'pos_mobile_money':dict(label='POS mobile money clearing',outlet=True,mode='deployment_opt_in',slots={'clearing':slot('Mobile money clearing receivable','asset')}),
    'pos_card':dict(label='POS card clearing',outlet=True,mode='deployment_opt_in',slots={'clearing':slot('Card clearing receivable','asset')}),
    'pos_bank_transfer':dict(label='POS bank transfer clearing',outlet=True,mode='deployment_opt_in',slots={'clearing':slot('Bank transfer clearing receivable','asset')}),
    'guest_deposit':dict(label='Guest advance payments (future mapping)',outlet=False,mode='planning_only',slots={'liability':slot('Guest deposit liability','liability')}),
    'payroll':dict(label='Payroll (future mapping)',outlet=False,mode='planning_only',slots={'expense':slot('Salary expense','expense'),'payable':slot('Salary payable','liability'),'tax':slot('Payroll tax payable','liability'),'pension':slot('Pension payable','liability')}),
    'asset_depreciation':dict(label='Asset depreciation (future mapping)',outlet=False,mode='planning_only',slots={'expense':slot('Depreciation expense','expense'),'accumulated':slot('Accumulated depreciation (contra asset)','asset')}),
}
def validate_set(branch,profile,outlet,accounts):
    meta=PROFILES.get(profile)
    if not meta:raise ValidationError('Unknown accounting profile.')
    if bool(outlet)!=meta['outlet']:raise ValidationError('Select the required property or outlet scope.')
    if outlet and not StoreLocation.objects.filter(pk=outlet,branch_id=branch,is_active=True,is_virtual_transit=False).exists():
        raise PermissionDenied('Select an active physical outlet within your property.')
    slots=meta['slots']
    if set(accounts)!=set(slots) or any(not isinstance(v,str) or not v.strip() for v in accounts.values()):
        raise ValidationError('Select an account for every required mapping slot.')
    if len(set(accounts.values()))!=len(accounts):raise ValidationError('Accounts within a profile must be distinct.')
    for key,rule in slots.items():
        if not LedgerAccount.objects.filter(branch_id=branch,code=accounts[key],kind=rule['kind'],is_cash=rule['is_cash'],is_active=True).exists():
            raise ValidationError(f"{rule['label']}: select an active property account with the required classification.")
    return accounts
def approved_accounts(branch,profile,outlet=None):
    row=OperationalAccountMapping.objects.filter(branch_id=branch,profile=profile,outlet_id=outlet,status='approved').first()
    return validate_set(branch,profile,outlet,row.accounts) if row else None
def resolved_account(branch,profile,slot_name,supplied=''):
    accounts=approved_accounts(branch,profile)
    if accounts:
        expected=accounts[slot_name]
        if supplied and supplied!=expected:raise ValidationError('Account differs from approved operational mapping.')
        return expected
    if not supplied:raise ValidationError('Configure an approved mapping or explicitly select the account.')
    return supplied
def row_data(r):
    return dict(id=str(r.pk),profile=r.profile,outlet=str(r.outlet_id) if r.outlet_id else None,outlet_name=r.outlet.name if r.outlet_id else '',
        accounts=r.accounts,status=r.status,evidence=r.evidence,review_note=r.review_note,prepared_by=r.prepared_by.get_username(),
        reviewed_by=r.reviewed_by.get_username() if r.reviewed_by_id else '',created_at=r.created_at.isoformat())
def require_role(request,role):
    if request.user.is_superuser or not request.user.groups.filter(name=role).exists():raise PermissionDenied('Assigned '+role+' role required.')
def response(data,status=200):
    r=Response(data,status=status);r['Cache-Control']='no-store';return r
class MappingInput(serializers.Serializer):
    profile=serializers.ChoiceField(choices=tuple(PROFILES))
    outlet=serializers.UUIDField(required=False,allow_null=True,default=None)
    accounts=serializers.DictField(child=serializers.CharField(max_length=50))
    evidence=serializers.CharField(min_length=12,max_length=500)
class DecisionInput(serializers.Serializer):
    note=serializers.CharField(min_length=12,max_length=500)
class MappingCentre(FinancialBase):
    def get(self,request):
        if request.user.is_superuser or not request.user.groups.filter(name__in=('Financial Manager','General Manager')).exists():raise PermissionDenied('Finance or management role required.')
        branch=self.scope(request)['branch_id']
        qs=OperationalAccountMapping.objects.filter(branch_id=branch).select_related('outlet','prepared_by','reviewed_by')
        from apps.hospitality.cash_config import deployment_cash_config
        outlets=list(StoreLocation.objects.filter(branch_id=branch,is_active=True,is_virtual_transit=False).order_by('name'))
        statuses=[]
        for outlet in outlets:
            try:
                cfg=deployment_cash_config(outlet.pk)
                statuses.append(dict(id=str(outlet.pk),name=outlet.name,enabled=bool(cfg),opt_in=bool(cfg and cfg.get('use_approved_account_mapping') is True),invalid=False))
            except ValidationError:statuses.append(dict(id=str(outlet.pk),name=outlet.name,enabled=False,opt_in=False,invalid=True))
        legacy=GLAccountMapping.objects.filter(branch_id=branch).select_related('department').order_by('source_type','pk')
        return response(dict(profiles=PROFILES,accounts=list(LedgerAccount.objects.filter(branch_id=branch,is_active=True).order_by('code').values('code','name','kind','is_cash')),
            outlets=statuses,mappings=[row_data(r) for r in qs.filter(status__in=('approved','submitted')).order_by('-created_at')],
            history=[row_data(r) for r in qs.filter(status__in=('superseded','rejected')).order_by('-created_at')[:100]],
            legacy=[dict(source=r.get_source_type_display(),department=r.department.name if r.department_id else '',debit=r.debit_account,credit=r.credit_account,tax=r.tax_account,active=r.is_active) for r in legacy]))
    @transaction.atomic
    def post(self,request):
        require_role(request,'Financial Manager')
        branch=self.scope(request)['branch_id']
        form=MappingInput(data=request.data);form.is_valid(raise_exception=True);v=form.validated_data
        Branch.objects.select_for_update().get(pk=branch)
        validate_set(branch,v['profile'],v['outlet'],v['accounts'])
        if OperationalAccountMapping.objects.filter(branch_id=branch,profile=v['profile'],outlet_id=v['outlet'],status='submitted').exists():raise ValidationError('A submitted revision already awaits review.')
        row=OperationalAccountMapping.objects.create(branch_id=branch,profile=v['profile'],outlet_id=v['outlet'],accounts=v['accounts'],evidence=v['evidence'],prepared_by=request.user)
        return response(row_data(row),201)
class MappingDecision(FinancialBase):
    @transaction.atomic
    def post(self,request,mapping_id,action):
        require_role(request,'General Manager')
        branch=self.scope(request)['branch_id']
        Branch.objects.select_for_update().get(pk=branch)
        row=OperationalAccountMapping.objects.select_for_update().filter(branch_id=branch,pk=mapping_id).first()
        if not row:raise NotFound('Mapping not found in your property.')
        if row.status!='submitted' or row.prepared_by_id==request.user.pk:raise ValidationError('Independent review of submitted mapping required.')
        if action not in ('approve','reject'):raise NotFound('Unknown decision.')
        form=DecisionInput(data=request.data);form.is_valid(raise_exception=True)
        if action=='approve':
            validate_set(branch,row.profile,row.outlet_id,row.accounts)
            # Never change live POS account sets through this screen while a till is open.
            if row.profile in ('pos_cash','pos_mobile_money','pos_card','pos_bank_transfer'):
                from apps.hospitality.models import CashierSession
                if CashierSession.objects.filter(branch_id=branch,outlet_id=row.outlet_id,status='open').exists():
                    raise ValidationError('Close all outlet tills before approving a POS mapping.')
            OperationalAccountMapping.objects.filter(branch_id=branch,profile=row.profile,outlet_id=row.outlet_id,status='approved').update(status='superseded')
        row.status='approved' if action=='approve' else 'rejected'
        row.review_note=form.validated_data['note'];row.reviewed_by=request.user;row.reviewed_at=timezone.now()
        row.save(update_fields=['status','review_note','reviewed_by','reviewed_at'])
        return response(row_data(row))
