from datetime import date
from decimal import Decimal as D
import pytest
from django.test import override_settings
from apps.finance.ledger_models import LedgerAccount,LedgerJournal,LedgerLine
from apps.finance.profitability_budget_models import ProfitabilityBudget
from apps.finance.profitability_details import detail_values
from .test_hospitality_api import operational_context

def test_detail_totals_reconcile_and_missing_mapping():
    mapping={"food":{"row":17,"department":27,"detail_row":129},"cost":{"row":27,"detail_row":139}}
    rows,notice=detail_values(27,mapping,[("food","revenue",D(0),D(100)),("cost","expense",D(40),D(0))],{27:D(60)})
    assert rows[135]==100 and rows[145]==40 and rows[195]==60
    rows,notice=detail_values(27,dict(mapping,cost={"row":27}),[("food","revenue",D(0),D(100)),("cost","expense",D(40),D(0))],{27:D(60)})
    assert rows is None and "cost" in notice

@pytest.mark.django_db
def test_budget_approval_and_department_report(operational_context):
    c=operational_context
    fm,_=c["staff"]("Financial Manager","budget-fm",c["a"])
    gm,_=c["staff"]("General Manager","budget-gm",c["a"])
    other,_=c["staff"]("General Manager","budget-other",c["b"])
    for code,kind in (("food","revenue"),("cost","expense")):
        LedgerAccount.objects.create(branch=c["a"],code=code,name=code,kind=kind,report_group=code)
    mapping={"food":{"row":17,"department":27,"detail_row":129},"cost":{"row":27,"detail_row":139}}
    cfg={str(c["a"].pk):{"approved":True,"accounts":mapping}}
    root="/api/v1/financial-reports/"
    url=root+"hotel-budgets/"
    data={"month":"2026-04-01","amounts":{"food":"100","cost":"40"},"evidence":"Finance approved planning source"}
    with override_settings(HOTEL_PROFITABILITY_MAPPING=cfg):
        assert len(fm.get(url,{"month":data["month"]}).data["budget_accounts"])==2
        assert fm.post(url,dict(data,amounts={"food":"100"}),format="json").status_code==400
        assert gm.post(url,data,format="json").status_code==403
        submitted=fm.post(url,data,format="json")
        assert submitted.status_code==201,submitted.data
        assert fm.post(url,data,format="json").status_code==200
        report=root+"hotel-profitability/"
        def get(end="2026-04-30"):
            response=fm.get(report,{"start":"2026-04-01","end":end})
            assert response.status_code==200,response.data
            return response.data
        assert next(r for r in get()["hotel_profitability"] if r["source_row"]==57)["mtd_budget"] is None
        review=url+submitted.data["id"]+"/review/"
        decision={"decision":"approved","note":"Independently reviewed budget"}
        assert fm.post(review,decision,format="json").status_code==403
        assert other.post(review,decision,format="json").status_code==404
        assert gm.post(review,decision,format="json").status_code==200
        assert gm.post(review,decision,format="json").status_code==400
        assert fm.post(url,dict(data,amounts={"food":"200","cost":"40"}),format="json").status_code==400
        result=get()
        summary=next(r for r in result["hotel_profitability"] if r["source_row"]==57)
        detail=next(r for r in result["hotel_department_profitability"] if r["source_row"]==195)
        assert summary["mtd_budget"]=="60.00" and detail["mtd_budget"]=="60.00"
        assert summary["ytd_budget"] is None and summary["mtd_actual"] is None
        assert next(r for r in get("2026-04-15")["hotel_profitability"] if r["source_row"]==57)["mtd_budget"] is None
        assert ProfitabilityBudget.objects.count()==1
        assert LedgerJournal.objects.count()==0 and LedgerLine.objects.count()==0


def test_extra_schedules_direct_mapping_and_blocked_chargeouts():
    from apps.finance.profitability_details import SCHEDULES, detail_denominator
    from apps.finance.profitability_extra_schedules import EXTRA_SCHEDULES
    all_rows=[row for schedule in SCHEDULES.values() for row,_,_ in schedule]
    assert len(all_rows)==len(set(all_rows))
    assert max(all_rows)==806 and 475 in EXTRA_SCHEDULES and 530 in EXTRA_SCHEDULES
    mapping={"valet":{"row":20,"department":28,"detail_row":240},"wages":{"row":28,"detail_row":243},"admin":{"row":33,"detail_row":613}}
    amounts=[("valet","revenue",D(0),D(100)),("wages","expense",D(30),D(0)),("admin","expense",D(20),D(0))]
    result,notice=detail_values(238,mapping,amounts,{28:D(70),33:D(20)})
    assert result[268]==70 and detail_denominator(238,result)==100
    result,notice=detail_values(579,mapping,amounts,{28:D(70),33:D(20)})
    assert result[653]==20 and result[613]==20 and detail_denominator(579,result) is None
    assert detail_values(475,mapping,amounts,{})[0] is None
    assert detail_values(530,mapping,amounts,{})[0] is None
    assert detail_values(238,dict(mapping,wages={"row":28}),amounts,{28:D(70)})[0] is None
    assert detail_values(579,mapping,amounts,{33:D(21)})[0] is None
    jetty={"fish":{"row":17,"department":27,"detail_row":375},"fuel":{"row":29,"detail_row":412}}
    vals=[("fish","revenue",D(0),D(50)),("fuel","expense",D(10),D(0))]
    result,notice=detail_values(373,jetty,vals,{27:D(50),29:D(-10)})
    assert result[426]==40
    assert detail_values(27,jetty,vals,{27:D(50)})[0] is None
