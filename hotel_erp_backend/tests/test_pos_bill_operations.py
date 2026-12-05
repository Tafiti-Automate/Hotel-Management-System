from decimal import Decimal
from uuid import uuid4
import pytest
from apps.hospitality.models import POSCheck,POSOrderLine,POSTable,POSBillOperation
from apps.materials_control.models import Recipe,OutletAssignment
from .test_hospitality_api import operational_context


@pytest.mark.django_db
def test_split_merge_conserve_total_and_require_supervisor(operational_context):
    c=operational_context
    sup,person=c["staff"]("Bar Supervisor","bill-supervisor",c["a"])
    OutletAssignment.objects.create(employee=person,outlet=c["outlet_a"],is_active=True)
    check=POSCheck.objects.create(branch=c["a"],outlet=c["outlet_a"],reference="SPLIT-TEST",opened_by=c["bar_person"])
    recipe=Recipe.objects.create(name="Bill item",outlet=c["outlet_a"],yield_quantity=1,target_food_cost_percent=30,selling_price=10000,status=Recipe.STATUS_PUBLISHED)
    rows=[POSOrderLine.objects.create(pos_check=check,recipe=recipe,client_reference="original-"+str(i),item_name_snapshot="Bill item",quantity=1,unit_price_snapshot=10000,line_total=10000,entered_by=c["bar_person"]) for i in range(2)]
    root="/api/v1/hospitality-pos-checks/"
    url=root+str(check.pk)+"/"
    bill=sup.get(url+"bill-preview/").data
    req={"action":"split","request_id":str(uuid4()),"bill_fingerprint":bill["bill_fingerprint"],"lines":[str(rows[0].pk)],"reason":"Separate guest bills"}
    assert c["bartender"].post(url+"bill-operation/",req,format="json").status_code==403
    result=sup.post(url+"bill-operation/",req,format="json")
    assert result.status_code==201,result.data
    dest=POSCheck.objects.get(pk=result.data["destination"])
    assert sup.post(url+"bill-operation/",req,format="json").status_code==200
    assert POSBillOperation.objects.count()==1
    assert check.order_lines.filter(voided_at__isnull=True).count()==1
    assert dest.order_lines.filter(voided_at__isnull=True).count()==1
    assert sup.post(url+"bill-operation/",dict(req,request_id=str(uuid4())),format="json").status_code==400
    dest_url=root+str(dest.pk)+"/"
    merger={"action":"merge","request_id":str(uuid4()),"bill_fingerprint":sup.get(dest_url+"bill-preview/").data["bill_fingerprint"],"target":str(check.pk),"destination_fingerprint":sup.get(url+"bill-preview/").data["bill_fingerprint"],"reason":"Guest requests combined bill"}
    merged=sup.post(dest_url+"bill-operation/",merger,format="json")
    assert merged.status_code==201,merged.data
    dest.refresh_from_db()
    assert dest.status=="void"
    assert sum(x.line_total for x in check.order_lines.filter(voided_at__isnull=True))==Decimal("20000")
    assert POSBillOperation.objects.count()==2


@pytest.mark.django_db
def test_transfer_table_and_cancel_are_audited(operational_context):
    c=operational_context
    sup,person=c["staff"]("Bar Supervisor","table-supervisor",c["a"])
    OutletAssignment.objects.create(employee=person,outlet=c["outlet_a"],is_active=True)
    table=POSTable.objects.create(branch=c["a"],outlet=c["outlet_a"],code="T2",name="Table 2")
    check=POSCheck.objects.create(branch=c["a"],outlet=c["outlet_a"],reference="TRANSFER-TEST",opened_by=c["bar_person"])
    url=f"/api/v1/hospitality-pos-checks/{check.pk}/"
    old=sup.get(url+"bill-preview/").data["bill_fingerprint"]
    req={"action":"transfer_table","request_id":str(uuid4()),"bill_fingerprint":old,"target":str(table.pk),"reason":"Guest moved table"}
    result=sup.post(url+"bill-operation/",req,format="json")
    assert result.status_code==201,result.data
    check.refresh_from_db()
    assert check.table_id==table.pk
    new=sup.get(url+"bill-preview/").data["bill_fingerprint"]
    assert old!=new
    result=sup.post(url+"bill-operation/",{"action":"cancel","request_id":str(uuid4()),"bill_fingerprint":new,"reason":"Guest cancelled draft"},format="json")
    assert result.status_code==201,result.data
    check.refresh_from_db()
    assert check.status=="void"
    assert len(sup.get(url+"bill-operation-history/").data)==2
