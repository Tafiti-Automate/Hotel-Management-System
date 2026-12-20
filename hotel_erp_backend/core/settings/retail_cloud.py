"""Single-business hosted retail worker backed by its dedicated managed PostgreSQL."""
import os
from django.core.exceptions import ImproperlyConfigured
from core.tenant_identity import tenant_identity
from core.retail_cloud_config import validate_cloud_database

tenant, host = tenant_identity(os.environ)
try:
    database_name, root_ca = validate_cloud_database(os.environ,tenant)
except ValueError as exc:
    raise ImproperlyConfigured(str(exc)) from exc

from .prod import *  # noqa: F401,F403,E402

# A managed add-on must never silently share the legacy hotel's database,
# host allowlist, cache or media credentials.
if DATABASES['default']['NAME'] != database_name:
    raise ImproperlyConfigured('Resolved database identity is not the configured retail tenant.')
DATABASES['default']['OPTIONS'].update(sslmode='verify-full',sslrootcert=root_ca)
AXIS_CLOUD_RETAIL_WORKER = True
ALLOWED_HOSTS = [host]
CORS_ALLOWED_ORIGINS = ['https://'+host]
CSRF_TRUSTED_ORIGINS = ['https://'+host]
PASSWORD_RESET_FRONTEND_URL = 'https://'+host+'/login'
SECURE_SSL_REDIRECT = True
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False
# Durable per-tenant cache without an extra shared Redis service. Provision
# with createcachetable before starting the worker.
CACHES = {'default':{'BACKEND':'django.core.cache.backends.db.DatabaseCache','LOCATION':'axis_retail_cache','TIMEOUT':300}}
EMAIL_BACKEND = 'django.core.mail.backends.dummy.EmailBackend'
