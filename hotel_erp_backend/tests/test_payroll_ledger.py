from datetime import timedelta
from decimal import Decimal
import pytest
from django.utils import timezone
from apps.employees.models import PayrollPeriod,PayrollEntry
from apps.finance.ledger_models import LedgerAccount,LedgerJournal
from apps.finance.ledger_service import approve_journal,post_journal
from apps.finance.asset_calculation import month_end
from apps.materials_control.models import FiscalPeriod
from .test_hospitality_api import operational_context


@pytest.mark.django_db
def test_payroll_accrual_posted_snapshot_and_independent_gl_review(operational_context):
    c=operational_context
    finance,person=c['staff']('Financial Manager','paygl-fin',c['a'])
    gm,reviewer=c['staff']('General Manager','paygl-gm',c['a'])
    remote,_=c['staff']('Financial Manager','paygl-remote',c['b'])
    _,hr=c['staff']('HR Manager','paygl-hr',c['a'])
    day=month_end(timezone.localdate().replace(day=1)-timedelta(days=1))
    opening=day.replace(day=1)-timedelta(days=1)
    fp=FiscalPeriod.objects.create(branch=c['a'],name='Payroll GL period',start_date=opening,end_date=day,status='open')
    now=timezone.now()
    p=PayrollPeriod.objects.create(branch=c['a'],year=day.year,month=day.month,status='posted',
        submitted_by=hr.user,submitted_at=now,approved_by=person.user,approved_at=now,posted_by=person.user,posted_at=now)
    e=PayrollEntry.objects.create(period=p,employee=hr,department=hr.department,days_in_month=day.day,days_worked=day.day,
        eligible_basic_pay=1000000,other_earnings=100000,overtime_pay=100000,gross_pay=1100000,
        nssf_employee=55000,nssf_employer=110000,nssf_total=165000,paye=50000,total_deductions=105000,net_pay=995000)
    for code,kind in [('GROSS','expense'),('EMP','expense'),('NSSF','liability'),('PAYE','liability'),('NET','liability')]:
        LedgerAccount.objects.create(branch=c['a'],code=code,name=code,kind=kind,report_group='Test')
    LedgerJournal.objects.create(branch=c['a'],period=fp,source_key='opening-fixture',business_date=opening,is_opening=True,
        status='posted',evidence='Verified opening evidence',prepared_by=person.user)
    url='/api/v1/financial-reports/payroll-accruals/'
    payload=dict(period=str(p.pk),mapping=dict(departments={str(hr.department_id):dict(gross='GROSS',employer='EMP')},
        credits=dict(nssf_total='NSSF',paye='PAYE',net_pay='NET')),confirmed=True,evidence='Reconciled posted payroll policy')
    assert remote.post(url,payload,format='json').status_code==400
    assert gm.post(url,payload,format='json').status_code==403
    assert finance.post(url,dict(payload,confirmed=False),format='json').status_code==400
    r=finance.post(url,payload,format='json')
    assert r.status_code==201,r.data
    assert finance.post(url,payload,format='json').status_code==400
    j=LedgerJournal.objects.get(pk=r.data['journal'])
    assert j.status=='draft' and not j.cash_activity
    assert sum(l.debit for l in j.lines.all())==Decimal('1210000')
    assert sum(l.credit for l in j.lines.all())==Decimal('1210000')
    approve_journal(actor=reviewer.user,branch_id=c['a'].pk,journal_id=j.pk)
    post_journal(actor=person.user,branch_id=c['a'].pk,journal_id=j.pk)
    j.refresh_from_db()
    assert j.status=='posted'
    assert finance.get(url).data['accruals'][0]['net']=='995000.00'
