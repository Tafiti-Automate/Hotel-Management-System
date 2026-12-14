import pytest
from django.test import override_settings
from rest_framework.exceptions import ValidationError
from apps.finance.ledger_models import LedgerAccount, LedgerJournal, OperationalAccountMapping
from apps.finance.operational_mapping import resolved_account
from apps.hospitality.cash_config import cash_config
from .test_hospitality_api import operational_context

@pytest.mark.django_db
def test_mapping_independent_revision_and_no_journal(operational_context):
    c=operational_context
    fm,finance=c['staff']('Financial Manager','map-finance',c['a'])
    gm,manager=c['staff']('General Manager','map-manager',c['a'])
    other,_=c['staff']('General Manager','map-other',c['b'])
    root='/api/v1/financial-reports/account-mappings/'
    for code,kind in [('ar','asset'),('rooms','revenue'),('rooms2','revenue'),('vat','liability')]:
        LedgerAccount.objects.create(branch=c['a'],code=code,name=code,kind=kind,report_group=code)
    payload=dict(profile='accommodation',accounts={'receivable':'ar','revenue':'rooms','tax':'vat'},evidence='Approved accounting policy reference')
    assert c['bartender'].get(root).status_code==403
    assert gm.post(root,payload,format='json').status_code==403
    wrong=dict(payload,accounts=dict(payload['accounts'],revenue='ar'))
    assert fm.post(root,wrong,format='json').status_code==400
    created=fm.post(root,payload,format='json');assert created.status_code==201,created.data
    url=root+created.data['id']+'/approve/'
    assert fm.post(url,{'note':'Independent review evidence'},format='json').status_code==403
    assert other.post(url,{'note':'Independent review evidence'},format='json').status_code==404
    assert resolved_account(c['a'].pk,'accommodation','revenue','rooms2')=='rooms2'
    assert gm.post(url,{'note':'Independent review evidence'},format='json').status_code==200
    assert resolved_account(c['a'].pk,'accommodation','revenue')=='rooms'
    with pytest.raises(ValidationError):resolved_account(c['a'].pk,'accommodation','revenue','rooms2')
    revision=fm.post(root,dict(payload,accounts=dict(payload['accounts'],revenue='rooms2')),format='json')
    assert revision.status_code==201,revision.data
    assert gm.post(root+revision.data['id']+'/approve/',{'note':'Approved updated account policy'},format='json').status_code==200
    assert resolved_account(c['a'].pk,'accommodation','revenue')=='rooms2'
    assert OperationalAccountMapping.objects.get(pk=created.data['id']).status=='superseded'
    assert not LedgerJournal.objects.exists()

@pytest.mark.django_db
def test_pos_mapping_never_enables_settlement_and_requires_opt_in(operational_context):
    c=operational_context
    fm,_=c['staff']('Financial Manager','map-pos-finance',c['a'])
    gm,_=c['staff']('General Manager','map-pos-manager',c['a'])
    root='/api/v1/financial-reports/account-mappings/'
    accounts={'cash':'cash','revenue':'sales','tax':'vat','cogs':'cost','inventory':'stock'}
    for key,kind in [('cash','asset'),('revenue','revenue'),('tax','liability'),('cogs','expense'),('inventory','asset')]:
        LedgerAccount.objects.create(branch=c['a'],code=accounts[key],name=key,kind=kind,is_cash=key=='cash',report_group=key)
    payload=dict(profile='pos_cash',outlet=str(c['outlet_a'].pk),accounts=accounts,evidence='Approved outlet accounts and reconciliation')
    assert fm.post(root,dict(payload,outlet=str(c['outlet_b'].pk)),format='json').status_code==403
    row=fm.post(root,payload,format='json');assert row.status_code==201,row.data
    config={'enabled':True,'native_only':True,'accounts':{'cash':'old'},'tax_inclusive':True,'recipe_tax_rates':{}}
    with override_settings(POS_CASH_SETTLEMENT_CONFIG={str(c['outlet_a'].pk):dict(config,use_approved_account_mapping=True)}):
        with pytest.raises(ValidationError):cash_config(c['outlet_a'].pk)
    assert gm.post(root+row.data['id']+'/approve/',{'note':'Approved outlet account definitions'},format='json').status_code==200
    with override_settings(POS_CASH_SETTLEMENT_CONFIG=''):
        assert cash_config(c['outlet_a'].pk) is None
    with override_settings(POS_CASH_SETTLEMENT_CONFIG={str(c['outlet_a'].pk):config}):
        assert cash_config(c['outlet_a'].pk)['accounts']=={'cash':'old'}
    with override_settings(POS_CASH_SETTLEMENT_CONFIG={str(c['outlet_a'].pk):dict(config,use_approved_account_mapping=True)}):
        assert cash_config(c['outlet_a'].pk)['accounts']==accounts
        assert cash_config(c['outlet_a'].pk)['tax_inclusive'] is True
