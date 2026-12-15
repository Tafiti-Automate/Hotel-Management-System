"""Managed PostgreSQL hotel adoption, distinct from the legacy deployment.

Intended for an isolated shadow database, not for a live source database.
"""
import os
from urllib.parse import urlparse
from django.core.exceptions import ImproperlyConfigured
from core.tenant_identity import tenant_identity

tenant,host=tenant_identity(os.environ)
db=urlparse(os.environ.get('DATABASE_URL',''))
if not tenant or os.environ.get('AXIS_DEPLOYMENT_PROFILE','hospitality')!='hospitality' or db.path!='/axis_'+tenant.replace('-',''):
    raise ImproperlyConfigured('Adopted hotel requires its dedicated tenant PostgreSQL database.')
if os.environ.get('REDIS_URL') or os.environ.get('BLOB_READ_WRITE_TOKEN') or os.environ.get('POS_MOMO_ENABLED','').lower() in ('1','true','yes'):
    raise ImproperlyConfigured('Shadow hotel cannot share external cache, media or payment providers.')
from .prod import *  # noqa: F401,F403,E402

EMAIL_BACKEND='django.core.mail.backends.dummy.EmailBackend'
