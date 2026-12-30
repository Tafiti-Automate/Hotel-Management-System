from datetime import timedelta
from decimal import Decimal
import pytest
from django.utils import timezone
from apps.hospitality.models import Reservation, GuestFolio, AccommodationNight, FolioSettlement, GuestCheckout, CashierSession, ReservationDeposit
from apps.finance.models import CashFlow,PaymentMethod
from apps.finance.ledger_models import LedgerLine
from uuid import uuid4
from apps.finance.ledger_models import LedgerAccount, LedgerJournal
from apps.finance.ledger_service import approve_journal, post_journal
from apps.materials_control.models import FiscalPeriod
from .test_hospitality_api import operational_context

@pytest.mark.django_db
@pytest.mark.parametrize('mapped',[False,True])
def test_agreed_rate_nightly_charges_and_posted_folio(operational_context,mapped):
    c=operational_context
    fm,finance=c['staff']('Financial Manager','pms-finance',c['a'])
    gm,manager=c['staff']('General Manager','pms-manager',c['a'])
    today=timezone.localdate();arrival=today-timedelta(days=2);departure=today
    r=Reservation.objects.create(branch=c['a'],customer=c['guest'],room=c['room_a'],
        reference='PMS-BILL-TEST',arrival_date=arrival,departure_date=departure,status='checked_in',
        checked_in_at=timezone.now()-timedelta(days=2),checked_in_by=c['front_person'])
    c['room_a'].status='occupied';c['room_a'].save(update_fields=['status'])
    folio=GuestFolio.objects.create(branch=c['a'],reservation=r,opened_by=c['front_person'])
    period=FiscalPeriod.objects.create(branch=c['a'],name='PMS test period',start_date=today-timedelta(days=5),end_date=today+timedelta(days=5))
    LedgerJournal.objects.create(branch=c['a'],period=period,source_key='opening-pms',business_date=today-timedelta(days=4),evidence='Test opening',is_opening=True,status='posted',prepared_by=finance.user)
    for code,kind in [('ar','asset'),('room','revenue'),('tax','liability')]:
        LedgerAccount.objects.create(branch=c['a'],code=code,name=code,kind=kind,report_group=code)
    root='/api/v1/hospitality-accommodation-billing/'
    def send(actor,**data):return actor.post(root,data,format='json')
    rate=dict(action='rate',room_type=str(c['rt_a'].pk),name='Corporate',gross='118000',tax_rate='18',valid_from=arrival.isoformat(),valid_to=departure.isoformat())
    assert send(c['front'],**rate).status_code==403
    assert send(fm,**dict(rate,room_type=str(c['rt_b'].pk))).status_code==404
    plan=send(fm,**rate);assert plan.status_code==201,plan.data
    agree=dict(action='agree',reservation=str(r.pk),plan=plan.data['id'],evidence='Confirmed corporate room contract')
    assert send(fm,**agree).status_code==201
    assert send(fm,**agree).status_code==400
    assert c['other'].get(root).data['folios']==[]
    night=dict(action='night',folio=str(folio.pk),through=(today-timedelta(days=1)).isoformat(),receivable='ar',revenue='room',tax_account='tax')
    if mapped:
        endpoint='/api/v1/financial-reports/account-mappings/'
        proposed=fm.post(endpoint,dict(profile='accommodation',accounts={'receivable':'ar','revenue':'room','tax':'tax'},evidence='Approved lodging accounting policy'),format='json')
        assert proposed.status_code==201,proposed.data
        approved=gm.post(endpoint+proposed.data['id']+'/approve/',{'note':'Independent lodging account review'},format='json')
        assert approved.status_code==200,approved.data
        assert send(fm,**dict(night,revenue='different')).status_code==400
        for field in ('receivable','revenue','tax_account'):night.pop(field)
    assert send(fm,**dict(night,through=today.isoformat())).status_code==400
    result=send(fm,**night);assert result.status_code==201,result.data
    assert result.data['created']==2
    assert send(fm,**night).data['created']==0
    rows=list(AccommodationNight.objects.filter(folio=folio).order_by('night'))
    assert len(rows)==2 and rows[0].gross==Decimal('118000') and rows[0].net==Decimal('100000') and rows[0].tax==Decimal('18000')
    summary=c['front'].get(root).data['folios'][0]
    assert Decimal(summary['posted_balance'])==0 and Decimal(summary['pending_charges'])==236000
    centre='/api/v1/hospitality-folio-centre/'
    detail=centre+str(folio.pk)+'/'
    pending=c['front'].get(detail)
    assert pending.status_code==200,pending.data
    assert pending['Cache-Control']=='no-store'
    assert Decimal(pending.data['totals']['gross'])==0
    assert Decimal(pending.data['totals']['pending_charges'])==236000
    assert len(pending.data['charges'])==2
    assert c['other'].get(detail).status_code==404
    assert c['bartender'].get(centre).status_code==403
    assert c['front'].post(detail,{},format='json').status_code==405
    for n in rows:
        approve_journal(actor=manager.user,branch_id=c['a'].pk,journal_id=n.journal_id)
        post_journal(actor=finance.user,branch_id=c['a'].pk,journal_id=n.journal_id)
    summary=fm.get(root).data['folios'][0]
    assert Decimal(summary['posted_balance'])==236000 and Decimal(summary['pending_charges'])==0
    assert summary['missing_nights']==0
    statement=fm.get(detail)
    assert statement.status_code==200,statement.data
    assert statement.data['can_print'],statement.data['warnings']
    assert Decimal(statement.data['totals']['net'])==200000
    assert Decimal(statement.data['totals']['tax'])==36000
    assert Decimal(statement.data['totals']['balance'])==236000
    assert all(row['status']=='posted' for row in statement.data['charges'])
    register=fm.get(centre,{'search':r.reference,'status':'open'})
    assert register.status_code==200,register.data
    assert register.data['count']==1 and register.data['results'][0]['id']==str(folio.pk)
    assert c['other'].get(centre).data['count']==0
    assert c['bartender'].get(root).status_code==403

    bank=LedgerAccount.objects.create(branch=c['a'],code='bank',name='Bank',kind='asset',is_cash=True,report_group='Bank')
    adv=LedgerAccount.objects.create(branch=c['a'],code='adv',name='Guest advance',kind='liability',report_group='Deposits')
    session=CashierSession.objects.create(branch=c['a'],outlet=c['outlet_a'],cashier=c['bar_person'],opened_at=timezone.now())
    method=PaymentMethod.objects.create(name='PMS test cash')
    deposit_journal=LedgerJournal.objects.create(branch=c['a'],period=period,source_key='pms-test-advance',business_date=today,evidence='Test verified advance',status='posted',prepared_by=finance.user)
    LedgerLine.objects.create(journal=deposit_journal,account=bank,debit=Decimal('18000'))
    LedgerLine.objects.create(journal=deposit_journal,account=adv,credit=Decimal('18000'))
    flow=CashFlow.objects.create(store=c['outlet_a'],amount=18000,transaction_type='inflow',payment_method=method,reference='PMS-ADV',note='Fixture',created_by=finance.user)
    deposit=ReservationDeposit.objects.create(session=session,journal=deposit_journal,cashflow=flow,liability_account=adv,request_id=uuid4(),reference='PMS-ADV',amount=18000,note='Fixture advance',business_date=today,reservation=r)
    close=dict(action='checkout',folio=str(folio.pk),note='Guest departure confirmed')
    assert send(c['front'],**close).status_code==400
    assert send(c['other'],**close).status_code==400
    assert send(fm,**close).status_code==403
    def posting(payload):
        result=send(fm,**payload);assert result.status_code==201,result.data
        s=FolioSettlement.objects.get(pk=result.data['id'])
        assert send(c['front'],**close).status_code==400
        approve_journal(actor=manager.user,branch_id=c['a'].pk,journal_id=s.journal_id)
        post_journal(actor=finance.user,branch_id=c['a'].pk,journal_id=s.journal_id)
        return s
    apply=dict(action='settle',folio=str(folio.pk),target=str(rows[0].pk),target_kind='night',amount='18000',deposit=str(deposit.pk),evidence='Apply verified reservation advance')
    assert send(fm,**dict(apply,amount='18001')).status_code==400
    posting(apply)
    assert send(fm,**apply).status_code==400
    assert Decimal(fm.get(root).data['folios'][0]['unapplied_deposits'])==0
    bankpay=dict(action='settle',folio=str(folio.pk),target=str(rows[0].pk),target_kind='night',amount='100000',reference='BANK-001',bank_account='bank',verified=True,evidence='Verified bank statement entry')
    assert send(fm,**dict(bankpay,verified=False)).status_code==400
    posting(bankpay)
    assert send(fm,**dict(bankpay,target=str(rows[1].pk))).status_code==400
    posting(dict(bankpay,target=str(rows[1].pk),amount='118000',reference='BANK-002'))
    assert Decimal(fm.get(root).data['folios'][0]['posted_balance'])==0
    result=send(c['front'],**close);assert result.status_code==201,result.data
    assert send(c['front'],**close).data['id']==result.data['id']
    r.refresh_from_db();folio.refresh_from_db();c['room_a'].refresh_from_db()
    assert r.status=='checked_out' and folio.status=='closed'
    assert c['room_a'].status=='vacant' and c['room_a'].housekeeping_status=='dirty'
    from apps.hospitality.models import HousekeepingTask
    assert HousekeepingTask.objects.filter(room=c['room_a'],kind='turnover',status='unassigned').count()==1
    assert GuestCheckout.objects.filter(folio=folio).count()==1
    assert send(c['front'],**dict(close,note='Different confirmation note')).status_code==400
    assert send(fm,**dict(bankpay,reference='BANK-AFTER-CLOSE')).status_code==400
    assert len(fm.get(root).data['departures'])==1
    final=c['front'].get(detail)
    assert final.status_code==200,final.data
    assert final.data['can_print'],final.data['warnings']
    assert final.data['folio']['status']=='closed'
    assert final.data['folio']['checked_out_at']
    assert Decimal(final.data['totals']['balance'])==0
    assert Decimal(final.data['totals']['payments'])==218000
    assert Decimal(final.data['totals']['applied'])==18000
    assert Decimal(final.data['totals']['deposits'])==18000
    assert len(final.data['payments'])==3
    assert fm.get(centre,{'status':'closed'}).data['count']==1
    assert fm.get(centre,{'status':'open'}).data['count']==0
    till_endpoint='/api/v1/hospitality-cashier-control/'
    assert c['front'].get(till_endpoint).status_code==403
    assert c['bartender'].get(till_endpoint).status_code==403
    assert gm.get(till_endpoint).data['count']==1
    till=fm.get(till_endpoint).data['results'][0]
    assert till['id']==str(session.pk)
    assert Decimal(till['cash_deposits'])==18000
    assert Decimal(till['expected_cash'])==18000
    assert till['variance'] is None

    # Simulate a corrupted historic snapshot at the DB layer; never print it as reconciled.
    checkout=GuestCheckout.objects.get(folio=folio)
    GuestCheckout.objects.filter(pk=checkout.pk).update(snapshot=dict(checkout.snapshot,posted_balance='1.00'))
    review=fm.get(detail)
    assert review.status_code==200,review.data
    assert not review.data['can_print']
    assert review.data['warnings']


