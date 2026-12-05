from decimal import Decimal as D
from uuid import uuid4
import pytest
from django.test import override_settings
from apps.hospitality.models import POSCheck,POSOrderLine
from apps.materials_control.models import Recipe,OutletAssignment
from .test_hospitality_api import operational_context


@pytest.mark.django_db
def test_partial_split_and_discount_conservation(operational_context):
    c=operational_context
    supervisor,person=c["staff"]("Bar Supervisor","discount-supervisor",c["a"])
    OutletAssignment.objects.create(employee=person,outlet=c["outlet_a"],is_active=True)
    check=POSCheck.objects.create(branch=c["a"],outlet=c["outlet_a"],reference="PARTIAL-DISCOUNT",opened_by=c["bar_person"])
    recipe=Recipe.objects.create(name="Partial item",outlet=c["outlet_a"],yield_quantity=1,target_food_cost_percent=30,selling_price=10000,status=Recipe.STATUS_PUBLISHED)
    line=POSOrderLine.objects.create(pos_check=check,recipe=recipe,client_reference="PARTIAL-LINE",item_name_snapshot=recipe.name,quantity=3,unit_price_snapshot=10000,line_total=30000,entered_by=c["bar_person"])
    url=f"/api/v1/hospitality-pos-checks/{check.pk}/"
    def bill():
        return supervisor.get(url+"bill-preview/").data
    def request(action,**fields):
        return {"action":action,"request_id":str(uuid4()),"bill_fingerprint":bill()["bill_fingerprint"],"reason":"Approved guest adjustment",**fields}
    discount=request("discount",target=str(line.pk),discount_amount="3000")
    assert supervisor.post(url+"bill-operation/",discount,format="json").status_code==400
    cfg={str(c["outlet_a"].pk):{"enabled":True,"native_only":True,"discounts":{"enabled":True,"max_percent":"10","tax_on_discounted_price_approved":True}}}
    with override_settings(POS_CASH_SETTLEMENT_CONFIG=cfg):
        result=supervisor.post(url+"bill-operation/",discount,format="json")
        assert result.status_code==201,result.data
        assert supervisor.post(url+"bill-operation/",discount,format="json").status_code==200
        assert supervisor.post(url+"bill-operation/",request("discount",target=str(line.pk),discount_amount="0.01"),format="json").status_code==400
    assert bill()["draft_total"]=="27000.00"
    assert bill()["discount_total"]=="3000.00"
    result=supervisor.post(url+"bill-operation/",request("split",lines=[str(line.pk)],partial_quantities={str(line.pk):"1"}),format="json")
    assert result.status_code==201,result.data
    child=POSCheck.objects.get(pk=result.data["destination"])
    remaining=check.order_lines.get(voided_at__isnull=True)
    moved=child.order_lines.get(voided_at__isnull=True)
    assert remaining.quantity+moved.quantity==D("3")
    assert remaining.line_total+moved.line_total==D("27000")
    assert remaining.discount_amount+moved.discount_amount==D("3000")
    assert moved.line_total==D("9000")
    assert moved.unit_price_snapshot==remaining.unit_price_snapshot==D("10000")
    line.refresh_from_db()
    assert line.voided_at is not None
