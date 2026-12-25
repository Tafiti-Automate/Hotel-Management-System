"""Release regression: real token authorization, scoped reads and protected writes."""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from apps.customers.models import Customer
from apps.departments.models import Branch
from apps.hospitality.models import PropertyGuest, Reservation
from .test_combined_workspace import MODULES, token_client
from .test_hospitality_api import operational_context


@pytest.fixture(autouse=True)
def isolate_token_cache():
    cache.clear()
    yield
    cache.clear()


def combined(c, market):
    return override_settings(
        AXIS_DEPLOYMENT_PROFILE="combined",
        AXIS_INDUSTRY_MODULES=MODULES,
        AXIS_COMBINED_BRANCH_SECTORS={
            str(c["a"].pk): "hospitality",
            str(c["b"].pk): "hospitality",
            str(market.pk): "retail",
        },
    )


def admin_token():
    user = get_user_model().objects.create_superuser(
        username="boundary-admin", employee_code="BOUNDARY-ADMIN",
        password="Boundary-test-password-2026",
    )
    token = Token.objects.create(user=user)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Token " + token.key)
    return client


@pytest.mark.django_db
def test_guest_detail_uses_public_customer_identity_and_never_crosses_branch(operational_context):
    c = operational_context
    market = Branch.objects.create(name="Boundary Retail")
    _, retail = c["staff"]("Cashier", "boundary-retail", market)
    _, other = c["staff"]("Receptionist", "boundary-other", c["b"])
    guest = "/api/v1/hospitality-guests/"
    # More than 100 registrations: list must remain bounded but a valid direct
    # detail lookup outside that first page still must work.
    customers = Customer.objects.bulk_create([
        Customer(name=f"Boundary guest {i:03}") for i in range(101)
    ])
    PropertyGuest.objects.bulk_create([
        PropertyGuest(branch=c["a"], customer=row, registered_by=c["front_person"])
        for row in customers
    ])
    late = Customer.objects.create(name="ZZZ late guest")
    registration = PropertyGuest.objects.create(
        branch=c["a"], customer=late, registered_by=c["front_person"],
    )
    with combined(c, market):
        own = token_client(c["front_person"])
        foreign = token_client(other)
        cashier = token_client(retail)
        listing = own.get(guest)
        assert listing.status_code == 200, listing.data
        assert listing.data["count"] == 100
        detail = own.get(guest + str(late.pk) + "/")
        assert detail.status_code == 200, detail.data
        assert str(detail.data["id"]) == str(late.pk)
        assert detail.data["name"] == late.name
        assert own.get(guest + str(registration.pk) + "/").status_code == 404
        assert foreign.get(guest + str(late.pk) + "/").status_code == 404
        assert foreign.get(guest).data["count"] == 0
        assert cashier.get(guest + str(late.pk) + "/").status_code == 404
        assert cashier.get(guest).status_code == 404


@pytest.mark.django_db
def test_token_and_login_are_blocked_when_employee_department_is_disabled(operational_context):
    c = operational_context
    market = Branch.objects.create(name="Boundary Department Retail")
    _, employee = c["staff"]("Cost Controller", "boundary-department", market)
    with combined(c, market):
        client = token_client(employee)
        token = Token.objects.get(user=employee.user)
        assert client.get("/api/v1/auth/me/").status_code == 200
        c["department"].is_active = False
        c["department"].save(update_fields=["is_active"])
        assert client.get("/api/v1/auth/me/").status_code == 401
        assert not Token.objects.filter(pk=token.pk).exists()
        denied = APIClient().post("/api/v1/auth/login/", {
            "username": employee.user.username, "password": "test-password",
        }, format="json")
        assert denied.status_code == 403, denied.data
        # Restricted identities show up in the security overview, not as live sessions.
        report = admin_token().get("/api/v1/security-centre/")
        assert report.status_code == 200, report.data
        assert any(row["user"] == employee.user.username for row in report.data["restricted"])
        c["department"].is_active = True
        c["department"].save(update_fields=["is_active"])
        assert client.get("/api/v1/auth/me/").status_code == 401
        login = APIClient().post("/api/v1/auth/login/", {
            "username": employee.user.username, "password": "test-password",
        }, format="json")
        assert login.status_code == 200, login.data
        assert login.data["user"]["branch_id"] == str(market.pk)


