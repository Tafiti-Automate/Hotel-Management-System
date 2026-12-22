"""Single-business hosted retail worker backed by its dedicated managed PostgreSQL."""
import os
from django.core.exceptions import ImproperlyConfigured
from core.tenant_identity import tenant_identity
from core.retail_cloud_config import validate_cloud_database

# Keep validated identity private: .prod exports its public-host loop variable.
_tenant_id, _tenant_hostname = tenant_identity(os.environ)
try:
    _database_name, _root_ca = validate_cloud_database(os.environ, _tenant_id)
except ValueError as exc:
    raise ImproperlyConfigured(str(exc)) from exc

from .prod import *  # noqa: F401,F403,E402

# A managed add-on must never silently share the legacy hotel's database,
# host allowlist, cache or media credentials.
if DATABASES['default']['NAME'] != _database_name:
    raise ImproperlyConfigured('Resolved database identity is not the configured retail tenant.')
DATABASES['default']['OPTIONS'].update(sslmode='verify-full',sslrootcert=_root_ca)
AXIS_CLOUD_RETAIL_WORKER = True
ALLOWED_HOSTS = [_tenant_hostname]
CORS_ALLOWED_ORIGINS = ['https://'+_tenant_hostname]
CSRF_TRUSTED_ORIGINS = ['https://'+_tenant_hostname]
PASSWORD_RESET_FRONTEND_URL = 'https://'+_tenant_hostname+'/login'
SECURE_SSL_REDIRECT = True
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False
# Durable per-tenant cache without an extra shared Redis service. Provision
# with createcachetable before starting the worker.
CACHES = {'default':{'BACKEND':'django.core.cache.backends.db.DatabaseCache','LOCATION':'axis_retail_cache','TIMEOUT':300}}
EMAIL_BACKEND = 'django.core.mail.backends.dummy.EmailBackend'
