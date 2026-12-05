from decimal import Decimal as D
import pytest
from django.utils import timezone
from apps.finance.ledger_models import LedgerAccount
from apps.hospitality.models import POSCheck, POSMembership
from apps.hospitality.settlement_authorizations import resolve_authorization
from rest_framework.exceptions import ValidationError
from .test_hospitality_api import operational_context


@pytest.mark.django_db
def test_house_use_requires_independent_approval_scope_policy_and_reason(operational_context):
    c=operational_context
    fm,_=c["staff"]("Financial Manager","special-fm",c["a"])
    gm,_=c["staff"]("General Manager","special-gm",c["a"])
    outsider,_=c["staff"]("General Manager","special-other",c["b"])
    LedgerAccount.objects.create(branch=c["a"],code="HOUSE",name="House use",kind="expense",report_group="House")
    check=POSCheck.objects.create(branch=c["a"],outlet=c["outlet_a"],reference="HOUSE-TEST",opened_by=c["bar_person"])
    today=timezone.localdate().isoformat()
    url="/api/v1/financial-reports/pos-authorizations/"
    data={"outlet":str(c["outlet_a"].pk),"method":"house_use","label":"Staff meals",
          "account_code":"HOUSE","limit":"100","starts_on":today,"ends_on":today,"evidence":"Approved staff meal policy"}
    created=fm.post(url,data,format="json")
    assert created.status_code==201,created.data
    target=created.data["id"]
    cfg={"house_use":{"enabled":True,"cost_only_zero_output_tax_approved":True}}
    with pytest.raises(ValidationError):
        resolve_authorization(check,cfg,"house_use",target,D("50"),"Staff lunch")
    assert fm.post(url+target+"/approve/",{},format="json").status_code==403
    assert outsider.post(url+target+"/approve/",{},format="json").status_code==404
    approved=gm.post(url+target+"/approve/",{},format="json")
    assert approved.status_code==200,approved.data
    for config,amount,reason in [({},D("50"),"Staff lunch"),(cfg,D("101"),"Staff lunch"),(cfg,D("50"),"x")]:
        with pytest.raises(ValidationError):
            resolve_authorization(check,config,"house_use",target,amount,reason)
    assert str(resolve_authorization(check,cfg,"house_use",target,D("50"),"Staff lunch").pk)==target
    assert gm.post(url+target+"/close/",{},format="json").status_code==200
    with pytest.raises(ValidationError):
        resolve_authorization(check,cfg,"house_use",target,D("50"),"Staff lunch")


@pytest.mark.django_db
def test_event_authorization_requires_registered_customer(operational_context):
    c=operational_context
    fm,_=c["staff"]("Financial Manager","event-fm",c["a"])
    LedgerAccount.objects.create(branch=c["a"],code="EVENT",name="Event receivable",kind="asset",report_group="Event")
    today=timezone.localdate().isoformat()
    data={"outlet":str(c["outlet_a"].pk),"method":"event_charge","label":"Conference",
        "customer_id":str(c["guest"].pk),"account_code":"EVENT","limit":"100000","starts_on":today,
        "ends_on":today,"evidence":"Signed conference order"}
    url="/api/v1/financial-reports/pos-authorizations/"
    POSMembership.objects.create(branch=c["a"],customer=c["guest"],membership_number="EVENT-GUEST")
    assert fm.post(url,data,format="json").status_code==201
    assert fm.post(url,dict(data,customer_id=None),format="json").status_code==400
