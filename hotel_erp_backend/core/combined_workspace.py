"""Branch-scoped industry entitlements within an explicitly bound combined tenant."""
import json
from uuid import UUID

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from core.industry_modules import required_module


def parse_branch_sectors(env, profile):
    raw = env.get('AXIS_COMBINED_BRANCH_SECTORS', '{}')
    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('Duplicate branch')
            result[key] = value
        return result
    try:
        if len(raw) > 65536:
            raise ValueError('Mapping too large')
        mapping = json.loads(raw, object_pairs_hook=unique_pairs)
        if not isinstance(mapping, dict):
            raise ValueError('Expected object')
        for key, value in mapping.items():
            if str(UUID(key)) != key or value not in ('hospitality', 'retail'):
                raise ValueError('Invalid branch or sector')
    except (ValueError, TypeError, AttributeError) as error:
        raise ImproperlyConfigured('AXIS_COMBINED_BRANCH_SECTORS must map unique canonical branch UUIDs to hospitality or retail.') from error
    if mapping and profile != 'combined':
        raise ImproperlyConfigured('Branch-sector mappings are only valid for combined installations.')
    return mapping


def branch_sector(branch_id):
    return getattr(settings, 'AXIS_COMBINED_BRANCH_SECTORS', {}).get(str(branch_id))


def effective_modules(user):
    configured = getattr(settings, 'AXIS_INDUSTRY_MODULES', None)
    if getattr(settings, 'AXIS_DEPLOYMENT_PROFILE', '') != 'combined':
        return configured
    modules = configured or ('core',)
    # Technical administrators retain shared setup duties, not trading powers.
    if not user or not user.is_authenticated or not user.is_active or user.is_superuser:
        return ('core',)
    from apps.accounts.serializers import TECHNICAL_ROLE_NAMES
    if any(name.lower() in TECHNICAL_ROLE_NAMES for name in user.groups.values_list('name', flat=True)):
        return ('core',)
    employee = getattr(user, 'employee_profile', None)
    if not employee or not employee.is_active or not employee.branch_id or not employee.branch.is_active or not employee.department.is_active:
        return ('core',)
    sector = branch_sector(employee.branch_id)
    return tuple(module for module in modules if module == 'core' or
                 (sector == 'hospitality' and module == 'hospitality') or
                 (sector == 'retail' and module.startswith('retail_')))


def require_user_module(user, path):
    if getattr(settings, 'AXIS_DEPLOYMENT_PROFILE', '') != 'combined':
        return
    module = required_module(path)
    if module and module not in effective_modules(user):
        from rest_framework.exceptions import NotFound
        raise NotFound('This module is not enabled for your operating branch.')


def require_branch_sector(branch_id, sector):
    if getattr(settings, 'AXIS_DEPLOYMENT_PROFILE', '') == 'combined' and branch_sector(branch_id) != sector:
        from rest_framework.exceptions import NotFound
        raise NotFound('This module is not enabled for your operating branch.')
