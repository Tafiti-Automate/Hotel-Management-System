from decimal import Decimal
import pytest
from apps.hospitality.models import POSCheck,POSOrderLine,POSMenuChange
from apps.materials_control.models import Recipe
from .test_hospitality_api import operational_context

@pytest.mark.django_db
def test_menu_management_scope_audit_and_hide(operational_context):
    c=operational_context
    cc,_=c["staff"]("Cost Controller","menu-cost",c["a"])
    other,_=c["staff"]("Cost Controller","menu-other",c["b"])
    recipe=Recipe.objects.create(outlet=c["outlet_a"],name="Menu test",yield_quantity=1,target_food_cost_percent=30,selling_price=1000,status="published")
    check=POSCheck.objects.create(branch=c["a"],outlet=c["outlet_a"],reference="MENU-MGMT",opened_by=c["bar_person"])
    endpoint="/api/v1/hospitality-menu-management/"
    detail=endpoint+str(recipe.pk)+"/details/"
    sell="/api/v1/hospitality-pos-checks/"
    assert c["bartender"].get(endpoint).status_code==403
    assert other.get(detail).status_code==404
    first=cc.get(detail)
    assert first.status_code==200,first.data
    assert first.data["costing"][0]["suggested_price"] is None
    expected={k:first.data["item"][0][k] for k in ("category","description","hidden","selling_price")}
    payload={"category":"Beverages","description":"Menu example","hidden":False,"selling_price":"1200.00","reason":"Approved price register change","expected":expected}
    def add(ref,price):
        return c["bartender"].post(sell+str(check.pk)+"/add-line/",{"recipe":str(recipe.pk),"quantity":"1","client_reference":ref,"expected_price":price},format="json")
    assert add("before","1000").status_code==201
    assert cc.post(detail,payload,format="json").status_code==200
    assert cc.post(detail,payload,format="json").status_code==400
    assert POSMenuChange.objects.count()==1
    assert add("stale","1000").status_code==400
    assert add("after","1200").status_code==201
    assert POSOrderLine.objects.get(client_reference="before").unit_price_snapshot==Decimal("1000")
    assert POSOrderLine.objects.get(client_reference="after").unit_price_snapshot==Decimal("1200")
    menu=c["bartender"].get(sell+"menu/",{"outlet":str(c["outlet_a"].pk)})
    assert menu.data[0]["category"]=="Beverages"
    updated=cc.get(detail).data["item"][0]
    expected={k:updated[k] for k in expected}
    assert cc.post(detail,dict(payload,hidden=True,expected=expected),format="json").status_code==200
    assert c["bartender"].get(sell+"menu/",{"outlet":str(c["outlet_a"].pk)}).data==[]
    assert add("hidden","1200").status_code==400
    assert POSOrderLine.objects.count()==2
    assert POSMenuChange.objects.count()==2
