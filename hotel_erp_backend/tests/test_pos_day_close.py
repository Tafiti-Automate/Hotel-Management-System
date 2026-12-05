from datetime import timedelta
import pytest
from django.test import override_settings
from django.utils import timezone
from apps.hospitality.models import POSDayClosure,POSCheck
from apps.materials_control.models import FiscalPeriod,OutletAssignment
from .test_hospitality_api import operational_context

@pytest.mark.django_db
def test_day_close_requires_clean_snapshot_and_blocks_new_tills_and_checks(operational_context):
    c=operational_context
    gm,_=c["staff"]("General Manager","day-gm",c["a"])
    fm,_=c["staff"]("Financial Manager","day-fm",c["a"])
    other,_=c["staff"]("General Manager","day-other",c["b"])
    cashier,employee=c["staff"]("Cashier","day-cashier",c["a"])
    OutletAssignment.objects.create(employee=employee,outlet=c["outlet_a"],is_active=True)
    today=timezone.localdate()
    FiscalPeriod.objects.create(branch=c["a"],name="Day period",start_date=today-timedelta(days=1),end_date=today+timedelta(days=1))
    root="/api/v1/financial-reports/day-close/"
    endpoint=root+str(c["outlet_a"].pk)+"/close/"
    cfg={str(c["outlet_a"].pk):{"enabled":True,"native_only":True,"day_close":{"enabled":True}}}
    def current():
        response=gm.get(root)
        assert response.status_code==200,response.data
        return next(x for x in response.data if x["outlet_id"]==str(c["outlet_a"].pk))
    assert not current()["can_close"]
    with override_settings(POS_CASH_SETTLEMENT_CONFIG=cfg):
        snapshot=current()
        assert snapshot["can_close"],snapshot
        till_url="/api/v1/hospitality-cashier-sessions/"
        opened=cashier.post(till_url+"open/",{"outlet":str(c["outlet_a"].pk),"opening_float":"1000"},format="json")
        assert opened.status_code==201,opened.data
        request={"fingerprint":snapshot["fingerprint"],"note":"Reviewed physical cash and journals"}
        assert gm.post(endpoint,request,format="json").status_code==400
        assert not current()["can_close"]
        closed=cashier.post(till_url+opened.data["id"]+"/close/",{"closing_count":"1000","note":""},format="json")
        assert closed.status_code==200,closed.data
        snapshot=current()
        assert snapshot["can_close"],snapshot
        request["fingerprint"]=snapshot["fingerprint"]
        assert fm.post(endpoint,request,format="json").status_code==403
        assert other.post(endpoint,request,format="json").status_code==404
        result=gm.post(endpoint,request,format="json")
        assert result.status_code==201,result.data
        assert result.data["status"]=="closed"
        assert gm.post(endpoint,request,format="json").status_code==200
        assert POSDayClosure.objects.count()==1
        assert cashier.post(till_url+"open/",{"outlet":str(c["outlet_a"].pk),"opening_float":"0"},format="json").status_code==400
        assert c["bartender"].post("/api/v1/hospitality-pos-checks/",{"branch":str(c["a"].pk),"outlet":str(c["outlet_a"].pk),"reference":"AFTER-CLOSE"},format="json").status_code==400
        assert not POSCheck.objects.filter(reference="AFTER-CLOSE").exists()
