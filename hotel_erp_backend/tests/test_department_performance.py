from datetime import timedelta
from decimal import Decimal
import pytest
from django.utils import timezone
from apps.finance.asset_calculation import month_end
from apps.finance.ledger_models import LedgerAccount,LedgerJournal,LedgerLine
from apps.materials_control.models import FiscalPeriod
from .test_hospitality_api import operational_context


@pytest.mark.django_db
def test_department_bridge_reconciles_and_suppresses_unlinked_payroll(operational_context,settings):
    from apps.employees.models import PayrollPeriod,PayrollEntry
    c=operational_context
    finance,person=c['staff']('Financial Manager','profit-fin',c['a'])
    cost,_=c['staff']('Cost Controller','profit-cost',c['a'])
    _,hr=c['staff']('HR Manager','profit-hr',c['a'])
    day=month_end(timezone.localdate().replace(day=1)-timedelta(days=1))
    start=day.replace(day=1);opening=start-timedelta(days=1)
    period=FiscalPeriod.objects.create(branch=c['a'],name='Performance period',start_date=opening,end_date=day,status='open')
    def account(code,kind):
        return LedgerAccount.objects.create(branch=c['a'],code=code,name=code,kind=kind,report_group='Test')
    revenue=account('REV','revenue');expense=account('EXP','expense');bank=account('BANK','asset')
    settings.HOTEL_PROFITABILITY_MAPPING={str(c['a'].pk):{'approved':True,'accounts':{'REV':{'row':16,'department':26,'detail_row':61},'EXP':{'row':26,'detail_row':78}}}}
    LedgerJournal.objects.create(branch=c['a'],period=period,source_key='opening',business_date=opening,
        status='posted',is_opening=True,evidence='Test opening',prepared_by=person.user)
    j=LedgerJournal.objects.create(branch=c['a'],period=period,source_key='room-performance',business_date=day,
        status='posted',evidence='Test actuals',prepared_by=person.user)
    LedgerLine.objects.create(journal=j,account=bank,debit=1000)
    LedgerLine.objects.create(journal=j,account=revenue,credit=1000)
    LedgerLine.objects.create(journal=j,account=expense,debit=400)
    LedgerLine.objects.create(journal=j,account=bank,credit=400)
    url='/api/v1/financial-reports/department-performance/'
    dates=dict(start=start.isoformat(),end=day.isoformat())
    r=finance.get(url,dates);assert r.status_code==200,r.data
    row=next(r for r in r.data['department_performance'] if r['id']=='26')
    assert row['revenue']=='1000.00' and row['expenses']=='400.00' and row['contribution']=='600.00'
    assert r.data['performance_totals'][0]['contribution']=='600.00'
    assert row['budget_contribution'] is None
    now=timezone.now()
    p=PayrollPeriod.objects.create(branch=c['a'],year=day.year,month=day.month,status='posted',
        submitted_by=hr.user,submitted_at=now,approved_by=person.user,approved_at=now,posted_by=person.user,posted_at=now)
    PayrollEntry.objects.create(period=p,employee=hr,department=hr.department,days_in_month=day.day,days_worked=day.day,
        eligible_basic_pay=200,gross_pay=200,net_pay=200)
    out=finance.get(url,dates).data
    assert out['payroll_coverage'][0]['status']=='not_linked'
    assert out['performance_totals'][0]['linked_payroll'] is None
    assert out['performance_totals'][0]['contribution']=='600.00'
    assert cost.get(url,dates).status_code==403
    assert LedgerJournal.objects.count()==2


