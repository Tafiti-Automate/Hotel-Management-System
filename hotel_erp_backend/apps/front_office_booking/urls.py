from django.urls import path

from .views import BookingCentre

urlpatterns = [path("hospitality-booking-centre/", BookingCentre.as_view(), name="hospitality-booking-centre")]
