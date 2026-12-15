from datetime import timedelta
from decimal import Decimal as D
import pytest
from django.utils import timezone
from apps.finance.ledger_models import LedgerAccount, LedgerJournal, LedgerLine, LedgerDepartmentAttribution
from apps.materials_control.models import FiscalPeriod
from .test_hospitality_api import operational_context

@pytest.mark.django_db
def test_daily_and_department_reports_reconcile_without_reposting(operational_context):
    c=operational_context
    fm,emp=c["staff"]("Financial Manager","client-finance",c["a"])
    gm,manager=c["staff"]("General Manager","client-management",c["a"])
    day=timezone.localdate()
    period=FiscalPeriod.objects.create(branch=c["a"],name="Test",start_date=day-timedelta(days=2),end_date=day+timedelta(days=2))
    accounts={}
    for code,kind,cash in [("cash","asset",True),("equity","equity",False),("revenue","revenue",False),("tax","liability",False)]:
        accounts[code]=LedgerAccount.objects.create(branch=c["a"],code=code,name=code,kind=kind,report_group=code,is_cash=cash)
    opening=LedgerJournal.objects.create(branch=c["a"],period=period,source_key="opening",business_date=day-timedelta(days=1),evidence="Test opening",is_opening=True,status="posted",prepared_by=emp.user)
    LedgerLine.objects.create(journal=opening,account=accounts["cash"],debit=100)
    LedgerLine.objects.create(journal=opening,account=accounts["equity"],credit=100)
    j=LedgerJournal.objects.create(branch=c["a"],period=period,source_key="sale",business_date=day,evidence="Test sale",status="posted",cash_activity="operating",prepared_by=emp.user)
    for code,debit,credit in [("cash",118,0),("revenue",0,100),("tax",0,18)]:
        LedgerLine.objects.create(journal=j,account=accounts[code],debit=debit,credit=credit)
    q={"start":str(day),"end":str(day),"tax_account":"tax"}
    root="/api/v1/financial-reports/"
    res=fm.get(root+"daily-trial-balance/",q)
    assert res.status_code==200,res.data
    assert res.data["totals"][0]=={"opening_debit":"100.00","opening_credit":"100.00","period_debit":"118.00","period_credit":"118.00","closing_debit":"218.00","closing_credit":"218.00"}
    assert res.data["daily_summary"][0]["amount"]=="100.00"
    assert res.data["daily_summary"][-1]["amount"]=="18.00"
    d=fm.post(root+"department-codes/",{"code":"BAR-01","name":"Test bar","evidence":"Approved test department list"},format="json")
    assert d.status_code==201,d.data
    before=fm.get(root+"department-journal/",q)
    assert before.data["department_totals"][0]["department_code"]=="UNALLOCATED"
    payload={"department":d.data["id"],"lines":[str(l.pk) for l in j.lines.all()],"evidence":"Reviewed synthetic source journal"}
    assert fm.post(root+"department-attribution/",payload,format="json").status_code==403
    assert gm.post(root+"department-attribution/",payload,format="json").status_code==200
    assert gm.post(root+"department-attribution/",payload,format="json").status_code==200
    after=fm.get(root+"department-journal/",q)
    group=after.data["department_totals"][0]
    assert group["department_code"]=="BAR-01"
    assert group["debit"]==group["credit"]=="118.00"
    assert group["revenue"]=="100.00" and group["liability_credit"]=="18.00"
    assert LedgerDepartmentAttribution.objects.count()==3
    assert LedgerJournal.objects.count()==2 and LedgerLine.objects.count()==5
    assert c["front"].get(root+"daily-trial-balance/",q).status_code==403


@pytest.mark.django_db
def test_shared_expense_exact_split_and_independent_approval(operational_context):
    from apps.finance.ledger_models import LedgerDepartmentSplit, SharedCostAllocation
    from apps.finance.shared_cost_allocation import exact_shares
    c=operational_context
    fm,emp=c['staff']('Financial Manager','shared-fm',c['a'])
    gm,manager=c['staff']('General Manager','shared-gm',c['a'])
    remote,_=c['staff']('General Manager','shared-remote',c['b'])
    day=timezone.localdate()
    period=FiscalPeriod.objects.create(branch=c['a'],name='Shared test',start_date=day-timedelta(days=1),end_date=day+timedelta(days=1))
    expense=LedgerAccount.objects.create(branch=c['a'],code='UTIL',name='Utilities',kind='expense',report_group='Utilities')
    payable=LedgerAccount.objects.create(branch=c['a'],code='PAY',name='Payable',kind='liability',report_group='Payables')
    journal=LedgerJournal.objects.create(branch=c['a'],period=period,source_key='shared-utility',business_date=day,status='posted',prepared_by=emp.user,evidence='Synthetic utility bill')
    line=LedgerLine.objects.create(journal=journal,account=expense,debit=D('100.01'))
    LedgerLine.objects.create(journal=journal,account=payable,credit=D('100.01'))
    root='/api/v1/financial-reports/'
    ids=[]
    for code in ('BAR','ROOM'):
        res=fm.post(root+'department-codes/',{'code':code,'name':code,'evidence':'Approved synthetic codes'},format='json')
        assert res.status_code==201
        ids.append(res.data['id'])
    p={'line':str(line.pk),'basis':'percentage','shares':[{'department':k,'weight':'50'} for k in ids],'evidence':'Approved utility allocation basis'}
    bad=dict(p,shares=[{'department':k,'weight':'49'} for k in ids])
    assert fm.post(root+'shared-costs/',bad,format='json').status_code==400
    res=fm.post(root+'shared-costs/',p,format='json')
    assert res.status_code==201,res.data
    assert fm.post(root+'shared-costs/',p,format='json').status_code==200
    assert not LedgerDepartmentSplit.objects.exists()
    decision=root+'shared-costs/'+res.data['id']+'/decision/'
    approval={'decision':'approved','note':'Verified allocation and bill'}
    assert fm.post(decision,approval,format='json').status_code==403
    assert remote.post(decision,approval,format='json').status_code==400
    assert gm.post(root+'department-attribution/',{'department':ids[0],'lines':[str(line.pk)],'evidence':'Attempt to bypass proposal'},format='json').status_code==400
    assert gm.post(decision,approval,format='json').status_code==200
    assert gm.post(decision,approval,format='json').status_code==200
    assert sorted(LedgerDepartmentSplit.objects.values_list('debit',flat=True))==[D('50.00'),D('50.01')]
    assert sum(exact_shares(D('100.01'),{'a':D('1'),'b':D('2'),'c':D('3')}).values())==D('100.01')
    report=fm.get(root+'department-journal/',{'start':str(day),'end':str(day)})
    assert report.status_code==200,report.data
    assert {r['attribution'] for r in report.data['department_journal']}=={'shared cost split','unallocated'}
    assert report.data['department_reconciliation'][0]['debit_difference']==report.data['department_reconciliation'][0]['credit_difference']=='0.00'
    assert report.data['department_reconciliation'][0]['unallocated_credit']=='100.01'
    assert LedgerLine.objects.filter(journal=journal).count()==2
    assert SharedCostAllocation.objects.count()==1
