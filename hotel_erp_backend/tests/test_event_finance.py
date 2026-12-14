from datetime import timedelta
import pytest
from django.utils import timezone
from apps.finance.ledger_models import LedgerAccount,LedgerJournal,LedgerLine
from apps.finance.ledger_service import approve_journal,post_journal
from apps.hospitality.models import FacilityBooking,HotelFacility,POSAccountCharge,POSCheck,CashierSession,POSSettlementAuthorization
from apps.materials_control.models import FiscalPeriod
from .test_hospitality_api import operational_context


@pytest.mark.django_db
def test_event_advance_and_application_do_not_duplicate_revenue(operational_context):
    c=operational_context
    fin,person=c['staff']('Financial Manager','ev-fin',c['a'])
    gm,reviewer=c['staff']('General Manager','ev-gm',c['a'])
    remote,_=c['staff']('Financial Manager','ev-remote',c['b'])
    day=timezone.localdate();now=timezone.now()
    period=FiscalPeriod.objects.create(branch=c['a'],name='Event finance',start_date=day-timedelta(days=2),end_date=day+timedelta(days=2),status='open')
    def account(code,kind,cash=False):
        return LedgerAccount.objects.create(branch=c['a'],code=code,name=code,kind=kind,report_group='Test',is_cash=cash)
    ar=account('AR','asset');rev=account('REV','revenue');bank=account('BANK','asset',True);liab=account('ADV','liability')
    LedgerJournal.objects.create(branch=c['a'],period=period,source_key='opening-fixture',business_date=day-timedelta(days=1),status='posted',is_opening=True,evidence='Opening fixture',prepared_by=person.user)
    facility=HotelFacility.objects.create(branch=c['a'],name='Banquet',kind='banquet',capacity=50,created_by=person.user)
    auth=POSSettlementAuthorization.objects.create(branch=c['a'],outlet=c['outlet_a'],method='event_charge',label='Event credit',customer=c['guest'],
        account=ar,limit=100000,starts_on=day,ends_on=day,evidence='Approved event credit',status='approved',prepared_by=person.user,approved_by=reviewer.user)
    b=FacilityBooking.objects.create(branch=c['a'],created_by=person.user,status='reserved',facility=facility,title='Event',contact_reference='EV-001',
        start_at=now,end_at=now+timedelta(hours=1),attendees=20,quote=100000,customer=c['guest'],event_authorization=auth)
    url='/api/v1/financial-reports/event-finance/'+str(b.pk)+'/'
    def post(r):
        assert r.status_code==201,r.data
        approve_journal(actor=reviewer.user,branch_id=c['a'].pk,journal_id=r.data['journal'])
        post_journal(actor=person.user,branch_id=c['a'].pk,journal_id=r.data['journal'])
    payload=dict(action='advance',amount='60000',reference='EVBANK1',bank='BANK',liability='ADV',verified=True,evidence='Approved quote and bank statement')
    assert remote.get(url).status_code==404
    assert gm.post(url,payload,format='json').status_code==403
    r=fin.post(url,payload,format='json');post(r)
    assert fin.post(url,dict(payload,amount='1000'),format='json').status_code==400
    assert fin.post(url,dict(payload,amount='50000',reference='EVBANK2'),format='json').status_code==400
    j=LedgerJournal.objects.create(branch=c['a'],period=period,source_key='event-charge-fixture',business_date=day,status='posted',evidence='Original event sale',prepared_by=person.user)
    LedgerLine.objects.create(journal=j,account=ar,debit=100000);LedgerLine.objects.create(journal=j,account=rev,credit=100000)
    check=POSCheck.objects.create(branch=c['a'],outlet=c['outlet_a'],reference='EVENT-CHECK',opened_by=person,status='settled')
    session=CashierSession.objects.create(branch=c['a'],outlet=c['outlet_a'],cashier=person,opened_at=now,status='closed')
    charge=POSAccountCharge.objects.create(pos_check=check,session=session,journal=j,method='event_charge',customer=c['guest'],authorization=auth,
        reference='EV-CHARGE',fingerprint='x'*64,business_date=day,gross=100000,net=100000,tax=0,cogs=0)
    v=dict(action='apply',amount='60000',advance=r.data['id'],charge=str(charge.pk),evidence='Approved event advance application')
    application=fin.post(url,v,format='json')
    assert application.status_code==201,application.data
    assert fin.post(url,dict(v,amount='1'),format='json').status_code==400
    assert fin.get(url).data['summary']['outstanding']=='100000.00'
    post(application)
    report=fin.get(url).data['summary']
    assert report['outstanding']=='40000.00' and report['unapplied_advance']=='0.00'
    receivables=fin.get('/api/v1/financial-reports/customer-receivables/',{'as_of':day.isoformat()}).data
    assert receivables['customer_receivables'][0]['balance']=='40000.00'
    assert receivables['ar_summary'][0]['difference']=='0.00'
    assert LedgerLine.objects.filter(account=rev).count()==1
