from datetime import timedelta
from uuid import uuid4
import pytest
from django.utils import timezone
from apps.hospitality.models import POSCheck, Reservation, GuestFolio, Room
from apps.materials_control.models import Recipe, OutletAssignment
from .test_hospitality_api import operational_context

@pytest.mark.django_db
def test_room_service_delivery_and_scope(operational_context):
    c=operational_context
    today=timezone.localdate()
    c["room_a"].status=Room.STATUS_OCCUPIED
    c["room_a"].save(update_fields=("status",))
    reservation=Reservation.objects.create(branch=c["a"],room=c["room_a"],customer=c["guest"],reference="RS-STAY",
        arrival_date=today,departure_date=today+timedelta(days=2),status=Reservation.STATUS_CHECKED_IN)
    folio=GuestFolio.objects.create(branch=c["a"],reservation=reservation,opened_by=c["front_person"])
    root="/api/v1/hospitality-pos-checks/"
    cashier,cashier_employee=c["staff"]("Cashier","rs-cashier",c["a"])
    chef,chef_employee=c["staff"]("Chef","rs-chef",c["a"])
    for employee in (cashier_employee,chef_employee):
        OutletAssignment.objects.create(employee=employee,outlet=c["outlet_a"],is_active=True)
    rooms=c["bartender"].get(root+"room-service-rooms/",{"outlet":str(c["outlet_a"].pk)})
    assert rooms.status_code==200,rooms.data
    assert rooms.data==[{"id":str(folio.pk),"room":"201","open_check":""}]
    assert c["bartender"].get(root+"room-service-rooms/",{"outlet":str(c["outlet_b"].pk)}).status_code==403
    data={"outlet":str(c["outlet_a"].pk),"folio":str(folio.pk),"request_id":str(uuid4()),"note":"Breakfast delivery"}
    created=c["bartender"].post(root+"open-room-service/",data,format="json")
    assert created.status_code==201,created.data
    assert c["bartender"].post(root+"open-room-service/",data,format="json").status_code==200
    assert c["bartender"].post(root+"open-room-service/",dict(data,request_id=str(uuid4())),format="json").status_code==400
    url=root+created.data["id"]+"/"
    recipe=Recipe.objects.create(name="Room breakfast",outlet=c["outlet_a"],yield_quantity=1,target_food_cost_percent=30,selling_price=10000,status=Recipe.STATUS_PUBLISHED)
    line={"recipe":str(recipe.pk),"quantity":"1","client_reference":"room-breakfast"}
    assert c["bartender"].post(url+"add-line/",line,format="json").status_code==201
    note={"note":"Delivered to guest room"}
    assert c["bartender"].post(url+"room-service-deliver/",note,format="json").status_code==400
    kot=c["bartender"].post(url+"send-kot/",{},format="json")
    assert kot.status_code==201,kot.data
    ticket="/api/v1/hospitality-kitchen-tickets/"+kot.data["id"]+"/"
    for action in ("seen","start","ready"):
        assert chef.post(ticket+action+"/",{},format="json").status_code==200
    assert cashier.post(url+"room-service-deliver/",note,format="json").status_code==403
    delivered=c["bartender"].post(url+"room-service-deliver/",note,format="json")
    assert delivered.status_code==200,delivered.data
    assert delivered.data["room_service_delivered_at"]
    assert c["bartender"].post(url+"room-service-deliver/",note,format="json").status_code==200
    assert c["bartender"].post(url+"add-line/",dict(line,client_reference="new-line"),format="json").status_code==400
    assert POSCheck.objects.get(pk=created.data["id"]).status=="open"
    assert folio.pos_charges.count()==0
