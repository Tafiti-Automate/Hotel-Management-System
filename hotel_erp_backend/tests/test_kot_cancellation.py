from uuid import uuid4
import pytest
from apps.hospitality.models import POSCheck,POSOrderLine,KitchenOrderTicket,KOTCancellation
from apps.materials_control.models import Recipe,OutletAssignment
from .test_hospitality_api import operational_context

@pytest.mark.django_db
def test_dispatched_cancellation(operational_context):
    c=operational_context
    sup,person=c["staff"]("Bar Supervisor","cancel-supervisor",c["a"])
    chef,cook=c["staff"]("Chef","cancel-chef",c["a"])
    for staff in (person,cook):
        OutletAssignment.objects.create(employee=staff,outlet=c["outlet_a"],is_active=True)
    check=POSCheck.objects.create(branch=c["a"],outlet=c["outlet_a"],reference="KOT-CANCEL",opened_by=c["bar_person"])
    recipe=Recipe.objects.create(name="Cancel item",outlet=c["outlet_a"],yield_quantity=1,target_food_cost_percent=30,selling_price=10000,status=Recipe.STATUS_PUBLISHED)
    line=POSOrderLine.objects.create(pos_check=check,recipe=recipe,client_reference="CANCEL-LINE",item_name_snapshot=recipe.name,quantity=1,unit_price_snapshot=10000,line_total=10000,entered_by=c["bar_person"])
    url=f"/api/v1/hospitality-pos-checks/{check.pk}/"
    sent=c["bartender"].post(url+"send-kot/",{},format="json")
    assert sent.status_code==201,sent.data
    ticket_url=f"/api/v1/hospitality-kitchen-tickets/{sent.data['id']}/"
    assert chef.post(ticket_url+"seen/",{},format="json").status_code==200
    payload={"line":str(line.pk),"request_id":str(uuid4()),"reason":"Guest cancelled item","bill_fingerprint":sup.get(url+"bill-preview/").data["bill_fingerprint"]}
    assert c["bartender"].post(url+"request-kot-cancellation/",payload,format="json").status_code==403
    requested=sup.post(url+"request-kot-cancellation/",payload,format="json")
    assert requested.status_code==201,requested.data
    assert sup.post(url+"request-kot-cancellation/",payload,format="json").status_code==200
    assert KOTCancellation.objects.count()==1
    assert sup.get(url+"bill-preview/").data["kitchen_hold"] is True
    assert chef.post(ticket_url+"start/",{},format="json").status_code==400
    review={"cancellation":requested.data["id"],"decision":"approved","note":"No food preparation begun"}
    assert sup.post(ticket_url+"review-cancellation/",review,format="json").status_code==403
    result=chef.post(ticket_url+"review-cancellation/",review,format="json")
    assert result.status_code==200,result.data
    line.refresh_from_db()
    assert line.voided_at is not None
    assert KitchenOrderTicket.objects.get(pk=sent.data["id"]).status=="cancelled"
    assert sup.get(url+"bill-preview/").data["draft_total"]=="0.00"
    assert sup.get(url+"bill-preview/").data["kitchen_hold"] is False
