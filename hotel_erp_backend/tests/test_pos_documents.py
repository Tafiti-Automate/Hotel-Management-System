from uuid import uuid4
import pytest
from django.test import override_settings
from django.utils import timezone
from apps.hospitality.models import POSCheck
from apps.materials_control.models import OutletAssignment
from .test_hospitality_api import operational_context

@pytest.mark.django_db
def test_pax_footer_and_posting_date(operational_context):
    c=operational_context
    supervisor,person=c["staff"]("Bar Supervisor","documents-supervisor",c["a"])
    OutletAssignment.objects.create(employee=person,outlet=c["outlet_a"],is_active=True)
    root="/api/v1/hospitality-pos-checks/"
    cfg={str(c["outlet_a"].pk):{"enabled":True,"native_only":True,"documents":{"footer_note":"Thank you for visiting.","kot_notes":["No onions","Serve together","No onions"]}}}
    cfg[str(c["outlet_a"].pk)]["documents"]["printers"]={"kot":{"label":"Kitchen","paper":"58mm"},"receipt":{"label":"Cashier","paper":"80mm"}}
    with override_settings(POS_CASH_SETTLEMENT_CONFIG=cfg):
        options=c["bartender"].get(root+"document-options/",{"outlet":str(c["outlet_a"].pk)})
        assert options.status_code==200,options.data
        assert options.data["kot_notes"]==["No onions","Serve together"]
        assert options.data["printers"]["kot"]=={"label":"Kitchen","paper":"58mm"}
        assert options.data["printers"]["receipt"]["paper"]=="80mm"
        assert options.data["printers"]["bill"]["paper"]=="A4"
        data={"branch":str(c["a"].pk),"outlet":str(c["outlet_a"].pk),"reference":"DOC-TEST","pax":3}
        assert c["bartender"].post(root,dict(data,pax=0),format="json").status_code==400
        created=c["bartender"].post(root,data,format="json")
        assert created.status_code==201,created.data
        assert created.data["pax"]==3 and created.data["footer_snapshot"]=="Thank you for visiting."
    url=root+created.data["id"]+"/"
    bill=supervisor.get(url+"bill-preview/").data
    assert bill["pax"]==3 and bill["footer_note"]=="Thank you for visiting."
    assert bill["posting_date"]==timezone.localdate().isoformat()
    req={"action":"set_pax","request_id":str(uuid4()),"bill_fingerprint":bill["bill_fingerprint"],"reason":"Correct guest count","pax":4}
    assert c["bartender"].post(url+"bill-operation/",req,format="json").status_code==403
    result=supervisor.post(url+"bill-operation/",req,format="json")
    assert result.status_code==201,result.data
    assert supervisor.post(url+"bill-operation/",req,format="json").status_code==200
    updated=supervisor.get(url+"bill-preview/").data
    assert updated["pax"]==4 and updated["bill_fingerprint"]!=bill["bill_fingerprint"]
    assert POSCheck.objects.get(pk=created.data["id"]).footer_snapshot=="Thank you for visiting."


@pytest.mark.django_db
def test_invalid_printer_paper_is_rejected(operational_context):
    c=operational_context
    cfg={str(c["outlet_a"].pk):{"enabled":True,"native_only":True,"documents":{"printers":{"kot":{"paper":"unsupported"}}}}}
    with override_settings(POS_CASH_SETTLEMENT_CONFIG=cfg):
        response=c["bartender"].get("/api/v1/hospitality-pos-checks/document-options/",{"outlet":str(c["outlet_a"].pk)})
        assert response.status_code==400
