from datetime import timedelta
from decimal import Decimal
import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone
from apps.finance.ledger_models import LedgerAccount,LedgerJournal,LedgerLine
from apps.finance.ledger_service import prepare_journal,approve_journal,post_journal
from apps.hospitality.models import HotelNightAudit,Reservation,GuestFolio,AccommodationNight
from apps.materials_control.models import FiscalPeriod
from .test_hospitality_api import operational_context

@pytest.mark.django_db
def test_night_audit_requires_posted_charges_independent_approval_and_locks_date(operational_context):
    c=operational_context
    fm,finance=c['staff']('Financial Manager','night-finance',c['a'])
    gm,manager=c['staff']('General Manager','night-manager',c['a'])
    other,_=c['staff']('General Manager','night-other',c['b'])
    branch=c['a'];today=timezone.localdate();day=today-timedelta(days=1)
    period=FiscalPeriod.objects.create(branch=branch,name='Night audit period',start_date=day-timedelta(days=5),end_date=today+timedelta(days=5))
    LedgerJournal.objects.create(branch=branch,period=period,source_key='night-opening',business_date=day-timedelta(days=1),evidence='Verified opening fixture',status='posted',is_opening=True,prepared_by=finance.user)
    for code,kind in [('ar','asset'),('room','revenue'),('tax','liability')]:
        LedgerAccount.objects.create(branch=branch,code=code,name=code,kind=kind,report_group=code)
    root='/api/v1/hospitality-night-audit/'
    billing='/api/v1/hospitality-accommodation-billing/'
    def send(client,**payload):return client.post(root,payload,format='json')
    assert c['bartender'].get(root).status_code==403
    assert c['front'].get(root).status_code==403
    assert fm.get(root).data['report']['business_date']==day.isoformat()
    r=Reservation.objects.create(branch=branch,customer=c['guest'],room=c['room_a'],reference='AUDIT-STAY',
        arrival_date=day,departure_date=today+timedelta(days=1),status='checked_in',checked_in_at=timezone.now()-timedelta(days=1),checked_in_by=c['front_person'])
    folio=GuestFolio.objects.create(branch=branch,reservation=r,opened_by=c['front_person'])
    report=fm.get(root).data['report']
    assert report['inhouse_count']==1 and not report['can_submit']
    payload=dict(action='submit',business_date=day.isoformat(),fingerprint=report['fingerprint'],evidence='Completed reconciliation evidence')
    assert send(fm,**payload).status_code==400
    rate=fm.post(billing,dict(action='rate',room_type=str(c['rt_a'].pk),name='Standard',gross='118000',tax_rate='18',valid_from=day.isoformat(),valid_to=(today+timedelta(days=1)).isoformat()),format='json')
    assert rate.status_code==201,rate.data
    assert fm.post(billing,dict(action='agree',reservation=str(r.pk),plan=rate.data['id'],evidence='Approved contracted room rate'),format='json').status_code==201
    result=fm.post(billing,dict(action='night',folio=str(folio.pk),through=day.isoformat(),receivable='ar',revenue='room',tax_account='tax'),format='json')
    assert result.status_code==201,result.data
    assert not fm.get(root).data['report']['can_submit']
    n=AccommodationNight.objects.get(folio=folio,night=day)
    approve_journal(actor=manager.user,branch_id=branch.pk,journal_id=n.journal_id)
    post_journal(actor=finance.user,branch_id=branch.pk,journal_id=n.journal_id)
    report=fm.get(root).data['report'];assert report['can_submit'],report['blockers']
    assert Decimal(report['accommodation_net'])==100000
    assert Decimal(report['guest_receivables_at_cutoff'])==118000
    assert Decimal(report['gl_debit'])==118000
    assert Decimal(report['gl_credit'])==118000
    advanced=report['advanced']
    assert advanced['revenue_centres']['rows'][0]['net']=='100000.00'
    assert advanced['department_revenue']['rows']==[dict(code='UNALLOCATED',name='Unallocated — review required',net='100000.00')]
    assert advanced['outstanding_folios']['rows'][0]['reference']=='AUDIT-STAY'
    assert advanced['outstanding_folios']['rows'][0]['balance']=='118000.00'
    assert advanced['pending_journals']['count']==0
    assert send(fm,**payload).status_code==400 # stale
    payload['fingerprint']=report['fingerprint']
    assert send(gm,**payload).status_code==403
    submitted=send(fm,**payload);assert submitted.status_code==201,submitted.data
    assert send(fm,**payload).status_code==400
    decision=dict(action='close',id=submitted.data['id'],note='Independent audit approval')
    assert send(fm,**decision).status_code==403
    assert send(other,**decision).status_code==404
    # New journal invalidates the prepared reconciliation.
    j=prepare_journal(actor=finance.user,branch_id=branch.pk,source_key='test-adjustment',business_date=day,evidence='Test adjustment',lines=[('ar',Decimal('1'),Decimal('0')),('room',Decimal('0'),Decimal('1'))])
    assert send(gm,**decision).status_code==400
    assert send(gm,**dict(decision,action='reject')).status_code==200
    approve_journal(actor=manager.user,branch_id=branch.pk,journal_id=j.pk)
    post_journal(actor=finance.user,branch_id=branch.pk,journal_id=j.pk)
    report=fm.get(root).data['report'];assert report['can_submit'],report['blockers']
    submitted=send(fm,**dict(payload,fingerprint=report['fingerprint']));assert submitted.status_code==201,submitted.data
    closed=send(gm,**dict(decision,id=submitted.data['id']));assert closed.status_code==200,closed.data
    assert HotelNightAudit.objects.filter(branch=branch,status='closed').count()==1
    after=fm.get(root).data
    assert after['report']['business_date']==today.isoformat()
    assert after['date_control']==dict(local_date=today.isoformat(),next_audit_date=today.isoformat(),
        last_closed_date=day.isoformat(),completed_dates_due=0,status='waiting',transaction_dating='local_calendar')
    saved=fm.get(root,{'business_date':day.isoformat()}).data['report']
    assert saved['status']=='closed' and saved['fingerprint']==report['fingerprint']
    assert saved['advanced']==report['advanced']
    with pytest.raises(ValidationError,match='Hotel business date is closed'):
        prepare_journal(actor=finance.user,branch_id=branch.pk,source_key='late',business_date=day,evidence='Late transaction',lines=[('ar',Decimal('1'),Decimal('0')),('room',Decimal('0'),Decimal('1'))])
    # Today's normal operations remain open.
    prepare_journal(actor=finance.user,branch_id=branch.pk,source_key='today',business_date=today,evidence='Today transaction',lines=[('ar',Decimal('1'),Decimal('0')),('room',Decimal('0'),Decimal('1'))])


