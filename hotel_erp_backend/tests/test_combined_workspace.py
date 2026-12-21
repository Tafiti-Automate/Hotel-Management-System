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


@pytest.mark.django_db
def test_linked_named_manager_switch_rotates_token_and_preserves_scope(operational_context):
    from django.core.management import call_command
    from django.utils import timezone
    from datetime import timedelta
    from apps.accounts.models import WorkspaceSwitchSession
    from apps.audit_logs.models import AuditLog

    c = operational_context
    market = Branch.objects.create(name='Manager Market')
    _, hotel_manager = c['staff']('Cost Controller', 'hotel-manager-switch', c['a'])
    _, retail_manager = c['staff']('Cost Controller', 'retail-manager-switch', market)
    _, unrelated = c['staff']('Cost Controller', 'unlinked-manager', market)
    for person in (hotel_manager, retail_manager, unrelated):
        person.user.first_name = 'Named'
        person.user.last_name = 'Manager'
        person.user.save(update_fields=['first_name', 'last_name'])
    with override_settings(AXIS_DEPLOYMENT_PROFILE='combined', AXIS_INDUSTRY_MODULES=MODULES,
                           AXIS_COMBINED_BRANCH_SECTORS={str(c['a'].pk): 'hospitality', str(market.pk): 'retail'}):
        call_command('manager_workspace_link', hotel=hotel_manager.user.username,
                     retail=retail_manager.user.username, confirm_same_person=True)
        client = token_client(hotel_manager)
        old = Token.objects.get(user=hotel_manager.user)
        # A switch must not reset the session lifetime.
        original_created = timezone.now() - timedelta(minutes=2)
        Token.objects.filter(pk=old.pk).update(created=original_created)
        path = '/api/v1/auth/workspaces/'
        choices = client.get(path)
        assert choices.status_code == 200
        assert [row['sector'] for row in choices.data['workspaces']] == ['hospitality', 'retail']
        assert choices.data['workspaces'][0]['active'] is True
        assert client.get('/api/v1/retail-catalogue/').status_code == 404
        assert token_client(unrelated).get(path).data['workspaces'] == []
        assert token_client(unrelated).post(path, {'sector': 'hospitality'}, format='json').status_code == 404
        cashier = token_client(c['front_person'])
        assert cashier.get(path).data['workspaces'] == []
        assert cashier.post(path, {'sector': 'retail'}, format='json').status_code == 404
        assert client.post(path, {'sector': 'hospitality'}, format='json').status_code == 400
        result = client.post(path, {'sector': 'retail'}, format='json')
        assert result.status_code == 200, result.data
        assert result.data['user']['branch_id'] == str(market.pk)
        assert 'hospitality' not in result.data['user']['industry_modules']
        token = Token.objects.get(pk=result.data['token'])
        assert token.user_id == retail_manager.user_id
        assert token.created == original_created
        assert not Token.objects.filter(pk=old.pk).exists()
        assert client.get('/api/v1/auth/me/').status_code == 401
        client.credentials(HTTP_AUTHORIZATION='Token '+token.key)
        assert client.get('/api/v1/hospitality-reservations/').status_code == 404
        assert client.get('/api/v1/auth/me/').data['branch_id'] == str(market.pk)
        back = client.post(path, {'sector': 'hospitality'}, format='json')
        assert back.status_code == 200, back.data
        assert back.data['user']['branch_id'] == str(c['a'].pk)
        assert Token.objects.get(pk=back.data['token']).created == original_created
        client.credentials(HTTP_AUTHORIZATION='Token '+back.data['token'])
        assert client.get('/api/v1/retail-catalogue/').status_code == 404
        assert AuditLog.objects.filter(action='manager_workspace_switched').count() == 2
        assert WorkspaceSwitchSession.objects.count() == 1
        call_command('manager_workspace_link', hotel=hotel_manager.user.username, revoke=True)
        assert client.get('/api/v1/auth/me/').status_code == 401


@pytest.mark.django_db
def test_workspace_link_rejects_unreviewed_or_changed_identity(operational_context):
    from django.core.management import call_command, CommandError
    from apps.accounts.lifecycle import revoke_access

    c = operational_context
    market = Branch.objects.create(name='Workspace Policy Market')
    _, hotel = c['staff']('Financial Manager', 'finance-switch-hotel', c['a'])
    _, retail = c['staff']('Financial Manager', 'finance-switch-retail', market)
    for person in (hotel, retail):
        person.user.first_name = 'Finance'
        person.user.last_name = 'Manager'
        person.user.save(update_fields=['first_name', 'last_name'])
    with override_settings(AXIS_DEPLOYMENT_PROFILE='combined', AXIS_INDUSTRY_MODULES=MODULES,
                           AXIS_COMBINED_BRANCH_SECTORS={str(c['a'].pk): 'hospitality', str(market.pk): 'retail'}):
        with pytest.raises(CommandError):
            call_command('manager_workspace_link', hotel=hotel.user.username, retail=retail.user.username)
        call_command('manager_workspace_link', hotel=hotel.user.username, retail=retail.user.username, confirm_same_person=True)
        client = token_client(hotel)
        switched = client.post('/api/v1/auth/workspaces/', {'sector': 'retail'}, format='json')
        assert switched.status_code == 200, switched.data
        client.credentials(HTTP_AUTHORIZATION='Token '+switched.data['token'])
        # Either connected account's lifecycle invalidates even the other token.
        revoke_access(hotel.user)
        assert client.get('/api/v1/auth/me/').status_code == 401
        client = token_client(hotel)
        retail.user.is_active = False
        retail.user.save(update_fields=['is_active'])
        assert client.get('/api/v1/auth/workspaces/').data['workspaces'] == []
        assert client.post('/api/v1/auth/workspaces/', {'sector': 'retail'}, format='json').status_code == 404
