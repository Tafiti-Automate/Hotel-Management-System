import logging
from urllib.parse import urlencode, urlsplit
from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.contrib.auth.models import Group, Permission
from django.db.models import Count
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import mixins
from rest_framework.decorators import action
from apps.accounts.provisioning import provisioning_options
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.viewsets import GenericViewSet, ModelViewSet, ReadOnlyModelViewSet

from apps.accounts.serializers import PermissionSerializer, RoleSerializer, UserSerializer, TECHNICAL_ROLE_NAMES
from apps.audit_logs.services import record_audit
from apps.accounts.lifecycle import employment_allows_access, password_check, revoke_access
from apps.accounts.login_protection import resolve_login_account, is_locked, note_failure, clear_failures, accept_totp


User = get_user_model()


def _user_role(user) -> str:
    if user.is_superuser:
        return "Administrator"
    group = user.groups.first()
    return group.name if group else "Staff"


def _employee_photo_url(employee, request=None) -> str:
    if not employee or not employee.photo:
        return ""
    try:
        url = employee.photo.url
    except (ValueError, AttributeError):
        return ""
    if request is not None and url and not str(url).startswith(("http://", "https://")):
        return request.build_absolute_uri(url)
    return str(url or "")


def _user_payload(user, request=None) -> dict:
    employee = getattr(user, "employee_profile", None)
    return {
        "id": str(user.pk),
        "user_id": str(user.pk),
        "employee_id": str(employee.pk) if employee else "",
        "employee_code": user.employee_code or "",
        "name": user.get_full_name() or user.username,
        "role": _user_role(user),
        "username": user.username,
        "branch_id": str(employee.branch_id) if employee and employee.branch_id else "",
        "branch_name": employee.branch.name if employee and employee.branch_id else "",
        "department_id": str(employee.department_id) if employee and employee.department_id else "",
        "department_name": employee.department.name if employee and employee.department_id else "",
        "designation": employee.designation if employee else "",
        "photo_url": _employee_photo_url(employee, request),
        "is_staff": user.is_staff,
        "is_superuser": user.is_superuser,
        "permissions": sorted(user.get_all_permissions()),
    }


