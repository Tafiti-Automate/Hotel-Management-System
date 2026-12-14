from datetime import timedelta
from decimal import Decimal
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from apps.finance.ledger_models import LedgerAccount,LedgerJournal,LedgerLine
from apps.materials_control.models import FiscalPeriod
from .test_hospitality_api import operational_context


@pytest.mark.django_db
def test_bank_statement_matches_and_independent_confirmation(operational_context):
    c=operational_context
    finance,person=c['staff']('Financial Manager','bank-fin',c['a'])
    gm,_=c['staff']('General Manager','bank-gm',c['a'])
    remote,_=c['staff']('Financial Manager','bank-remote',c['b'])
    day=timezone.localdate()
    period=FiscalPeriod.objects.create(branch=c['a'],name='Bank period',start_date=day-timedelta(days=5),end_date=day,status='open')
    bank=LedgerAccount.objects.create(branch=c['a'],code='BANK',name='Bank',kind='asset',report_group='Cash',is_cash=True)
    other=LedgerAccount.objects.create(branch=c['a'],code='EQ',name='Equity',kind='equity',report_group='Equity')
    def journal(key,date,amount,opening=False):
        j=LedgerJournal.objects.create(branch=c['a'],period=period,source_key=key,business_date=date,
            status='posted',is_opening=opening,evidence='Test bank evidence',prepared_by=person.user)
        l=LedgerLine.objects.create(journal=j,account=bank,debit=max(amount,0),credit=max(-amount,0))
        LedgerLine.objects.create(journal=j,account=other,debit=max(-amount,0),credit=max(amount,0))
        return l
    journal('opening',day-timedelta(days=2),1000,True)
    deposit=journal('deposit',day-timedelta(days=1),200)
    journal('outstanding-cheque',day,-50)
    url='/api/v1/financial-reports/bank-statements/'
    raw=f'date,reference,description,amount\n{day.isoformat()},BANK-001,Deposit,200\n'.encode()
    def upload(closing):
        return finance.post(url,dict(account='BANK',start=(day-timedelta(days=1)).isoformat(),end=day.isoformat(),opening='1000',closing=closing,
            evidence='Actual statement reference',file=SimpleUploadedFile('bank.csv',raw,content_type='text/csv')),format='multipart')
    assert upload('1100').status_code==400
    r=upload('1200');assert r.status_code==201,r.data
    key=r.data['id'];detail=url+key+'/'
    assert remote.get(detail).status_code==404
    line=finance.get(detail).data['lines'][0]['id']
    action=detail+'action/'
    assert gm.post(action,dict(action='confirm',note='Independent statement review'),format='json').status_code==400
    assert finance.post(action,dict(action='match',line=line,ledger_line=str(deposit.pk),note='Matched original bank reference'),format='json').status_code==200
    assert finance.post(action,dict(action='confirm',note='Independent statement review'),format='json').status_code==403
    assert gm.post(action,dict(action='confirm',note='Confirmed statement and outstanding cheque'),format='json').status_code==200
    result=finance.get(detail).data
    assert result['summary']['difference']=='0.00'
    assert result['summary']['outstanding_gl']=='-50.00'
    assert result['batch']['status']=='confirmed'
    assert finance.post(action,dict(action='unmatch',line=line,note='Attempt to edit confirmed match'),format='json').status_code==400
    journal('late-post',day,10)
    assert finance.get(detail).data['stale'] is True
    assert LedgerJournal.objects.count()==4
