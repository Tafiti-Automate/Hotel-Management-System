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
