from datetime import timedelta
import pytest
from django.utils import timezone
from apps.finance.asset_calculation import month_end
from apps.finance.ledger_models import LedgerAccount,LedgerJournal,LedgerLine
from apps.materials_control.models import FiscalPeriod
from .test_hospitality_api import operational_context


@pytest.mark.django_db
def test_month_close_requires_current_independent_review(operational_context,monkeypatch):
    c=operational_context
    fin,person=c['staff']('Financial Manager','close-fin',c['a'])
    gm,reviewer=c['staff']('General Manager','close-gm',c['a'])
    remote,_=c['staff']('Financial Manager','close-other',c['b'])
    day=month_end(timezone.localdate().replace(day=1)-timedelta(days=1))
    start=day.replace(day=1);prior=start-timedelta(days=1)
    old=FiscalPeriod.objects.create(branch=c['a'],name='Opening',start_date=prior,end_date=prior,status='closed')
    p=FiscalPeriod.objects.create(branch=c['a'],name='Monthly close',start_date=start,end_date=day,status='open')
    a=LedgerAccount.objects.create(branch=c['a'],code='ASSET',name='Asset',kind='asset',report_group='Test')
    b=LedgerAccount.objects.create(branch=c['a'],code='EQUITY',name='Equity',kind='equity',report_group='Test')
    j=LedgerJournal.objects.create(branch=c['a'],period=old,source_key='opening',business_date=prior,status='posted',is_opening=True,evidence='Verified opening',prepared_by=person.user)
    LedgerLine.objects.create(journal=j,account=a,debit=1000)
    LedgerLine.objects.create(journal=j,account=b,credit=1000)
    # Isolate financial close workflow from the existing inventory checklist,
    # covered by dedicated month-end planning tests.
    monkeypatch.setattr(FiscalPeriod,'pre_close_checklist',lambda self:{'can_close':True,'blockers':[]})
    url='/api/v1/financial-reports/period-close/'+str(p.pk)+'/'
    assert remote.get(url).status_code==404
    assert fin.get(url).data['current']['can_submit']
    from django.core.exceptions import ValidationError,PermissionDenied
    with pytest.raises((ValidationError,PermissionDenied)):
        p.close(person.user,'Attempt old direct close')
    evidence={k:'Signed reconciliation reference '+k for k in ('customer','supplier','inventory','payroll','other')}
    assert fin.post(url,{'evidence':evidence},format='json').status_code==201
    assert fin.post(url+'decision/',{'decision':'approve','note':'Independent close evidence'},format='json').status_code==403
    adjustment=LedgerJournal.objects.create(branch=c['a'],period=p,source_key='adjustment',business_date=day,status='posted',evidence='Late entry',prepared_by=person.user)
    LedgerLine.objects.create(journal=adjustment,account=a,debit=10)
    LedgerLine.objects.create(journal=adjustment,account=b,credit=10)
    assert gm.post(url+'decision/',{'decision':'approve','note':'Independent close evidence'},format='json').status_code==400
    assert gm.post(url+'decision/',{'decision':'reject','note':'Changed ledger evidence'},format='json').status_code==200
    assert fin.post(url,{'evidence':evidence},format='json').status_code==201
    assert gm.post(url+'decision/',{'decision':'approve','note':'Independent updated evidence'},format='json').status_code==200
    p.refresh_from_db()
    assert p.status=='closed' and p.closed_by==reviewer.user
    assert p.financial_reviews.count()==2
