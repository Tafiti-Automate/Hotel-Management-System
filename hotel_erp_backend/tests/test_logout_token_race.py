import pytest
from django.contrib.auth import get_user_model
from rest_framework.authtoken.models import Token
from rest_framework.test import APIRequestFactory, force_authenticate
from apps.accounts.views import LogoutView


@pytest.mark.django_db
def test_delayed_logout_cannot_revoke_replacement_token():
    user = get_user_model().objects.create_user(username="logout-race", employee_code="LOGOUT-RACE")
    original = Token.objects.create(user=user)
    request = APIRequestFactory().post("/api/v1/auth/logout/")
    force_authenticate(request, user=user, token=original)
    Token.objects.filter(pk=original.pk).delete()
    replacement = Token.objects.create(user=user)
    response = LogoutView.as_view()(request)
    assert response.status_code == 204
    assert Token.objects.filter(pk=replacement.pk, user=user).exists()
    assert response["Cache-Control"] == "no-store"
    current_request = APIRequestFactory().post("/api/v1/auth/logout/")
    force_authenticate(current_request, user=user, token=replacement)
    assert LogoutView.as_view()(current_request).status_code == 204
    assert not Token.objects.filter(user=user).exists()
