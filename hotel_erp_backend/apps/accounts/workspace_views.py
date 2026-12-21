from datetime import timedelta
from django.conf import settings
from django.core.cache import caches
from django.utils import timezone
from django.contrib.auth import get_user_model
from django.db import transaction
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import AuthenticationFailed, NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import WorkspaceManagerLink, WorkspaceSwitchSession
from apps.accounts.workspace_access import manager_link, link_fingerprint, workspace_options, valid_workspace_token
from apps.audit_logs.services import record_audit

User = get_user_model()


def uncached(payload):
    response = Response(payload)
    response["Cache-Control"] = "no-store"
    return response


class ManagerWorkspacesView(APIView):
    """Only a reviewed same-person manager link can exchange an operating token."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        link = manager_link(request.user)
        options = workspace_options(link, request.user) if link and isinstance(request.auth, Token) else []
        return uncached({"workspaces": options})

    @transaction.atomic
    def post(self, request):
        from apps.accounts.views import _user_payload

        sector = request.data.get("sector")
        if sector not in ("hospitality", "retail"):
            raise ValidationError({"sector": "Select a valid workspace."})
        if not isinstance(request.auth, Token):
            raise AuthenticationFailed("A named operating session is required.")
        link = manager_link(request.user)
        if not link:
            raise NotFound("No approved workspace switch is available.")
        # Serialize simultaneous switches and password logins on either identity.
        list(User.objects.select_for_update().filter(pk__in=(link.hotel_account_id, link.retail_account_id)).order_by("pk"))
        link = WorkspaceManagerLink.objects.select_for_update().get(pk=link.pk)
        authority = link_fingerprint(link)
        if not authority or request.user.pk not in (link.hotel_account_id, link.retail_account_id):
            raise NotFound("No approved workspace switch is available.")
        prior = Token.objects.select_for_update().filter(pk=request.auth.pk, user_id=request.user.pk).first()
        if not prior or not valid_workspace_token(prior):
            raise AuthenticationFailed("Your session is no longer valid.")
        max_age = int(getattr(settings, "AUTH_TOKEN_MAX_AGE_SECONDS", 14400))
        if timezone.now() - prior.created >= timedelta(seconds=max_age):
            raise AuthenticationFailed("Your session has expired.")
        target = link.hotel_account if sector == "hospitality" else link.retail_account
        if target.pk == request.user.pk:
            raise ValidationError({"sector": "This workspace is already active."})
        # Rotate, do not duplicate, credentials. Preserve the original absolute
        # expiry so repeated switches cannot extend a managerial session.
        created = prior.created
        Token.objects.filter(user_id__in=(request.user.pk, target.pk)).delete()
        token = Token.objects.create(user=target)
        Token.objects.filter(pk=token.pk).update(created=created)
        WorkspaceSwitchSession.objects.create(token=token, link=link, authority=authority)
        from core.authentication import ExpiringTokenAuthentication
        activity = ExpiringTokenAuthentication()._activity_key(token.key)
        caches["default"].set(activity, timezone.now().timestamp(), timeout=max_age)
        record_audit(
            actor=request.user, action="manager_workspace_switched", entity_type="accounts.User",
            entity_id=str(target.pk), metadata={"link_id": str(link.pk), "sector": sector,
                "from_account": str(request.user.pk), "to_account": str(target.pk),
                "from_branch": str(request.user.employee_profile.branch_id),
                "to_branch": str(target.employee_profile.branch_id)},
        )
        return uncached({"token": token.key, "user": _user_payload(target, request)})
