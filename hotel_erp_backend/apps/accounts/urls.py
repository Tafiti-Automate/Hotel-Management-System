from django.urls import path
from rest_framework.routers import DefaultRouter
from apps.accounts.security_centre import SecurityCentreView, SecurityCredentialRevokeView
from apps.accounts.access_requests import AccessRequests, RequestCandidates, RequestReview, RequestFulfillment

from apps.accounts.views import CurrentUserView, LoginView, LogoutView, PasswordResetRequestView, PasswordResetConfirmView, PermissionViewSet, RoleViewSet, UserViewSet


router = DefaultRouter()
router.register("users", UserViewSet, basename="user")
router.register("roles", RoleViewSet, basename="role")
router.register("permissions", PermissionViewSet, basename="permission")

urlpatterns = [
    path("security-centre/", SecurityCentreView.as_view(), name="security-centre"),
    path("security-centre/sessions/<int:user_id>/revoke/", SecurityCredentialRevokeView.as_view(), name="security-credential-revoke"),
    path("employee-access-requests/",AccessRequests.as_view()),
    path("employee-access-requests/candidates/",RequestCandidates.as_view()),
    path("employee-access-requests/<uuid:request_id>/review/",RequestReview.as_view()),
    path("employee-access-requests/<uuid:request_id>/fulfill/",RequestFulfillment.as_view()),
    path("auth/login/", LoginView.as_view(), name="auth-login"),
    path("auth/logout/", LogoutView.as_view(), name="auth-logout"),
    path("auth/password-reset/request/", PasswordResetRequestView.as_view(), name="password-reset-request"),
    path("auth/password-reset/confirm/", PasswordResetConfirmView.as_view(), name="password-reset-confirm"),
    path("auth/me/", CurrentUserView.as_view(), name="auth-me"),
    *router.urls,
]
