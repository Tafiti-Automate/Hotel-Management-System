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
