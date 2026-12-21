from django.urls import path
from rest_framework.routers import DefaultRouter
from apps.accounts.security_centre import SecurityCentreView
from apps.accounts.workspace_views import ManagerWorkspacesView
from apps.accounts.system_health import SystemHealthView
from apps.accounts.incidents import IncidentRegister, IncidentTransition, IncidentScan
from apps.accounts.access_requests import AccessRequests, RequestCandidates, RequestReview, RequestFulfillment

from apps.accounts.views import CurrentUserView, LoginView, LogoutView, PasswordResetRequestView, PasswordResetConfirmView, PermissionViewSet, RoleViewSet, UserViewSet


router = DefaultRouter()
router.register("users", UserViewSet, basename="user")
router.register("roles", RoleViewSet, basename="role")
router.register("permissions", PermissionViewSet, basename="permission")

urlpatterns = [
    path("security-centre/", SecurityCentreView.as_view(), name="security-centre"),
    path("system-health/", SystemHealthView.as_view(), name="system-health"),
    path("system-incidents/", IncidentRegister.as_view(), name="system-incidents"),
    path("system-incidents/scan/", IncidentScan.as_view(), name="system-incident-scan"),
    path("system-incidents/<uuid:incident_id>/transition/", IncidentTransition.as_view(), name="system-incident-transition"),
    path("employee-access-requests/",AccessRequests.as_view()),
    path("employee-access-requests/candidates/",RequestCandidates.as_view()),
    path("employee-access-requests/<uuid:request_id>/review/",RequestReview.as_view()),
    path("employee-access-requests/<uuid:request_id>/fulfill/",RequestFulfillment.as_view()),
    path("auth/login/", LoginView.as_view(), name="auth-login"),
    path("auth/logout/", LogoutView.as_view(), name="auth-logout"),
    path("auth/password-reset/request/", PasswordResetRequestView.as_view(), name="password-reset-request"),
    path("auth/password-reset/confirm/", PasswordResetConfirmView.as_view(), name="password-reset-confirm"),
    path("auth/workspaces/", ManagerWorkspacesView.as_view(), name="auth-workspaces"),
    path("auth/me/", CurrentUserView.as_view(), name="auth-me"),
    *router.urls,
]
