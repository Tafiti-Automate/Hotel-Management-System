from django.urls import path
from .menu_management import MenuManagement, MenuManagementDetail, MenuPhoto
from .folio_control import FolioCentre, FolioStatement, CashierControl
from .front_office_reports import FrontOfficeReports, GuestNationality
from .guest_lifecycle import GuestDirectory, GuestProfile, StayRegistration
from .guest_services import GuestServiceQueue, GuestServiceDetail, GuestServiceStays, GuestServiceHandovers, GuestServiceHandoverAcknowledge
from .member_delivery import MembershipCentre, DeliveryCentre
from .accommodation_billing import AccommodationBilling
from .night_audit import NightAudit
from .housekeeping import HousekeepingCentre
from .supporting_departments import SupportingDepartment
from rest_framework.routers import DefaultRouter

from apps.hospitality.views import (
    CashierSessionViewSet, GuestFolioViewSet, GuestRegistrationView, KitchenOrderTicketViewSet,
    POSCheckViewSet, POSMembershipViewSet, POSReservationViewSet, POSTableViewSet,
    PropertyGuestViewSet, ReservationViewSet, RoomTypeViewSet, RoomViewSet,
)

router = DefaultRouter()
router.register('hospitality-guests', PropertyGuestViewSet, basename='hospitality-guest')
router.register('hospitality-folios', GuestFolioViewSet, basename='hospitality-folio')
router.register('hospitality-cashier-sessions', CashierSessionViewSet, basename='hospitality-cashier-session')
router.register("hospitality-room-types", RoomTypeViewSet, basename="hospitality-room-type")
router.register("hospitality-rooms", RoomViewSet, basename="hospitality-room")
router.register("hospitality-reservations", ReservationViewSet, basename="hospitality-reservation")
router.register("hospitality-pos-tables", POSTableViewSet, basename="hospitality-pos-table")
router.register("hospitality-pos-memberships", POSMembershipViewSet, basename="hospitality-pos-membership")
router.register("hospitality-pos-reservations", POSReservationViewSet, basename="hospitality-pos-reservation")
router.register("hospitality-pos-checks", POSCheckViewSet, basename="hospitality-pos-check")
router.register("hospitality-kitchen-tickets", KitchenOrderTicketViewSet, basename="hospitality-kitchen-ticket")

urlpatterns = [path('hospitality-guests/register/', GuestRegistrationView.as_view(), name='hospitality-guest-register'),
    path('hospitality-guest-lifecycle/', GuestDirectory.as_view(), name='hospitality-guest-directory'),
    path('hospitality-guest-lifecycle/<uuid:customer_id>/', GuestProfile.as_view(), name='hospitality-guest-profile'),
    path('hospitality-stay-registration/<uuid:reservation_id>/', StayRegistration.as_view(), name='hospitality-stay-registration'),
    path('hospitality-guest-services/', GuestServiceQueue.as_view()),
    path('hospitality-guest-services/stays/', GuestServiceStays.as_view()),
    path('hospitality-guest-services/<uuid:request_id>/', GuestServiceDetail.as_view()),
    path('hospitality-guest-service-handovers/', GuestServiceHandovers.as_view()),
    path('hospitality-guest-service-handovers/<uuid:handover_id>/acknowledge/', GuestServiceHandoverAcknowledge.as_view()),
    path('hospitality-folio-centre/', FolioCentre.as_view()),
    path('hospitality-folio-centre/<uuid:folio_id>/', FolioStatement.as_view()),
    path('hospitality-cashier-control/', CashierControl.as_view()),
    path('hospitality-front-office-reports/', FrontOfficeReports.as_view()),
    path('hospitality-guests/<uuid:customer_id>/nationality/', GuestNationality.as_view()),
    path('hospitality-departments/<str:module>/',SupportingDepartment.as_view()),
    path('hospitality-housekeeping/',HousekeepingCentre.as_view()),
    path('hospitality-night-audit/',NightAudit.as_view()),
    path('hospitality-accommodation-billing/',AccommodationBilling.as_view()),
    path('hospitality-membership-centre/',MembershipCentre.as_view()),
    path('hospitality-delivery-centre/',DeliveryCentre.as_view()),
    path('hospitality-menu-management/',MenuManagement.as_view()),
    path('hospitality-menu-management/<uuid:recipe_id>/details/',MenuManagementDetail.as_view()),
    path('hospitality-menu-photo/<uuid:recipe_id>/',MenuPhoto.as_view()),
] + router.urls