@pytest.mark.django_db
def test_month_end_night_audit_waits_for_depreciation_and_fiscal_close_waits_for_night_audit(operational_context,monkeypatch):
    from apps.finance.asset_calculation import month_end
    from apps.finance.asset_models import FixedAsset
    from apps.finance.asset_service import prepare_depreciation
    from apps.finance.period_close import close_snapshot
    from apps.hospitality import night_audit
    c=operational_context
    fm,finance=c['staff']('Financial Manager','night-month-fin',c['a'])
    gm,manager=c['staff']('General Manager','night-month-gm',c['a'])
    branch=c['a']
    day=month_end(timezone.localdate().replace(day=1)-timedelta(days=1))
    start=day.replace(day=1);prior=start-timedelta(days=1)
    old=FiscalPeriod.objects.create(branch=branch,name='Opening day',start_date=prior,end_date=prior,status='closed')
    p=FiscalPeriod.objects.create(branch=branch,name='Monthly accounting',start_date=start,end_date=day)
    def account(code,kind):
        return LedgerAccount.objects.create(branch=branch,code=code,name=code,kind=kind,report_group='Test')
    cost=account('COST','asset');acc=account('ACC','asset');expense=account('DEP','expense');eq=account('EQ','equity')
    opening=LedgerJournal.objects.create(branch=branch,period=old,source_key='month-opening',business_date=prior,evidence='Opening evidence',status='posted',is_opening=True,prepared_by=finance.user)
    LedgerLine.objects.create(journal=opening,account=cost,debit=120000)
    LedgerLine.objects.create(journal=opening,account=eq,credit=120000)
    a=FixedAsset.objects.create(branch=branch,tag='MONTH-ASSET',name='Equipment',category='others',opening_date=prior,cost=120000,
        opening_depreciation=0,residual_value=0,annual_rate=12,cost_account=cost,accumulated_account=acc,expense_account=expense,evidence='Opening asset record',created_by=finance.user)
    monkeypatch.setattr(night_audit,'next_date',lambda branch_id:day)
    root='/api/v1/hospitality-night-audit/'
    report=fm.get(root).data['report']
    assert not report['can_submit']
    assert any('Post depreciation due' in b for b in report['blockers'])
    dep=prepare_depreciation(actor=finance.user,branch_id=branch.pk,asset_id=a.pk,period_end=day)
    approve_journal(actor=manager.user,branch_id=branch.pk,journal_id=dep.journal_id)
    post_journal(actor=finance.user,branch_id=branch.pk,journal_id=dep.journal_id)
    report=fm.get(root).data['report'];assert report['can_submit'],report['blockers']
    submitted=fm.post(root,dict(action='submit',business_date=day.isoformat(),fingerprint=report['fingerprint'],evidence='Verified month-end accrual and close evidence'),format='json')
    assert submitted.status_code==201,submitted.data
    monkeypatch.setattr(FiscalPeriod,'pre_close_checklist',lambda self:{'can_close':True,'blockers':[]})
    assert close_snapshot(p,finance.user)['sections']['night_audit']['blockers']
    closed=gm.post(root,dict(action='close',id=submitted.data['id'],note='Independently verified month-end audit'),format='json')
    assert closed.status_code==200,closed.data
    assert not close_snapshot(p,finance.user)['sections']['night_audit']['blockers']


