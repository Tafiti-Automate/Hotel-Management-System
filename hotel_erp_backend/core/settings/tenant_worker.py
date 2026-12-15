"""Settings for a new provider-managed Docker tenant; no cloud DB fallback."""
import os
from urllib.parse import urlparse
from django.core.exceptions import ImproperlyConfigured
from core.tenant_identity import tenant_identity

tenant,host=tenant_identity(os.environ)
db=urlparse(os.environ.get('DATABASE_URL',''))
if not tenant or db.scheme!='postgresql' or db.hostname!='db' or db.username!='axis' or db.path!='/axis_'+tenant.replace('-','') or not db.password:
    raise ImproperlyConfigured('Private worker requires its own local PostgreSQL service and tenant-specific database.')
if os.environ.get('REDIS_URL') or os.environ.get('BLOB_READ_WRITE_TOKEN') or os.environ.get('POS_MOMO_ENABLED','').lower() in ('1','true','yes'):
    raise ImproperlyConfigured('Shared cache, media and payment providers are not permitted in this provisioning profile.')
from .prod import *  # noqa: F401,F403,E402

DATABASES['default']['OPTIONS']['sslmode']='disable'
SECURE_HSTS_INCLUDE_SUBDOMAINS=False
SECURE_HSTS_PRELOAD=False
EMAIL_BACKEND='django.core.mail.backends.dummy.EmailBackend'
