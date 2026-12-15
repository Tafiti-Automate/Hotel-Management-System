from datetime import timedelta
import pytest
from django.utils import timezone
from apps.hospitality.models import Reservation, PropertyGuest, Room, RoomRatePlan, StayRateAgreement
from .test_hospitality_api import operational_context

URL="/api/v1/hospitality-front-office-reports/"

@pytest.mark.django_db
def test_current_stays_reports_and_nationality_scope(operational_context):
    c=operational_context
    today=timezone.localdate()
    c["front"].post("/api/v1/hospitality-guests/"+str(c["guest"].pk)+"/nationality/",
                    {"nationality":"Ugandan","reason":"Guest declared nationality"},format="json")
    assert PropertyGuest.objects.get(branch=c["a"],customer=c["guest"]).nationality=="Ugandan"
    stay=Reservation.objects.create(branch=c["a"],customer=c["guest"],room=c["room_a"],reference="LIVE-A",arrival_date=today-timedelta(days=1),departure_date=today+timedelta(days=1),status="checked_in",adults=2,children=1)
    plan=RoomRatePlan.objects.create(room_type=c["room_a"].room_type,name="Agreed",gross=120000,tax_rate=18,valid_from=today-timedelta(days=2),valid_to=today+timedelta(days=2),created_by=c["front_person"])
    StayRateAgreement.objects.create(reservation=stay,plan=plan,plan_name="Agreed",gross=120000,tax_rate=18,evidence="Test agreement",agreed_by=c["front_person"])
    Reservation.objects.create(branch=c["b"],customer=c["guest"],room=c["room_b"],reference="PRIVATE-B",arrival_date=today,departure_date=today+timedelta(days=2),status="checked_in")
    response=c["front"].get(URL)
    assert response.status_code==200,response.data
    assert response.data["totals"]["pax"]==3
    assert response.data["guests"][0]["reference"]=="LIVE-A"
    assert response.data["rates"][0]["result"]=="Awaiting completed night"
    assert response.data["nationalities"]==[{"nationality":"Ugandan","lead_stays":1}]
    assert "PRIVATE-B" not in str(response.data)
    assert c["bartender"].get(URL).status_code==403
    assert c["other"].post("/api/v1/hospitality-guests/"+str(c["guest"].pk)+"/nationality/",{"nationality":"Other","reason":"Test correction"},format="json").status_code==404
    previous=c["front"].get(URL,{"rate_date":str(today-timedelta(days=1))})
    assert previous.data["rates"][0]["result"]=="Missing charge"
