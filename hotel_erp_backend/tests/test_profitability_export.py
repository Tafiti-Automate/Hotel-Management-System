from datetime import date
from io import BytesIO
from openpyxl import load_workbook
import pytest
from apps.finance.profitability_export import workbook_bytes
from .test_hospitality_api import operational_context

def test_export_original_column_positions_numeric_values_and_blanks():
    data={"hotel_profitability":[
        {"source_row":8,"label":"ROOM AVAILABLE","kind":"kpi","mtd_actual":"50.00"},
        {"source_row":9,"label":"OCCUPANCY/PERCENTAGE","kind":"kpi","mtd_actual":"80.00"},
        {"source_row":24,"label":"GROSS OPER REVENUE","kind":"total","mtd_actual":"100000.00","mtd_actual_pct":"100.00","mtd_budget":None,"ytd_actual":"200000.00"},
        {"source_row":57,"label":"NET PROFIT","kind":"total","mtd_actual":"1234567890123456.78"},
    ],"hotel_department_profitability":[{"source_row":806,"label":"TOTAL","kind":"total","ytd_actual":"10.00"}],"notices":[{"label":"=2+2"}]}
    wb=load_workbook(workbook_bytes(data,"=unsafe",date(2026,4,1),date(2026,4,30)))
    ws=wb["Format"]
    assert ws["A1"].data_type=="s" and ws["A1"].value=="=unsafe"
    assert ws["A8"].value==50 and ws["A9"].value==.8 and ws["A9"].number_format.endswith("0.00%")
    assert ws["A24"].value==100000 and ws["B24"].value==1
    assert ws["C24"].value is None and ws["G24"].value=="GROSS OPER REVENUE" and ws["H24"].value==200000
    assert ws["A57"].data_type=="s" and ws["A57"].value=="1234567890123456.78"
    assert ws["H806"].value==10 and ws.max_column==13
    assert wb["Notes"]["A6"].data_type=="s" and wb["Notes"]["A6"].value=="=2+2"

@pytest.mark.django_db
def test_export_requires_financial_property_role(operational_context):
    c=operational_context
    fm,_=c["staff"]("Financial Manager","xlsx-fm",c["a"])
    url="/api/v1/financial-reports/hotel-profitability/export/"
    query={"start":"2026-04-01","end":"2026-04-30"}
    assert c["bartender"].get(url,query).status_code==403
    assert fm.get(url,dict(query,start="2026-04-02")).status_code==400
    response=fm.get(url,query)
    assert response.status_code==200
    assert response["Cache-Control"]=="no-store"
    wb=load_workbook(BytesIO(b"".join(response.streaming_content)))
    assert wb["Format"]["G57"].value=="NET PROFIT"
    assert wb["Format"]["A57"].value is None

@pytest.mark.django_db
@pytest.mark.parametrize("role", ["Cost Controller", "General Manager"])
def test_profitability_export_authorized_roles_and_property_boundary(operational_context, role):
    c = operational_context
    client, _ = c["staff"](role, "report-" + role.lower().replace(" ", "-"), c["a"])
    url = "/api/v1/financial-reports/hotel-profitability/export/"
    query = {"start": "2026-04-01", "end": "2026-04-30"}
    report = client.get("/api/v1/financial-reports/hotel-profitability/", query)
    assert report.status_code == 200, report.data
    response = client.get(url, query)
    assert response.status_code == 200
    assert "spreadsheetml.sheet" in response["Content-Type"]
    assert response["Cache-Control"] == "no-store"
    wb = load_workbook(BytesIO(b"".join(response.streaming_content)))
    assert wb["Format"]["G57"].value == "NET PROFIT"
    assert client.get(url, dict(query, branch=str(c["b"].pk))).status_code == 403
    assert client.get(url, dict(query, start="2026-01-01")).status_code == 400
    assert client.get(url, {"start":"2099-12-01","end":"2099-12-31"}).status_code == 400