@pytest.mark.django_db
def test_retail_performance_uses_posted_branch_totals_not_hotel_mapping(operational_context,settings):
    c=operational_context
    retail,employee=c['staff']('Financial Manager','retail-performance-finance',c['a'])
    hotel,hotel_employee=c['staff']('Financial Manager','hotel-performance-finance',c['b'])
    cost,_=c['staff']('Cost Controller','retail-performance-cost',c['a'])
    settings.AXIS_DEPLOYMENT_PROFILE='combined'
    settings.AXIS_COMBINED_BRANCH_SECTORS={str(c['a'].pk):'retail',str(c['b'].pk):'hospitality'}
    settings.AXIS_INDUSTRY_MODULES=('core','hospitality','retail_catalogue','retail_checkout')
    settings.HOTEL_PROFITABILITY_MAPPING={}
    day=month_end(timezone.localdate().replace(day=1)-timedelta(days=1))
    opening=day-timedelta(days=1)

    def entries(branch,user,revenue,expense):
        period=FiscalPeriod.objects.create(branch=branch,name='Retail performance period',
            start_date=opening,end_date=day,status='open')
        def account(code,kind):
            return LedgerAccount.objects.create(branch=branch,code=code,name=code,kind=kind,report_group='Test')
        cash=account('cash','asset')
        income=account('revenue','revenue')
        cogs=account('cogs','expense')
        LedgerJournal.objects.create(branch=branch,period=period,source_key='opening',
            business_date=opening,status='posted',is_opening=True,evidence='Verified opening',prepared_by=user)
        j=LedgerJournal.objects.create(branch=branch,period=period,source_key='posted-trade',
            business_date=day,status='posted',evidence='Posted transactions',prepared_by=user)
        LedgerLine.objects.create(journal=j,account=cash,debit=revenue)
        LedgerLine.objects.create(journal=j,account=income,credit=revenue)
        LedgerLine.objects.create(journal=j,account=cogs,debit=expense)
        LedgerLine.objects.create(journal=j,account=cash,credit=expense)
        draft=LedgerJournal.objects.create(branch=branch,period=period,source_key='draft-trade',
            business_date=day,status='draft',evidence='Pending transactions',prepared_by=user)
        LedgerLine.objects.create(journal=draft,account=cash,debit=999)
        LedgerLine.objects.create(journal=draft,account=income,credit=999)

    entries(c['a'],employee.user,1000,700)
    entries(c['b'],hotel_employee.user,9999,5000)
    dates=dict(start=day.isoformat(),end=day.isoformat())
    url='/api/v1/financial-reports/department-performance/'
    response=retail.get(url,dates)
    assert response.status_code==200,response.data
    rows=response.data['department_performance']
    assert len(rows)==1
    assert rows[0]['id']=='retail-branch-total'
    assert rows[0]['revenue']=='1000.00'
    assert rows[0]['expenses']=='700.00'
    assert rows[0]['contribution']=='300.00'
    assert rows[0]['margin_pct']=='30.00'
    assert rows[0]['budget_contribution'] is None
    assert response.data['performance_totals'][0]['contribution']=='300.00'
    assert not any('Approved property account mapping not configured' in note['label'] for note in response.data['notices'])
    h=hotel.get(url,dates)
    assert h.status_code==200,h.data
    assert h.data['performance_totals']==[]
    assert any('Approved property account mapping not configured' in note['label'] for note in h.data['notices'])
    from apps.employees.models import PayrollPeriod,PayrollEntry
    _,hr=c['staff']('HR Manager','retail-performance-hr',c['a'])
    now=timezone.now()
    payroll=PayrollPeriod.objects.create(branch=c['a'],year=day.year,month=day.month,status='posted',
        submitted_by=hr.user,submitted_at=now,approved_by=employee.user,approved_at=now,posted_by=employee.user,posted_at=now)
    PayrollEntry.objects.create(period=payroll,employee=hr,department=hr.department,days_in_month=day.day,
        days_worked=day.day,eligible_basic_pay=200,gross_pay=200,net_pay=200)
    pending=retail.get(url,dates)
    assert pending.status_code==200,pending.data
    assert pending.data['payroll_coverage'][0]['status']=='not_linked'
    assert pending.data['performance_totals'][0]['linked_payroll'] is None
    assert pending.data['performance_totals'][0]['contribution']=='300.00'
    assert cost.get(url,dates).status_code==403
    assert LedgerJournal.objects.count()==6