@pytest.mark.django_db
def test_cashier_control_pagination_and_roles(operational_context):
    c=operational_context
    fm,finance=c['staff']('Financial Manager','cash-control-finance',c['a'])
    other,other_finance=c['staff']('Financial Manager','cash-control-other',c['b'])
    for index in range(23):
        CashierSession.objects.create(branch=c['a'],outlet=c['outlet_a'],cashier=c['bar_person'],
            opened_at=timezone.now()-timedelta(days=index+1),closed_at=timezone.now()-timedelta(days=index),
            status='closed',opening_float=10000,closing_count=9500,closed_by=c['bar_person'])
    endpoint='/api/v1/hospitality-cashier-control/'
    first=fm.get(endpoint,{'status':'closed'})
    assert first.status_code==200,first.data
    assert first.data['count']==23 and first.data['pages']==2
    assert len(first.data['results'])==20
    assert all(Decimal(r['variance'])==-500 for r in first.data['results'])
    second=fm.get(endpoint,{'status':'closed','page':2})
    assert len(second.data['results'])==3
    assert set(r['id'] for r in first.data['results']).isdisjoint(r['id'] for r in second.data['results'])
    assert fm.get(endpoint,{'page':3}).status_code==404
    assert fm.get(endpoint,{'status':'unknown'}).status_code==400
    assert other.get(endpoint).data['count']==0
    assert fm.post(endpoint,{},format='json').status_code==405