class LoginView(APIView):
    """Exchange username/employee code + password for a short-lived auth token."""

    authentication_classes: list = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    @transaction.atomic
    def post(self, request):
        identifier = str(request.data.get("username", "")).strip()
        password = str(request.data.get("password", ""))
        if not identifier or not password or len(identifier)>254 or len(password)>256:
            return Response(
                {"detail": "Username and password are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        candidate = resolve_login_account(identifier)
        if candidate is not None:
            candidate = User.objects.select_for_update().get(pk=candidate.pk)
            if is_locked(candidate):
                return Response({"detail":"Invalid credentials or temporarily restricted. Try again later."},status=401)
        user = authenticate(request, username=identifier, password=password)
        if user is None:
            # Allow logging in with the employee code instead of the username.
            try:
                candidate = User.objects.get(employee_code=identifier)
            except User.DoesNotExist:
                candidate = None
            if candidate is not None:
                user = authenticate(request, username=candidate.username, password=password)

        if user is None and "@" in identifier:
            candidates = list(User.objects.filter(email__iexact=identifier, is_active=True)[:2])
            if len(candidates) == 1:
                user = authenticate(request, username=candidates[0].username, password=password)

        if user is None or not user.is_active:
            failed_account = resolve_login_account(identifier)
            if failed_account is not None and failed_account.is_active:
                note_failure(User.objects.select_for_update().get(pk=failed_account.pk))
            record_audit(
                action="login_failed",
                entity_type="accounts.User",
                metadata={"identifier": identifier},
            )
            return Response(
                {"detail": "Invalid credentials."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        user=User.objects.select_for_update().get(pk=user.pk)
        if not user.is_active or not user.check_password(password):
            return Response({"detail":"Invalid credentials."},status=status.HTTP_401_UNAUTHORIZED)
        employee = getattr(user, "employee_profile", None)
        role_name = _user_role(user).strip().lower()
        is_technical_account = user.is_superuser or (
            user.account_type == User.ACCOUNT_SYSTEM and role_name in TECHNICAL_ROLE_NAMES
        )
        if not employment_allows_access(user):
            return Response({"detail":"Employment or property access is inactive."},status=status.HTTP_403_FORBIDDEN)
        if employee is None and not is_technical_account:
            return Response(
                {"detail": "This account is not linked to an employee profile."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if is_locked(user):
            return Response({"detail":"Invalid credentials or temporarily restricted. Try again later."},status=401)
        if user.mfa_secret_encrypted:
            if "mfa_code" not in request.data or not request.data.get("mfa_code"):
                response=Response({"code":"mfa_required","detail":"Enter the code from your authenticator."},status=409)
                response["Cache-Control"]="no-store"
                return response
            if not accept_totp(user,request.data.get("mfa_code")):
                note_failure(user)
                record_audit(actor=user,action="mfa_failed",entity_type="accounts.User",entity_id=str(user.pk))
                return Response({"detail":"Invalid or expired authenticator code."},status=401)
        clear_failures(user)

        # Temporary credentials never produce a normal API token. Both steps
        # use the same throttled login endpoint and locked user row.
        if user.must_change_password:
            if not user.temporary_password_expires_at or user.temporary_password_expires_at<=timezone.now():
                return Response({"code":"temporary_password_expired","detail":"Temporary password expired. Ask IT to issue a new one."},status=403)
            if "new_password" not in request.data:
                response=Response({"code":"password_setup_required","detail":"Choose your own password before signing in."},status=409)
                response["Cache-Control"]="no-store"
                return response
            new_password=request.data.get("new_password")
            if new_password!=request.data.get("confirmation"):
                return Response({"detail":"Passwords do not match."},status=400)
            if new_password==password:
                return Response({"detail":"Choose a password different from the temporary password."},status=400)
            try:password_check(new_password,user)
            except ValidationError as error:
                messages=error.detail.get("password",["Invalid password."])
                if isinstance(messages,str):messages=[messages]
                return Response({"detail":" ".join(str(message) for message in messages)},status=400)
            user.set_password(new_password)
            user.must_change_password=False
            user.temporary_password_expires_at=None
            user.save(update_fields=["password","must_change_password","temporary_password_expires_at"])
            revoke_access(user,user,"first_login_password_completed")
            response=Response({"detail":"Password set. Sign in with your new password."})
            response["Cache-Control"]="no-store"
            return response
        if "new_password" in request.data:
            return Response({"detail":"Password setup is not required. Sign in normally or use password recovery."},status=400)

        # One active API credential per user reduces stolen-token lifetime and
        # invalidates credentials left behind on another workstation.
        Token.objects.filter(user=user).delete()
        token = Token.objects.create(user=user)
        record_audit(
            actor=user,
            action="login_succeeded",
            entity_type="accounts.User",
            entity_id=str(user.pk),
            metadata={"role": _user_role(user)},
            created_by=user,
        )
        user.last_login=timezone.now()
        user.save(update_fields=["last_login"])
        response=Response({"token": token.key, "user": _user_payload(user, request)})
        response["Cache-Control"]="no-store"
        return response


class PasswordResetRequestView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password_reset_request"

    def post(self, request):
        email = str(request.data.get("email", "")).strip()
        try:
            validate_email(email)
        except DjangoValidationError:
            return Response({"detail": "Enter a valid email address."}, status=400)
        url = settings.PASSWORD_RESET_FRONTEND_URL
        parsed = urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path.rstrip("/") != "/login" or not settings.EMAIL_HOST and settings.EMAIL_BACKEND.endswith("smtp.EmailBackend"):
            logging.getLogger(__name__).warning("Password recovery unavailable: frontend URL or email configuration invalid")
            return Response({"detail": "Unable to process your request at the moment. Please try again later."}, status=503)
        # Duplicate email addresses cannot safely identify one staff account.
        candidates = list(User.objects.filter(email__iexact=email, is_active=True)[:2])
        if len(candidates) == 1 and candidates[0].has_usable_password() and employment_allows_access(candidates[0]):
            user = candidates[0]
            link = url + "#" + urlencode({"uid": urlsafe_base64_encode(force_bytes(user.pk)), "token": default_token_generator.make_token(user)})
            try:
                send_mail("Hotel ERP password reset", "A password reset was requested for your Hotel ERP account.\n\nOpen this link to choose a new password:\n" + link + "\n\nIf you did not request this, ignore this email.", settings.DEFAULT_FROM_EMAIL, [user.email], fail_silently=False)
            except Exception:
                logging.getLogger(__name__).warning("Password reset email delivery failed")
        return Response({"detail": "If an eligible account matches, reset instructions will be sent."})


class PasswordResetConfirmView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password_reset_confirm"

    @transaction.atomic
    def post(self, request):
        try:
            uid = force_str(urlsafe_base64_decode(str(request.data.get("uid", ""))))
            user = User.objects.select_for_update().get(pk=uid, is_active=True)
        except (ValueError, TypeError, OverflowError, User.DoesNotExist, DjangoValidationError):
            user = None
        token = str(request.data.get("token", ""))
        if user is None or not user.has_usable_password() or not employment_allows_access(user) or not default_token_generator.check_token(user, token):
            return Response({"detail": "This reset link is invalid or expired. Request a new link."}, status=400)
        password = str(request.data.get("password", ""))
        if len(password)<12 or len(password) > 256:
            return Response({"detail": "Use 12–256 characters for the new password."}, status=400)
        try:
            validate_password(password, user)
        except DjangoValidationError as error:
            return Response({"detail": " ".join(error.messages)}, status=400)
        if user.check_password(password):
            return Response({"detail":"Choose a password different from the current password."},status=400)
        user.set_password(password)
        user.must_change_password=False
        user.temporary_password_expires_at=None
        user.save(update_fields=["password","must_change_password","temporary_password_expires_at"])
        revoke_access(user,user,"password_recovery_completed")
        return Response({"detail": "Password changed successfully."})


class CurrentUserView(APIView):
    """Return the authenticated user's profile (used to restore a session)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(_user_payload(request.user, request))


class LogoutView(APIView):
    """Invalidate the caller's auth token."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        record_audit(
            actor=request.user,
            action="logout",
            entity_type="accounts.User",
            entity_id=str(request.user.pk),
            created_by=request.user,
        )
        Token.objects.filter(user=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class IsHotelSystemAdministrator(BasePermission):
    """Role-based IT administration (without granting financial posting rights)."""

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user and user.is_authenticated and user.is_active
            and (user.is_superuser or user.groups.filter(name="System Administrator").exists())
        )


class UserViewSet(ModelViewSet):
    queryset = User.objects.all().order_by("username")
    serializer_class = UserSerializer
    permission_classes = [IsHotelSystemAdministrator]
    search_fields = ("username", "email", "employee_code", "first_name", "last_name")
    ordering_fields = ("username", "employee_code", "date_joined")
    http_method_names = ["get","post","patch","put","head","options"]

    @action(detail=True,methods=["get"],url_path="provisioning-options")
    def provisioning(self,request,pk=None):
        response=Response(provisioning_options(self.get_object()))
        response["Cache-Control"]="no-store"
        return response

    @transaction.atomic
    def update(self,request,*args,**kwargs):
        self.queryset=self.queryset.select_for_update()
        return super().update(request,*args,**kwargs)


class RoleViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, GenericViewSet):
    """Operational roles and permissions are fixed; administrators only assign users."""
    queryset = Group.objects.annotate(user_count=Count("user")).order_by("name")
    serializer_class = RoleSerializer
    permission_classes = [IsHotelSystemAdministrator]
    search_fields = ("name",)
    ordering_fields = ("name",)



class PermissionViewSet(ReadOnlyModelViewSet):
    queryset = Permission.objects.select_related("content_type").order_by(
        "content_type__app_label", "content_type__model", "codename"
    )
    serializer_class = PermissionSerializer
    permission_classes = [IsHotelSystemAdministrator]
    pagination_class = None