@pytest.mark.django_db
def test_role_change_revokes_an_active_token_in_other_linked_workspace(operational_context):
    c = operational_context
    market = Branch.objects.create(name="Boundary Switch Retail")
    _, hotel = c["staff"]("Cost Controller", "boundary-hotel-controller", c["a"])
    _, retail = c["staff"]("Cost Controller", "boundary-market-controller", market)
    for person in (hotel, retail):
        person.user.first_name = "Boundary"
        person.user.last_name = "Controller"
        person.user.save(update_fields=["first_name", "last_name"])
    path = "/api/v1/auth/workspaces/"
    with combined(c, market):
        call_command("manager_workspace_link", hotel=hotel.user.username,
                     retail=retail.user.username, confirm_same_person=True)
        client = token_client(hotel)
        switch = client.post(path, {"sector": "retail"}, format="json")
        assert switch.status_code == 200, switch.data
        old = switch.data["token"]
        client.credentials(HTTP_AUTHORIZATION="Token " + old)
        assert client.get("/api/v1/auth/me/").data["branch_id"] == str(market.pk)
        # Operational managers cannot escalate their own role or mutate role definitions.
        role = Group.objects.get(name="Financial Manager")
        url = "/api/v1/users/" + str(hotel.user_id) + "/"
        assert client.patch(url, {"role": str(role.pk)}, format="json").status_code == 403
        changed = admin_token().patch(url, {"role": str(role.pk)}, format="json")
        assert changed.status_code == 200, changed.data
        assert not Token.objects.filter(pk=old).exists()
        assert client.get("/api/v1/auth/me/").status_code == 401
        assert client.post(path, {"sector": "hospitality"}, format="json").status_code == 401
        fresh = token_client(retail)
        assert fresh.get(path).data["workspaces"] == []
        assert fresh.post(path, {"sector": "hospitality"}, format="json").status_code == 404


@pytest.mark.django_db
def test_real_tokens_cannot_edit_checked_in_or_foreign_reservation(operational_context):
    c = operational_context
    market = Branch.objects.create(name="Boundary Reservations Retail")
    _, retail = c["staff"]("Cashier", "boundary-reservations-retail", market)
    _, other = c["staff"]("Receptionist", "boundary-reservations-other", c["b"])
    c["room_a"].housekeeping_status = "inspected"
    c["room_a"].save(update_fields=["housekeeping_status"])
    today = timezone.localdate()
    endpoint = "/api/v1/hospitality-reservations/"
    data = {"branch": str(c["a"].pk), "room": str(c["room_a"].pk),
            "customer": str(c["guest"].pk), "reference": "BOUNDARY-RESERVATION",
            "arrival_date": today.isoformat(),
            "departure_date": (today + timedelta(days=2)).isoformat()}
    with combined(c, market):
        front = token_client(c["front_person"])
        other_client = token_client(other)
        cashier = token_client(retail)
        created = front.post(endpoint, data, format="json")
        assert created.status_code == 201, created.data
        key = str(created.data["id"])
        detail = endpoint + key + "/"
        assert front.patch(detail, {
            "branch": str(c["b"].pk), "room": str(c["room_b"].pk"),
        }, format="json").status_code == 403
        assert other_client.get(detail).status_code == 404
        assert other_client.patch(detail, {"notes": "foreign write"}, format="json").status_code == 404
        assert other_client.post(detail + "check-in/", {}, format="json").status_code == 404
        assert cashier.get(detail).status_code == 404
        checkin = front.post(detail + "check-in/", {}, format="json")
        assert checkin.status_code == 200, checkin.data
        assert front.patch(detail, {"notes": "mutated after check-in"}, format="json").status_code == 400
        assert front.delete(detail).status_code in (403, 405)
        row = Reservation.objects.get(pk=key)
        assert row.branch_id == c["a"].pk
        assert row.status == Reservation.STATUS_CHECKED_IN
        assert row.notes != "mutated after check-in"
