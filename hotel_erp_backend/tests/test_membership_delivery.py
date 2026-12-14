from datetime import timedelta
from decimal import Decimal
import pytest
from django.utils import timezone
from apps.hospitality.models import POSMembership, POSCheck, MembershipInvoice, MembershipReceipt
from apps.finance.ledger_models import LedgerAccount,LedgerJournal
from apps.finance.ledger_service import approve_journal,post_journal
from apps.materials_control.models import FiscalPeriod,OutletAssignment
from .test_hospitality_api import operational_context

@pytest.mark.django_db
@pytest.mark.parametrize('mapped',[False,True])
def test_member_attendance_and_billing_posted_only(operational_context,mapped):
    c=operational_context
    fm,finance=c['staff']('Financial Manager','membership-finance',c['a'])
    gm,manager=c['staff']('General Manager','membership-manager',c['a'])
    member=POSMembership.objects.create(branch=c['a'],customer=c['guest'],membership_number='M-TEST')
    root='/api/v1/hospitality-membership-centre/'
    report='/api/v1/financial-reports/pos-report-centre/'
    day=timezone.localdate();params={'start':day.isoformat(),'end':day.isoformat()}
    def send(actor,**data):return actor.post(root,data,format='json')
    result=send(c['front'],action='check-in',member=str(member.pk),outlet=str(c['outlet_a'].pk))
    assert result.status_code==201,result.data
    assert send(c['front'],action='check-in',member=str(member.pk),outlet=str(c['outlet_a'].pk)).status_code==400
    assert send(c['other'],action='check-out',id=result.data['id']).status_code==404
    assert send(c['front'],action='check-out',id=result.data['id']).status_code==201
    assert len(fm.get(report+'member-attendance/',params).data['rows'])==1
    plan=send(fm,action='plan',name='Monthly',fee='100000',duration_days=30)
    assert plan.status_code==201,plan.data
    assert c['front'].get(root).data['plans']==[]
    period=FiscalPeriod.objects.create(branch=c['a'],name='Test period',start_date=day-timedelta(days=2),end_date=day+timedelta(days=35))
    LedgerJournal.objects.create(branch=c['a'],period=period,source_key='test-opening-member',business_date=day-timedelta(days=1),evidence='Test opening',is_opening=True,status='posted',prepared_by=finance.user)
    for code,kind,cash in [('ar','asset',False),('deferred','liability',False),('bank','asset',True)]:
        LedgerAccount.objects.create(branch=c['a'],code=code,name=code,kind=kind,is_cash=cash,report_group=code)
    payload=dict(action='invoice',member=str(member.pk),plan=plan.data['id'],start=day.isoformat(),due=day.isoformat(),business_date=day.isoformat(),receivable='ar',deferred='deferred',evidence='Verified membership agreement')
    if mapped:
        endpoint='/api/v1/financial-reports/account-mappings/'
        for profile,accounts in [('membership_invoice',{'receivable':'ar','deferred':'deferred'}),('membership_bank',{'cash':'bank'})]:
            proposed=fm.post(endpoint,dict(profile=profile,accounts=accounts,evidence='Approved membership account policy'),format='json')
            assert proposed.status_code==201,proposed.data
            approved=gm.post(endpoint+proposed.data['id']+'/approve/',{'note':'Independent membership accounting review'},format='json')
            assert approved.status_code==200,approved.data
        payload.pop('receivable');payload.pop('deferred')
    result=send(fm,**payload);assert result.status_code==201,result.data
    invoice=MembershipInvoice.objects.get(pk=result.data['id'])
    assert send(fm,**payload).status_code==400
    assert fm.get(report+'member-debtors/',params).data['rows']==[]
    approve_journal(actor=manager.user,branch_id=c['a'].pk,journal_id=invoice.journal_id)
    post_journal(actor=finance.user,branch_id=c['a'].pk,journal_id=invoice.journal_id)
    assert Decimal(fm.get(report+'member-debtors/',params).data['rows'][0]['balance'])==100000
    payment=dict(action='receipt',invoice=str(invoice.pk),reference='Bank-01',amount='40000',method='bank',business_date=day.isoformat(),account='bank',evidence='Matched bank statement',verified=True)
    if mapped:payment.pop('account')
    result=send(fm,**payment);assert result.status_code==201,result.data
    assert send(fm,**dict(payment,reference='bank-02',amount='70000')).status_code==400
    assert fm.get(report+'member-payments/',params).data['rows']==[]
    receipt=MembershipReceipt.objects.get(pk=result.data['id'])
    approve_journal(actor=manager.user,branch_id=c['a'].pk,journal_id=receipt.journal_id)
    post_journal(actor=finance.user,branch_id=c['a'].pk,journal_id=receipt.journal_id)
    assert Decimal(fm.get(report+'member-debtors/',params).data['rows'][0]['balance'])==60000
    assert Decimal(fm.get(report+'member-payments/',params).data['rows'][0]['amount'])==40000

@pytest.mark.django_db
def test_delivery_scope_and_dispatch_guard(operational_context):
    c=operational_context
    supervisor,employee=c['staff']('Bar Supervisor','delivery-supervisor',c['a'])
    fm,_=c['staff']('Financial Manager','delivery-finance',c['a'])
    OutletAssignment.objects.create(employee=employee,outlet=c['outlet_a'],is_active=True)
    root='/api/v1/hospitality-delivery-centre/'
    def send(actor,**data):return actor.post(root,data,format='json')
    client=send(supervisor,action='client',name='Test client',phone='0770000000',address='Test address')
    assert client.status_code==201,client.data
    assert send(supervisor,action='client',name='Duplicate',phone='077 0000000',address='Test address').status_code==400
    check=POSCheck.objects.create(branch=c['a'],outlet=c['outlet_a'],reference='DELIVERY-TEST',opened_by=employee)
    payload=dict(action='order',check=str(check.pk),client=client.data['id'])
    result=send(supervisor,**payload);assert result.status_code==201,result.data
    assert send(supervisor,**payload).status_code==400
    assert send(supervisor,action='dispatch',id=result.data['id'],driver='Driver').status_code==400
    assert send(fm,action='cancel',id=result.data['id'],note='Test').status_code==403
    assert send(supervisor,action='cancel',id=result.data['id'],note='Order cancelled').status_code==201