@pytest.mark.django_db
def test_month_end_payroll_profile_and_unfinalized_payroll_block_lock(operational_context):
    from apps.employees.models import PayrollProfile,PayrollPeriod
    from apps.finance.asset_calculation import month_end
    from apps.finance.month_end_accruals import payroll_readiness
    c=operational_context
    _,person=c['staff']('Financial Manager','night-payroll-fin',c['a'])
    day=month_end(timezone.localdate().replace(day=1)-timedelta(days=1))
    assert payroll_readiness(c['a'].pk,day)==([],[])
    PayrollProfile.objects.create(employee=person,basic_salary=1000000)
    assert any('Create and finalize' in x for x in payroll_readiness(c['a'].pk,day)[0])
    PayrollPeriod.objects.create(branch=c['a'],year=day.year,month=day.month)
    assert any('not finalized' in x for x in payroll_readiness(c['a'].pk,day)[0])
    assert payroll_readiness(c['b'].pk,day)==([],[])

@pytest.mark.django_db
def test_advanced_audit_reports_cutoff_exceptions_cash_variances_and_property_scope(operational_context):
    from apps.hospitality.models import CashierSession, POSDayClosure
    c=operational_context
    fm,finance=c['staff']('Financial Manager','advanced-night-finance',c['a'])
    gm,manager=c['staff']('General Manager','advanced-night-gm',c['a'])
    _,cashier=c['staff']('Cashier','advanced-cashier',c['a'])
    _,second=c['staff']('Cashier','advanced-cashier-two',c['a'])
    other,_=c['staff']('Financial Manager','advanced-other-finance',c['b'])
    day=timezone.localdate()-timedelta(days=1)
    entered=timezone.now()-timedelta(days=1)
    start=timezone.localtime(entered).replace(hour=7,minute=0,second=0,microsecond=0)
    close=start+timedelta(hours=8)
    root='/api/v1/hospitality-night-audit/'
    Reservation.objects.create(branch=c['a'],customer=c['guest'],reference='MISSED-ARRIVAL',arrival_date=day,departure_date=day+timedelta(days=2))
    Reservation.objects.create(branch=c['a'],customer=c['guest'],reference='CANCELLED-ARRIVAL',arrival_date=day,departure_date=day+timedelta(days=2),status='cancelled')
    Reservation.objects.create(branch=c['b'],customer=c['guest'],reference='OTHER-PROPERTY-ARRIVAL',arrival_date=day,departure_date=day+timedelta(days=2))
    Reservation.objects.create(branch=c['a'],customer=c['guest'],room=c['room_a'],reference='OVERSTAY-ONE',
        arrival_date=day-timedelta(days=1),departure_date=day,status='checked_in',checked_in_at=entered-timedelta(days=1),checked_in_by=c['front_person'])
    first=CashierSession.objects.create(branch=c['a'],outlet=c['outlet_a'],cashier=cashier,opened_at=start,
        opening_float=100, status='closed',closed_at=close,closed_by=manager,closing_count=90,note='Verified shortage reason')
    second_shift=CashierSession.objects.create(branch=c['a'],outlet=c['outlet_a'],cashier=second,opened_at=start,
        opening_float=200,status='closed',closed_at=close,closed_by=manager,closing_count=205,note='Verified overage reason')
    POSDayClosure.objects.create(outlet=c['outlet_a'],business_date=day,closed_by=manager.user,note='Independent outlet review',
        snapshot=dict(fingerprint='fixture',cash_sales='0.00',cash_refunds='0.00',cash_deposits='0.00',
                      account_sales='0.00',electronic_sales='0.00',cash_variance='-5.00',
                      tills=[dict(session=str(first.pk),status='closed',opening_float='100.00',cash_sales='0.00',cash_refunds='0.00',cash_deposits='0.00',expected_cash='100.00',counted_cash='90.00',variance='-10.00',note='Verified shortage reason')]))
    # The second shift's variance was not independently evidenced by outlet closure.
    resp=fm.get(root);assert resp.status_code==200,resp.data
    report=resp.data['report'];a=report['advanced']
    assert a['no_show_candidates']==1
    assert a['overstay_candidates']==1
    assert {row['reference'] for row in a['stay_exceptions']['rows']}=={'MISSED-ARRIVAL','OVERSTAY-ONE'}
    assert a['shortage']=='10.00' and a['overage']=='5.00'
    states={row['id']:row['status'] for row in a['cashier_shifts']['rows']}
    assert states[str(first.pk)]=='variance_reviewed'
    assert states[str(second_shift.pk)]=='variance_unresolved'
    assert any('Cashier variance requires' in b for b in report['blockers'])
    assert any('unresolved reserved arrival' in b for b in report['blockers'])
    assert not report['can_submit']
    assert other.get(root).data['report']['advanced']['cashier_shifts']['count']==0
    assert other.get(root).data['report']['advanced']['no_show_candidates']==1
    assert {r['reference'] for r in other.get(root).data['report']['advanced']['stay_exceptions']['rows']}=={'OTHER-PROPERTY-ARRIVAL'}
    assert fm.post(root,dict(action='submit',business_date=day.isoformat(),fingerprint=report['fingerprint'],evidence='Verified reconciliation attempt'),format='json').status_code==400

@pytest.mark.django_db
def test_night_audit_combined_retail_property_is_denied(operational_context,settings):
    c=operational_context
    fm,_=c['staff']('Financial Manager','retail-night-audit-finance',c['b'])
    settings.AXIS_DEPLOYMENT_PROFILE='combined'
    settings.AXIS_COMBINED_BRANCH_SECTORS={str(c['a'].pk):'hospitality',str(c['b'].pk):'retail'}
    settings.AXIS_INDUSTRY_MODULES=('core','hospitality','retail_pos')
    response=fm.get('/api/v1/hospitality-night-audit/')
    assert response.status_code in (403,404),response.data
