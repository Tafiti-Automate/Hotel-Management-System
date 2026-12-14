from datetime import timedelta
from decimal import Decimal
import pytest
from django.utils import timezone
from apps.finance.ledger_models import LedgerAccount, LedgerJournal, LedgerLine
from apps.hospitality.models import POSMembership, MembershipPlan, MembershipInvoice, MembershipReceipt
from apps.materials_control.models import FiscalPeriod
from .test_hospitality_api import operational_context


@pytest.mark.django_db
def test_customer_receivables_cutoff_and_gl_difference(operational_context):
    c=operational_context
    finance,person=c['staff']('Financial Manager','ar-finance',c['a'])
    remote,_=c['staff']('Financial Manager','ar-remote',c['b'])
    cost,_=c['staff']('Cost Controller','ar-cost',c['a'])
    day=timezone.localdate()
    period=FiscalPeriod.objects.create(branch=c['a'],name='AR period',start_date=day-timedelta(days=90),end_date=day)
    def account(code,kind,cash=False):
        return LedgerAccount.objects.create(branch=c['a'],code=code,name=code,kind=kind,report_group='Test',is_cash=cash)
    ar=account('AR','asset');deferred=account('DEFER','liability');bank=account('BANK','asset',True)
    def journal(key,date,status,debit,credit,amount):
        j=LedgerJournal.objects.create(branch=c['a'],period=period,source_key=key,business_date=date,status=status,
              evidence='Test evidence',prepared_by=person.user)
        LedgerLine.objects.create(journal=j,account=debit,debit=amount)
        LedgerLine.objects.create(journal=j,account=credit,credit=amount)
        return j
    member=POSMembership.objects.create(branch=c['a'],customer=c['guest'],membership_number='AR-MEM')
    plan=MembershipPlan.objects.create(branch=c['a'],name='AR plan',fee=100000,duration_days=30)
    j=journal('ar-invoice',day-timedelta(days=60),'posted',ar,deferred,100000)
    invoice=MembershipInvoice.objects.create(member=member,plan=plan,plan_name=plan.name,amount=100000,
        start=day-timedelta(days=60),end=day-timedelta(days=31),due=day-timedelta(days=40),receivable=ar,deferred=deferred,journal=j)
    for reference,date,status,amount in [('AR-1',day-timedelta(days=10),'posted',20000),('AR-2',day,'draft',10000)]:
        payment=journal(reference,date,status,bank,ar,amount)
        MembershipReceipt.objects.create(invoice=invoice,branch=c['a'],reference=reference,amount=amount,method='bank',journal=payment)
    journal('manual-unallocated',day,'posted',bank,ar,5000)
    url='/api/v1/financial-reports/customer-receivables/'
    response=finance.get(url,{'as_of':day.isoformat()})
    assert response.status_code==200,response.data
    row=response.data['customer_receivables'][0]
    assert row['balance']=='80000.00' and row['pending_allocations']=='10000.00'
    assert row['age_bucket']=='31–60' and row['age_basis']=='due_date'
    assert response.data['ar_summary'][0]['difference']=='-5000.00'
    assert response.data['ar_customers'][0]['balance']=='80000.00'
    earlier=finance.get(url,{'as_of':(day-timedelta(days=20)).isoformat()})
    assert earlier.data['customer_receivables'][0]['balance']=='100000.00'
    assert earlier.data['ar_summary'][0]['difference']=='0.00'
    assert remote.get(url,{'as_of':day.isoformat()}).data['customer_receivables']==[]
    assert cost.get(url,{'as_of':day.isoformat()}).status_code==403
    assert finance.get(url,{'as_of':(day+timedelta(days=1)).isoformat()}).status_code==400
    assert LedgerJournal.objects.count()==4
