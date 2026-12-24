"""Current in-house reports; selected rate-check date is not a historical occupancy census."""
from collections import defaultdict
import re
from django.db import transaction
from django.core.exceptions import ValidationError as DjangoValidationError
from apps.front_office_booking.pricing import contracted_night, split_tax
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit_logs.services import record_audit
from .models import PropertyGuest, Reservation, AccommodationNight, HotelNightAudit
from .services import assigned_employee


def output(data):
    response = Response(data)
    response["Cache-Control"] = "no-store"
    return response


def room_key(row):
    return tuple((0, int(part)) if part.isdigit() else (1, part.casefold())
                 for part in re.split(r"(\d+)", row.room.number if row.room_id else ""))


class FrontOfficeReports(APIView):
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "head", "options"]

    def get(self, request):
        actor = request.user
        if not all(actor.has_perm(p) for p in ("hospitality.view_reservation", "hospitality.view_room", "hospitality.view_propertyguest")):
            raise PermissionDenied("Front Office report permissions required.")
        branch = assigned_employee(actor).branch
        today = timezone.localdate()
        raw = request.query_params.get("rate_date")
        date = serializers.DateField().run_validation(raw) if raw else today
        if date > today:
            raise ValidationError("Rate check date cannot be in the future.")
        stays = list(Reservation.objects.filter(branch=branch, status=Reservation.STATUS_CHECKED_IN)
                     .select_related("room__room_type", "customer", "rate_agreement").order_by("reference"))
        stays.sort(key=lambda r: (not bool(r.room_id), room_key(r), r.reference))
        nationality = dict(PropertyGuest.objects.filter(branch=branch, customer_id__in=[r.customer_id for r in stays])
                           .values_list("customer_id", "nationality"))
        nights = {n.folio.reservation_id:n for n in AccommodationNight.objects.filter(
            folio__branch=branch, folio__reservation_id__in=[r.pk for r in stays], night=date
        ).select_related("folio", "journal")}
        closed = HotelNightAudit.objects.filter(branch=branch,business_date=date,status="closed").exists()
        guests, rates, groups = [], [], defaultdict(int)
        for r in stays:
            nation = " ".join(nationality.get(r.customer_id, "").split())
            groups[nation.casefold()] += 1
            guest = {"id":str(r.pk),"customer_id":str(r.customer_id),"room":r.room.number if r.room_id else None,
                     "room_type":r.room.room_type.name if r.room_id else None,"guest":r.customer.name,
                     "company":r.customer.company,"arrival":r.arrival_date,"departure":r.departure_date,
                     "adults":r.adults,"children":r.children,"pax":r.adults+r.children,
                     "reference":r.reference,"nationality":nation or None}
            guests.append(guest)
            agreement = getattr(r,"rate_agreement",None)
            night = nights.get(r.pk)
            eligible = r.arrival_date <= date < r.departure_date
            agreed_gross=agreed_tax_rate=None
            if eligible and agreement:
                try:agreed_gross,agreed_tax_rate=contracted_night(agreement,date)
                except DjangoValidationError:pass
            if not eligible:
                state = "Outside scheduled stay"
            elif not agreement:
                state = "Missing agreement"
            elif agreed_gross is None:
                state = "Missing contracted nightly rate"
            elif not night:
                state = "Missing charge" if date < today else "Awaiting completed night"
            elif night.gross != agreed_gross or night.agreement_id != agreement.pk or (night.net,night.tax)!=split_tax(agreed_gross,agreed_tax_rate):
                state = "Rate variance"
            else:
                state = "Matched"
            rates.append({**guest,"plan":agreement.plan_name if agreement else None,
                          "agreed":str(agreed_gross) if agreed_gross is not None else None,
                          "charged":str(night.gross) if night else None,"net":str(night.net) if night else None,
                          "tax":str(night.tax) if night else None,
                          "variance":str(night.gross-agreed_gross) if night and agreed_gross is not None else None,
                          "journal_status":night.journal.status if night else None,"result":state})
        labels = {(" ".join(nationality.get(r.customer_id,"").split())).casefold():
                  (" ".join(nationality.get(r.customer_id,"").split())) for r in stays}
        return output({"property":branch.name,"as_of":timezone.now(),"rate_date":date,
                       "night_audit_closed":closed,"guests":guests,"rates":rates,
                       "nationalities":[{"nationality":labels.get(k) or "Not supplied","lead_stays":v}
                                        for k,v in sorted(groups.items(),key=lambda x:(not bool(x[0]),-x[1],x[0]))],
                       "totals":{"stays":len(stays),"rooms":len({r.room_id for r in stays if r.room_id}),
                                 "pax":sum(r.adults+r.children for r in stays),"nationality_missing":groups.get("",0)}})


class GuestNationality(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request, customer_id):
        if not request.user.has_perm("hospitality.change_propertyguest"):
            raise PermissionDenied("Guest profile change permission required.")
        branch = assigned_employee(request.user).branch_id
        class Input(serializers.Serializer):
            nationality = serializers.CharField(max_length=100,allow_blank=True)
            reason = serializers.CharField(min_length=8,max_length=250)
        form = Input(data=request.data)
        form.is_valid(raise_exception=True)
        row = PropertyGuest.objects.select_for_update().filter(branch_id=branch,customer_id=customer_id).first()
        if not row:
            raise NotFound("Guest not registered at this property.")
        value = " ".join(form.validated_data["nationality"].split())
        if row.nationality != value:
            row.nationality = value
            row.save(update_fields=["nationality","updated_at"])
            record_audit(action="guest_nationality_updated",entity_type="hospitality.PropertyGuest",entity_id=str(row.pk),
                         actor=request.user,metadata={"reason":form.validated_data["reason"]})
        return output({"nationality":row.nationality})
