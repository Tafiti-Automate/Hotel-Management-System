from django.urls import path

from .views import FrontOfficeDayClose

urlpatterns = [path("hospitality-front-office-day-close/", FrontOfficeDayClose.as_view(), name="front-office-day-close")]
