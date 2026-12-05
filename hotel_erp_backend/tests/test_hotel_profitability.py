from datetime import date
from decimal import Decimal as D
import pytest
from django.test import override_settings
from rest_framework.test import APIClient
from apps.finance.ledger_models import LedgerAccount,LedgerJournal,LedgerLine
from apps.finance.hotel_profitability import calculation,prior_year
from apps.materials_control.models import FiscalPeriod
from .test_hospitality_api import operational_context

def test_summary_department_and_profit_calculation():
    mapping={"food":{"row":17,"department":27},"gift":{"row":19,"department":27},"cogs":{"row":27},"admin":{"row":33},"claim":{"row":54}}
    amounts=[("food","revenue",D(0),D(100)),("gift","revenue",D(0),D(20)),("cogs","expense",D(40),D(0)),("admin","expense",D(10),D(0)),("claim","revenue",D(0),D(5))]
    rows,missing=calculation({},mapping,amounts)
    assert not missing and rows[24]==120 and rows[31]==80 and rows[40]==70 and rows[57]==75
    assert calculation({},dict(mapping,food={"row":17,"department":26}),amounts)==(None,["food"])
    assert prior_year(date(2024,2,29))==date(2023,2,28)

@pytest.mark.django_db
def test_client_profitability_property_and_posted_only(operational_context):
    c=operational_context
    fm,employee=c["staff"]("Financial Manager","client-pl-fm",c["a"])
    other,_=c["staff"]("Financial Manager","client-pl-other",c["b"])
    period=FiscalPeriod.objects.create(branch=c["a"],name="Client report",start_date=date(2026,1,1),end_date=date(2026,12,31))
    accounts={}
    for code,kind in (("cash","asset"),("food","revenue"),("capital","equity"),("cost","expense")):
        accounts[code]=LedgerAccount.objects.create(branch=c["a"],code=code,name=code,kind=kind,report_group=code,is_cash=code=="cash")
    def journal(source,day,status,opening,entries):
        j=LedgerJournal.objects.create(branch=c["a"],period=period,source_key=source,business_date=day,evidence="Verified test fixture",status=status,is_opening=opening,prepared_by=employee.user)
        LedgerLine.objects.bulk_create([LedgerLine(journal=j,account=accounts[code],debit=d,credit=cr) for code,d,cr in entries])
    journal("opening",date(2026,1,1),"posted",True,[("cash",100,0),("capital",0,100)])
    journal("sale",date(2026,4,2),"posted",False,[("cash",120,0),("food",0,120)])
    journal("cost",date(2026,4,3),"posted",False,[("cost",40,0),("cash",0,40)])
    journal("draft",date(2026,4,4),"draft",False,[("cash",500,0),("food",0,500)])
    url="/api/v1/financial-reports/hotel-profitability/"
    query={"start":"2026-04-01","end":"2026-04-30"}
    def report():
        response=fm.get(url,query)
        assert response.status_code==200,response.data
        return {row["source_row"]:row for row in response.data["hotel_profitability"]}
    assert report()[57]["mtd_actual"] is None
    cfg={str(c["a"].pk):{"approved":True,"accounts":{"food":{"row":17,"department":27},"cost":{"row":27}}}}
    with override_settings(HOTEL_PROFITABILITY_MAPPING=cfg):
        rows=report()
        assert rows[24]["mtd_actual"]=="120.00"
        assert rows[27]["mtd_actual"]=="80.00"
        assert rows[57]["ytd_actual"]=="80.00"
        assert rows[57]["mtd_budget"] is None and rows[57]["mtd_ly_actual"] is None
        assert rows[8]["mtd_actual"] is None
        assert c["bartender"].get(url,query).status_code==403
        assert other.get(url,dict(query,branch=str(c["a"].pk))).status_code==403
        assert fm.get(url,dict(query,start="2026-04-02")).status_code==400
    with override_settings(HOTEL_PROFITABILITY_MAPPING={str(c["a"].pk):{"approved":True,"accounts":{"food":{"row":17,"department":27}}}}):
        assert report()[57]["mtd_actual"] is None
