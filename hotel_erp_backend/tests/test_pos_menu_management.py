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

@pytest.mark.django_db
def test_menu_photography_and_subcategories_use_actual_scoped_recipe(operational_context):
    from PIL import Image
    from io import BytesIO
    from base64 import b64encode
    from apps.hospitality.models import POSMenuProfile
    from apps.materials_control.models import OutletAssignment
    c=operational_context
    controller,_=c["staff"]("Cost Controller","photo-controller",c["a"])
    outsider,_=c["staff"]("Cost Controller","photo-other",c["b"])
    waiter,employee=c["staff"]("Waiter","photo-unassigned",c["a"])
    OutletAssignment.objects.create(employee=employee,outlet=c["outlet_b"],is_active=True)
    recipe=Recipe.objects.create(outlet=c["outlet_a"],name="Actual dish",yield_quantity=1,
                                 selling_price=12500,target_food_cost_percent=30,status="published")
    detail=f"/api/v1/hospitality-menu-management/{recipe.pk}/details/"
    photo=f"/api/v1/hospitality-menu-photo/{recipe.pk}/"
    data=controller.get(detail).data["item"][0]
    keys=("category","subcategory","description","hidden","selling_price","photo_revision")
    expected={k:data[k] for k in keys}
    buf=BytesIO()
    Image.new("RGB",(400,300),(20,80,50)).save(buf,format="JPEG")
    image="data:image/jpeg;base64,"+b64encode(buf.getvalue()).decode()
    payload={**{k:expected[k] for k in ("description","hidden","selling_price")},
             "category":"Food","subcategory":"Grills","reason":"Approved dining menu photography",
             "image":image,"expected":expected}
    assert outsider.post(detail,payload,format="json").status_code==404
    assert c["bartender"].post(detail,payload,format="json").status_code==403
    assert controller.post(detail,dict(payload,image="https://example.com/food.jpg"),format="json").status_code==400
    assert not POSMenuProfile.objects.filter(recipe=recipe).exists()
    result=controller.post(detail,payload,format="json")
    assert result.status_code==200,result.data
    saved=result.data["item"][0]
    assert saved["subcategory"]=="Grills" and len(saved["photo_revision"])==64
    assert "photo_thumbnail" not in saved
    assert controller.post(detail,payload,format="json").status_code==400
    assert outsider.get(photo).status_code==404
    assert waiter.get(photo).status_code==404
    assert c["front"].get(photo).status_code==403
    scoped=c["bartender"].get(photo)
    assert scoped.status_code==200,scoped.data
    assert scoped["Cache-Control"]=="no-store"
    assert scoped.data["photo_thumbnail"].startswith("data:image/jpeg;base64,")
    assert len(scoped.data["photo_thumbnail"])<=33000
    menu=c["bartender"].get("/api/v1/hospitality-pos-checks/menu/",{"outlet":str(c["outlet_a"].pk)})
    assert menu.status_code==200,menu.data
    assert menu.data[0]["photo_revision"]==saved["photo_revision"]
    assert menu.data[0]["subcategory"]=="Grills" and "photo_thumbnail" not in menu.data[0]
    audit=POSMenuChange.objects.get(recipe=recipe)
    assert audit.current["photo_revision"]==saved["photo_revision"]
    assert "image" not in audit.current and "photo_thumbnail" not in audit.current
    # Legacy price client does not destroy the new presentation metadata.
    legacy={k:saved[k] for k in ("category","description","hidden","selling_price")}
    old_payload={**legacy,"selling_price":"13000.00","reason":"Approved selling price update","expected":legacy}
    assert controller.post(detail,old_payload,format="json").status_code==200
    assert controller.get(photo).data["photo_revision"]==saved["photo_revision"]
    refreshed=controller.get(detail).data["item"][0]
    hidden={k:refreshed[k] for k in ("category","description","selling_price","subcategory")}
    hidden.update(hidden=True,reason="Temporarily hide unavailable dish",expected={k:refreshed[k] for k in keys})
    assert controller.post(detail,hidden,format="json").status_code==200
    assert c["bartender"].get(photo).status_code==404
    assert controller.get(photo).status_code==200
    refreshed=controller.get(detail).data["item"][0]
    hidden.update(image=None,expected={k:refreshed[k] for k in keys})
    assert controller.post(detail,hidden,format="json").status_code==200
    assert controller.get(photo).data["photo_thumbnail"] is None
    recipe.refresh_from_db()
    assert recipe.selling_price==Decimal("13000.00")
