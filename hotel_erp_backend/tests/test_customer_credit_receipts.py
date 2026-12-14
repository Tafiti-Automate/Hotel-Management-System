from datetime import timedelta
import pytest
from django.utils import timezone
from apps.finance.ledger_models import LedgerAccount, LedgerJournal, LedgerLine
from apps.hospitality.models import POSAccountCharge, POSCheck, CashierSession, CustomerCreditReceipt
from apps.materials_control.models import FiscalPeriod
from .test_hospitality_api import operational_context


@pytest.mark.django_db
def test_credit_receipt_reservation_and_independent_post(operational_context):
    c=operational_context
    finance,person=c['staff']('Financial Manager','credit-fin',c['a'])
    gm,reviewer=c['staff']('General Manager','credit-gm',c['a'])
    remote,_=c['staff']('Financial Manager','credit-other',c['b'])
    day=timezone.localdate()
    period=FiscalPeriod.objects.create(branch=c['a'],name='Credit period',start_date=day-timedelta(days=5),end_date=day+timedelta(days=5),status='open')
    def account(code,kind,cash=False):
        return LedgerAccount.objects.create(branch=c['a'],code=code,name=code,kind=kind,report_group='Test',is_cash=cash)
    ar=account('AR','asset');revenue=account('REV','revenue');bank=account('BANK','asset',True)
    LedgerJournal.objects.create(branch=c['a'],period=period,source_key='opening-fixture',business_date=day-timedelta(days=2),status='posted',is_opening=True,evidence='Test opening',prepared_by=person.user)
    j=LedgerJournal.objects.create(branch=c['a'],period=period,source_key='credit-fixture',business_date=day-timedelta(days=1),status='posted',evidence='Test credit',prepared_by=person.user)
    LedgerLine.objects.create(journal=j,account=ar,debit=100000)
    LedgerLine.objects.create(journal=j,account=revenue,credit=100000)
    check=POSCheck.objects.create(branch=c['a'],outlet=c['outlet_a'],reference='CREDIT-CHECK',opened_by=person,status='settled')
    session=CashierSession.objects.create(branch=c['a'],outlet=c['outlet_a'],cashier=person,opened_at=timezone.now(),status='closed')
    charge=POSAccountCharge.objects.create(pos_check=check,session=session,journal=j,method='credit_sale',customer=c['guest'],reference='CREDIT-001',fingerprint='x'*64,business_date=j.business_date,gross=100000,net=100000,tax=0,cogs=0)
    url='/api/v1/financial-reports/customer-credit-receipts/'
    payload=dict(charge=str(charge.pk),amount='60000',bank_account='BANK',reference='Bank-Credit-001',evidence='Verified bank statement evidence',verified=True)
    assert remote.post(url,payload,format='json').status_code==400
    assert gm.post(url,payload,format='json').status_code==403
    assert finance.post(url,dict(payload,verified=False),format='json').status_code==400
    r=finance.post(url,payload,format='json')
    assert r.status_code==201,r.data
    assert r.data['status']=='draft'
    assert finance.post(url,dict(payload,amount='10000'),format='json').status_code==400
    assert finance.post(url,dict(payload,amount='50000',reference='BANK-CREDIT-002'),format='json').status_code==400
    report='/api/v1/financial-reports/customer-receivables/'
    assert finance.get(report,{'as_of':day.isoformat()}).data['customer_receivables'][0]['balance']=='100000.00'
    from apps.finance.ledger_service import approve_journal,post_journal
    approve_journal(actor=reviewer.user,branch_id=c['a'].pk,journal_id=r.data['journal'])
    post_journal(actor=person.user,branch_id=c['a'].pk,journal_id=r.data['journal'])
    out=finance.get(report,{'as_of':day.isoformat()}).data
    assert out['customer_receivables'][0]['balance']=='40000.00'
    assert out['ar_summary'][0]['difference']=='0.00'
    assert CustomerCreditReceipt.objects.count()==1
