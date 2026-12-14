from datetime import timedelta
import pytest
from django.utils import timezone
from apps.finance.asset_calculation import month_end
from apps.finance.asset_models import FixedAsset,AssetDisposal
from apps.finance.ledger_models import LedgerAccount,LedgerJournal,LedgerLine
from apps.finance.ledger_service import approve_journal,post_journal
from apps.materials_control.models import FiscalPeriod
from .test_hospitality_api import operational_context


@pytest.mark.django_db
def test_asset_disposal_derecognition_and_historical_register(operational_context):
    c=operational_context
    finance,person=c['staff']('Financial Manager','dispose-fin',c['a'])
    gm,reviewer=c['staff']('General Manager','dispose-gm',c['a'])
    remote,_=c['staff']('Financial Manager','dispose-remote',c['b'])
    day=month_end(timezone.localdate().replace(day=1)-timedelta(days=1))
    opening=day.replace(day=1)-timedelta(days=1)
    period=FiscalPeriod.objects.create(branch=c['a'],name='Disposal period',start_date=opening,end_date=day,status='open')
    def account(code,kind):
        return LedgerAccount.objects.create(branch=c['a'],code=code,name=code,kind=kind,report_group='Test')
    cost=account('COST','asset');acc=account('ACC','asset');dep=account('DEP','expense');loss=account('LOSS','expense');eq=account('EQ','equity')
    j=LedgerJournal.objects.create(branch=c['a'],period=period,source_key='asset-opening-fixture',business_date=opening,status='posted',is_opening=True,evidence='Opening asset evidence',prepared_by=person.user)
    LedgerLine.objects.create(journal=j,account=cost,debit=100000)
    LedgerLine.objects.create(journal=j,account=acc,credit=20000)
    LedgerLine.objects.create(journal=j,account=eq,credit=80000)
    asset=FixedAsset.objects.create(branch=c['a'],tag='ASSET-DISP',name='Retired equipment',category='others',
        opening_date=opening,cost=100000,opening_depreciation=20000,residual_value=80000,annual_rate=0,
        cost_account=cost,accumulated_account=acc,expense_account=dep,evidence='Asset opening record',created_by=person.user)
    url='/api/v1/financial-reports/asset-disposals/'
    payload=dict(asset=str(asset.pk),method='write_off',disposal_date=day.isoformat(),result_account='LOSS',evidence='Approved non-taxable physical disposal',confirmed=True)
    assert remote.post(url,payload,format='json').status_code==400
    assert gm.post(url,payload,format='json').status_code==403
    assert finance.post(url,dict(payload,confirmed=False),format='json').status_code==400
    r=finance.post(url,payload,format='json')
    assert r.status_code==201,r.data
    assert r.data['gain_loss']=='-80000.00' and r.data['status']=='draft'
    assert finance.post(url,payload,format='json').status_code==400
    report='/api/v1/financial-reports/assets/'
    dates=dict(start=(opening+timedelta(days=1)).isoformat(),end=day.isoformat())
    assert finance.get(report,dates).data['asset_register'][0]['net_book_value']=='80000.00'
    approve_journal(actor=reviewer.user,branch_id=c['a'].pk,journal_id=r.data['journal'])
    post_journal(actor=person.user,branch_id=c['a'].pk,journal_id=r.data['journal'])
    out=finance.get(report,dates).data
    assert out['asset_register'][0]['lifecycle_status']=='disposed'
    assert out['asset_register'][0]['net_book_value']=='0.00'
    assert out['asset_register'][0]['cost_removed_in_period']=='100000.00'
    assert all(float(a['difference'])==0 for a in out['asset_reconciliation'])
    earlier=finance.get(report,dict(dates,end=(day-timedelta(days=1)).isoformat())).data
    assert earlier['asset_register'][0]['net_book_value']=='80000.00'
    assert AssetDisposal.objects.count()==1
