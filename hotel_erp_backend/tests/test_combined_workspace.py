"""Genuine token-authenticated branch-specific access in the combined tenant."""
import json
import pytest
from django.core.exceptions import ImproperlyConfigured
from django.test import override_settings
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from core.combined_workspace import effective_modules, parse_branch_sectors
from core.deployment_profile import deployment_profile
from core.industry_modules import configured_modules
from apps.departments.models import Branch
from apps.inventory.models import StoreLocation
from apps.materials_control.models import OutletAssignment
from .test_hospitality_api import operational_context

UUID = '12345678-1234-1234-1234-123456789abc'
MODULES = configured_modules({}, 'combined', UUID)


def test_combined_requires_explicit_identity_and_valid_mapping():
    env = dict(AXIS_DEPLOYMENT_PROFILE='combined', AXIS_RETAIL_ISOLATED_INSTALLATION='1',
               AXIS_TENANT_ID=UUID, AXIS_TENANT_HOST='combined.example.test')
    assert deployment_profile(env) == 'combined'
    for changes in ({'AXIS_TENANT_ID': ''}, {'AXIS_RETAIL_ISOLATED_INSTALLATION': '0'},
                    {'AXIS_RETAIL_FICTIONAL_DEMO': '1'}, {'AXIS_RETAIL_CASH_PILOT': '1'}):
        with pytest.raises(ImproperlyConfigured):
            deployment_profile(dict(env, **changes))
    assert 'hospitality' in MODULES and 'retail_checkout' in MODULES
    assert parse_branch_sectors({'AXIS_COMBINED_BRANCH_SECTORS': json.dumps({UUID: 'retail'})}, 'combined') == {UUID: 'retail'}
    for value in ('[]', '{"bad":"retail"}', json.dumps({UUID: 'hotel'}), '{"'+UUID+'":"retail","'+UUID+'":"hospitality"}'):
        with pytest.raises(ImproperlyConfigured):
            parse_branch_sectors({'AXIS_COMBINED_BRANCH_SECTORS': value}, 'combined')
    with pytest.raises(ImproperlyConfigured):
        parse_branch_sectors({'AXIS_COMBINED_BRANCH_SECTORS': json.dumps({UUID: 'retail'})}, 'hospitality')


def token_client(person):
    token, _ = Token.objects.get_or_create(user=person.user)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION='Token '+token.key)
    return client


@pytest.mark.django_db
def test_combined_accounts_receive_only_their_branch_sector(operational_context):
    c = operational_context
    market = Branch.objects.create(name='Combined Market')
    outlet = StoreLocation.objects.create(branch=market, name='Market Counter')
    _, retail = c['staff']('Cashier', 'combined-market', market)
    OutletAssignment.objects.create(employee=retail, outlet=outlet, is_active=True)
    _, hotel_cashier = c['staff']('Cashier', 'combined-hotel', c['a'])
    _, unclassified = c['staff']('Cashier', 'combined-unclassified', Branch.objects.create(name='Unclassified'))
    front = token_client(c['front_person'])
    retail_client = token_client(retail)
    hotel_client = token_client(hotel_cashier)
    unknown_client = token_client(unclassified)
    with override_settings(AXIS_DEPLOYMENT_PROFILE='combined', AXIS_INDUSTRY_MODULES=MODULES,
                           AXIS_COMBINED_BRANCH_SECTORS={str(c['a'].pk): 'hospitality',
                                                        str(c['b'].pk): 'hospitality',
                                                        str(market.pk): 'retail'}):
        assert effective_modules(c['front_person'].user) == ('core', 'hospitality')
        assert 'retail_checkout' in effective_modules(retail.user)
        assert effective_modules(unclassified.user) == ('core',)
        assert front.get('/api/v1/hospitality-reservations/').status_code == 200
        assert retail_client.get('/api/v1/retail-catalogue/', {'store': str(outlet.pk)}).status_code == 200
        assert retail_client.get('/api/v1/retail-catalogue/', {'store': str(c['outlet_a'].pk)}).status_code == 404
        for client in (front, hotel_client, unknown_client):
            assert client.get('/api/v1/retail-catalogue/').status_code == 404
            assert client.post('/api/v1/retail-checkout/quote/', {}, format='json').status_code == 404
        for client in (retail_client, unknown_client):
            assert client.get('/api/v1/hospitality-reservations/').status_code == 404
            assert client.get('/api/v1/financial-reports/hotel-profitability/').status_code == 404
        assert retail_client.post('/api/v1/sales/', {}, format='json').status_code == 404
        assert hotel_client.post('/api/v1/sales.json', {}, format='json').status_code == 404
