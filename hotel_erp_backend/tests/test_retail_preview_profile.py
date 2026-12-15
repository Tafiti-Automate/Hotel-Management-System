import pytest
from django.core.exceptions import ImproperlyConfigured
from django.test import override_settings
from apps.accounts.views import _user_payload
from core.deployment_profile import deployment_profile
from .test_hospitality_api import operational_context


def test_industry_profile_defaults_and_explicit_preview_gate():
    assert deployment_profile({})=="hospitality"
    with pytest.raises(ImproperlyConfigured):
        deployment_profile({"AXIS_DEPLOYMENT_PROFILE":"retail_preview"})
    with pytest.raises(ImproperlyConfigured):
        deployment_profile({"AXIS_DEPLOYMENT_PROFILE":"unknown"})
    assert deployment_profile({"AXIS_DEPLOYMENT_PROFILE":"retail_preview","AXIS_RETAIL_ISOLATED_INSTALLATION":"1"})=="retail_preview"


@pytest.mark.django_db
def test_authenticated_profile_is_server_selected(operational_context):
    user=operational_context["front_person"].user
    assert _user_payload(user)["deployment_profile"]=="hospitality"
    with override_settings(AXIS_DEPLOYMENT_PROFILE="retail_preview"):
        assert _user_payload(user)["deployment_profile"]=="retail_preview"

def test_retail_fiscal_gate_is_fail_closed():
    env={'AXIS_DEPLOYMENT_PROFILE':'retail_preview','AXIS_RETAIL_ISOLATED_INSTALLATION':'1','AXIS_RETAIL_CASH_PILOT':'1'}
    with pytest.raises(ImproperlyConfigured):
        deployment_profile(env)
    with pytest.raises(ImproperlyConfigured):
        deployment_profile(dict(env,AXIS_RETAIL_FISCAL_POLICY='efris_required'))
    assert deployment_profile(dict(env,AXIS_RETAIL_FISCAL_POLICY='internal_test'))=='retail_preview'
    assert deployment_profile(dict(env,AXIS_RETAIL_FISCAL_POLICY='non_fiscal_confirmed'))=='retail_preview'
