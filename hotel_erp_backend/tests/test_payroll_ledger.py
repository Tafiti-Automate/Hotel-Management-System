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


@pytest.mark.django_db
def test_split_payroll_uses_exact_department_deductions_and_shared_accounts(operational_context):
    from apps.departments.models import Department
    from apps.finance.ledger_models import ReportingDepartment, DepartmentSourceMapping, LedgerDepartmentSplit
    from apps.finance.payroll_department_allocation import allocate_payroll
    c=operational_context
    fm,person=c['staff']('Financial Manager','split-pay-fin',c['a'])
    gm,reviewer=c['staff']('General Manager','split-pay-gm',c['a'])
    _,hr=c['staff']('HR Manager','split-pay-hr',c['a'])
    _,other=c['staff']('Receptionist','split-pay-staff',c['a'])
    other.department=Department.objects.create(name='Synthetic second payroll department')
    other.save(update_fields=['department'])
    day=month_end(timezone.localdate().replace(day=1)-timedelta(days=1))
    opening=day.replace(day=1)-timedelta(days=1)
    fp=FiscalPeriod.objects.create(branch=c['a'],name='Split payroll test',start_date=opening,end_date=day,status='open')
    now=timezone.now()
    p=PayrollPeriod.objects.create(branch=c['a'],year=day.year,month=day.month,status='posted',
        submitted_by=hr.user,submitted_at=now,approved_by=person.user,approved_at=now,posted_by=person.user,posted_at=now)
    for employee,gross,employer,employee_nssf,paye in [(hr,1000,100,50,20),(other,2000,200,100,80)]:
        PayrollEntry.objects.create(period=p,employee=employee,department=employee.department,days_in_month=day.day,days_worked=day.day,
            eligible_basic_pay=gross,gross_pay=gross,nssf_employee=employee_nssf,nssf_employer=employer,
            nssf_total=employee_nssf+employer,paye=paye,total_deductions=employee_nssf+paye,net_pay=gross-employee_nssf-paye)
    for code,kind in [('GROSS','expense'),('EMP','expense'),('NSSF','liability'),('PAYE','liability'),('NET','liability')]:
        LedgerAccount.objects.create(branch=c['a'],code=code,name=code,kind=kind,report_group='Test')
    LedgerJournal.objects.create(branch=c['a'],period=fp,source_key='split-opening',business_date=opening,is_opening=True,
        status='posted',evidence='Synthetic opening',prepared_by=person.user)
    for employee,code in [(hr,'HR'),(other,'FRONT')]:
        d=ReportingDepartment.objects.create(branch=c['a'],code=code,name=code,evidence='Synthetic approved code',created_by=person.user)
        DepartmentSourceMapping.objects.create(branch=c['a'],scope_key='payroll:'+str(employee.department_id),department=d,
            effective_date=opening,evidence='Synthetic historical approved policy',status='approved',prepared_by=person.user,
            reviewed_by=reviewer.user,reviewed_at=now,review_note='Synthetic policy review')
    root='/api/v1/financial-reports/'
    payload=dict(period=str(p.pk),mapping=dict(departments={str(e.department_id):dict(gross='GROSS',employer='EMP') for e in (hr,other)},
        credits=dict(nssf_total='NSSF',paye='PAYE',net_pay='NET')),confirmed=True,evidence='Reconciled posted payroll policy')
    res=fm.post(root+'payroll-accruals/',payload,format='json')
    assert res.status_code==201,res.data
    j=LedgerJournal.objects.get(pk=res.data['journal'])
    assert j.lines.count()==5
    assert not LedgerDepartmentSplit.objects.exists()
    approve_journal(actor=reviewer.user,branch_id=c['a'].pk,journal_id=j.pk)
    post_journal(actor=person.user,branch_id=c['a'].pk,journal_id=j.pk)
    j.refresh_from_db()
    assert LedgerDepartmentSplit.objects.filter(line__journal=j).count()==10
    assert allocate_payroll(j)==0
    assert j.lines.count()==5
    assert sum(l.debit for l in j.lines.all())==Decimal('3300')
    report=fm.get(root+'department-journal/',{'start':str(day),'end':str(day)})
    assert report.status_code==200,report.data
    g={r['department_code']:r for r in report.data['department_totals']}
    assert g['HR']['debit']==g['HR']['credit']=='1100.00'
    assert g['FRONT']['debit']==g['FRONT']['credit']=='2200.00'
    assert {r['department_code']:r['credit'] for r in report.data['department_journal'] if r['account']=='PAYE'}=={'HR':'20.00','FRONT':'80.00'}
    assert report.data['department_reconciliation'][0]['debit_difference']=='0.00'
    assert report.data['department_reconciliation'][0]['credit_difference']=='0.00'
    assert report.data['department_reconciliation'][0]['unallocated_debit']=='0.00'
    attempt=gm.post(root+'department-attribution/',{'department':str(d.pk),'lines':[str(j.lines.first().pk)],'evidence':'Attempt to overwrite split'},format='json')
    assert attempt.status_code==400
