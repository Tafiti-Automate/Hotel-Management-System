"""Dedicated single-site LAN installation. Never point this at cloud PostgreSQL."""
import os
from urllib.parse import urlparse
from django.core.exceptions import ImproperlyConfigured

if os.environ.get('AXIS_DEPLOYMENT_PROFILE')!='retail_preview' or os.environ.get('AXIS_RETAIL_ISOLATED_INSTALLATION')!='1':
    raise ImproperlyConfigured('LAN mode is for a dedicated retail installation only.')
db=urlparse(os.environ.get('DATABASE_URL',''))
if db.scheme!='postgresql' or db.hostname!='db' or db.path!='/axis' or not db.password:
    raise ImproperlyConfigured('LAN mode requires the private local PostgreSQL service.')
if len(os.environ.get('DJANGO_SECRET_KEY',''))<50 or len(os.environ.get('AUDIT_LOG_HMAC_KEY',''))<50:
    raise ImproperlyConfigured('Set independent strong local secrets.')
if os.environ.get('BLOB_READ_WRITE_TOKEN') or os.environ.get('POS_MOMO_ENABLED','').lower()=='true':
    raise ImproperlyConfigured('Cloud media and payment providers are not supported in this LAN-only pilot.')

from .prod import *  # noqa: F403,F401,E402

# TLS terminates at the LAN proxy. PostgreSQL is not exposed to the LAN;
# plaintext transport is confined to the isolated Docker database network.
DATABASES['default']['OPTIONS']['sslmode']='disable'
SECURE_SSL_REDIRECT=True
SECURE_HSTS_SECONDS=0  # private CA rollout; not an Internet-facing domain
SECURE_HSTS_INCLUDE_SUBDOMAINS=False
SECURE_HSTS_PRELOAD=False
