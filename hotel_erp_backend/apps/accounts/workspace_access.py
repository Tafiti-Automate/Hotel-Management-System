"""Same-person, explicitly linked manager identities, never a client-side scope override."""
import hashlib
import json

from django.conf import settings
from django.db.models import Q
from rest_framework.authtoken.models import Token

from apps.accounts.models import User, WorkspaceManagerLink, WorkspaceSwitchSession
from core.combined_workspace import branch_sector, effective_modules

MANAGER_ROLES = frozenset(("General Manager", "Financial Manager", "Cost Controller"))


def combined_enabled():
    return getattr(settings, "AXIS_DEPLOYMENT_PROFILE", "") == "combined"


def manager_identity(user, sector):
    """Do not infer access from job titles, names, or technical privileges."""
    if not combined_enabled() or not user.is_active or user.is_superuser or user.is_staff or user.must_change_password:
        return None
    if user.account_type != User.ACCOUNT_EMPLOYEE or not user.has_usable_password():
        return None
    roles = list(user.groups.values_list("name", flat=True))
    if len(roles) != 1 or roles[0] not in MANAGER_ROLES:
        return None
    employee = getattr(user, "employee_profile", None)
    if not employee or not employee.is_active or not employee.branch_id or not employee.branch.is_active or not employee.department.is_active:
        return None
    if branch_sector(employee.branch_id) != sector:
        return None
    modules = effective_modules(user)
    if ("hospitality" if sector == "hospitality" else "retail_catalogue") not in modules:
        return None
    name = " ".join(user.get_full_name().split()).casefold()
    if not name:
        return None
    return (roles[0], str(employee.branch_id), name, str(employee.pk), str(employee.department_id))


def link_fingerprint(link):
    hotel, retail = link.hotel_account, link.retail_account
    h = manager_identity(hotel, "hospitality")
    r = manager_identity(retail, "retail")
    if not link.is_active or not h or not r or hotel.pk == retail.pk:
        return None
    if h[0] != link.role or r[0] != link.role or h[1] != str(link.hotel_branch_id) or r[1] != str(link.retail_branch_id) or h[2] != r[2]:
        return None
    # Bind rotated sessions to both account security states, assignments and grants.
    payload = [
        str(link.pk), str(link.created_at), h, r, hotel.password, retail.password,
        sorted(hotel.get_all_permissions()), sorted(retail.get_all_permissions()),
        effective_modules(hotel), effective_modules(retail),
    ]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def manager_link(user):
    if not combined_enabled() or not user.is_authenticated:
        return None
    links = list(WorkspaceManagerLink.objects.filter(
        Q(hotel_account=user) | Q(retail_account=user), is_active=True,
    ).select_related("hotel_account", "retail_account")[:2])
    if len(links) != 1 or not link_fingerprint(links[0]):
        return None
    return links[0]


def workspace_options(link, user):
    return [
        {"sector": sector, "branch_id": str(branch.pk), "branch_name": branch.name,
         "active": account.pk == user.pk}
        for sector, branch, account in (
            ("hospitality", link.hotel_branch, link.hotel_account),
            ("retail", link.retail_branch, link.retail_account),
        )
    ]


def valid_workspace_token(token):
    # Single-sector profiles never issue switched tokens. Keep their normal
    # authentication path independent of the combined-only feature.
    if not combined_enabled():
        return True
    session = WorkspaceSwitchSession.objects.filter(token=token).select_related(
        "link__hotel_account", "link__retail_account",
    ).first()
    if not session:
        return True
    link = session.link
    return token.user_id in (link.hotel_account_id, link.retail_account_id) and link_fingerprint(link) == session.authority


def revoke_linked_sessions(user):
    # The other workspace's switched credential must also die when either
    # account's access changes or a fresh password login takes place.
    if not combined_enabled():
        return
    Token.objects.filter(
        Q(workspace_switch_session__link__hotel_account=user) |
        Q(workspace_switch_session__link__retail_account=user)
    ).delete()
