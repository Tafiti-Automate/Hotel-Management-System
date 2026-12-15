"""Immutable per-worker workspace identity. Never switch databases on request."""
import re
from uuid import UUID
from django.core.exceptions import ImproperlyConfigured

HOST=re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+\Z')

def tenant_identity(env):
    tenant=env.get('AXIS_TENANT_ID','')
    host=env.get('AXIS_TENANT_HOST','')
    if not tenant and not host:return '', ''
    try:
        if str(UUID(tenant))!=tenant:raise ValueError()
    except (ValueError,AttributeError):
        raise ImproperlyConfigured('AXIS_TENANT_ID must be a canonical UUID.')
    if not HOST.fullmatch(host) or len(host)>253:raise ImproperlyConfigured('AXIS_TENANT_HOST must be an exact lowercase DNS hostname.')
    if not env.get('DATABASE_URL','').startswith(('postgresql://','postgres://')):
        raise ImproperlyConfigured('A routed tenant requires a dedicated PostgreSQL database.')
    if len(env.get('DJANGO_SECRET_KEY',''))<50 or len(env.get('AUDIT_LOG_HMAC_KEY',''))<50:
        raise ImproperlyConfigured('A routed tenant requires independent strong secrets.')
    if env.get('DJANGO_ALLOWED_HOSTS','')!=host:
        raise ImproperlyConfigured('A routed tenant must allow only its registered hostname.')
    return tenant,host
