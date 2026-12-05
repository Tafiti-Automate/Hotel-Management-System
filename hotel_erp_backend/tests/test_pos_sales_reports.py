from datetime import timedelta
import pytest
from django.utils import timezone
from apps.hospitality.models import POSCheck, CashierSession
from .test_hospitality_api import operational_context

@pytest.mark.django_db
def test_combined_sales_filters_and_property_access(operational_context):
    c=operational_context
    fm,_=c["staff"]("Financial Manager","pos-report-fm",c["a"])
    _,cashier=c["staff"]("Cashier","pos-report-cashier",c["a"])
    other,other_staff=c["staff"]("Financial Manager","pos-report-other",c["b"])
    a=POSCheck.objects.create(branch=c["a"],outlet=c["outlet_a"],reference="REPORT-A",opened_by=c["bar_person"],table_reference="T7")
    b=POSCheck.objects.create(branch=c["b"],outlet=c["outlet_b"],reference="REPORT-B",opened_by=other_staff)
    CashierSession.objects.create(branch=c["a"],outlet=c["outlet_a"],cashier=cashier,opened_at=timezone.now(),opening_float=1000)
    day=timezone.localdate().isoformat()
    q={"start":day,"end":day}
    root="/api/v1/financial-reports/"
    url=root+"pos-sales/"
    result=fm.get(url,q)
    assert result.status_code==200,result.data
    assert [x["order_no"] for x in result.data["pos_sales"]]==["REPORT-A"]
    row=result.data["pos_sales"][0]
    assert row["cash"] is None and row["card"] is None and row["total"]=="0.00" and row["journal_status"] is None
    assert fm.get(url,dict(q,table="T8")).data["pos_sales"]==[]
    assert fm.get(url,dict(q,table="T7",reference="REPORT")).data["pos_sales"][0]["id"]==str(a.pk)
    assert fm.get(url,dict(q,view_by="receipt")).data["pos_sales"]==[]
    assert fm.get(url,dict(q,date_basis="settlement")).data["pos_sales"]==[]
    assert fm.get(url+str(a.pk)+"/details/").status_code==200
    assert fm.get(url+str(b.pk)+"/details/").status_code==404
    assert other.get(url,dict(q,branch=str(c["a"].pk))).status_code==403
    assert c["bartender"].get(url,q).status_code==403
    till=fm.get(root+"pos-cashiers/",dict(q,cashier=str(cashier.pk)))
    assert till.status_code==200,till.data
    assert till.data["pos_cashier_report"][0]["expected_cash"]=="1000.00"
    assert till.data["pos_cashier_report"][0]["counted_cash"] is None
    assert fm.get(url,dict(q,start=(timezone.localdate()-timedelta(days=400)).isoformat())).status_code==400
