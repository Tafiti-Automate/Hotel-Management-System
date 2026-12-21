"""Strict dedicated-cloud retail configuration (no legacy database fallback)."""
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

DNS = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*\Z')

def validate_cloud_database(env, tenant):
    """Only accept an explicitly named tenant database and matching unique role."""
    if not tenant or not re.fullmatch(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}',tenant):
        raise ValueError('A canonical tenant UUID is required.')
    if env.get('AXIS_DEPLOYMENT_PROFILE') not in ('retail_preview','combined') or env.get('AXIS_RETAIL_ISOLATED_INSTALLATION') != '1':
        raise ValueError('Dedicated retail installation required.')
    if env.get('AXIS_RETAIL_FICTIONAL_DEMO') == '1':
        raise ValueError('The operational cloud profile does not enable fictional demo mode.')
    if env.get('REDIS_URL') or env.get('BLOB_READ_WRITE_TOKEN') or env.get('POS_MOMO_ENABLED','').lower() in ('1','true','yes'):
        raise ValueError('External cache, media and payment providers need separate acceptance.')
    secret=env.get('DJANGO_SECRET_KEY','')
    audit=env.get('AUDIT_LOG_HMAC_KEY','')
    if len(secret)<50 or len(audit)<50 or secret==audit:
        raise ValueError('Use separate strong Django and audit secrets.')
    host=env.get('AXIS_CLOUD_DB_HOST','')
    if not DNS.fullmatch(host) or host in ('localhost','db') or len(host)>253:
        raise ValueError('Set the exact private managed database hostname.')
    name='axis_'+tenant.replace('-','')
    try:
        url=urlsplit(env.get('DATABASE_URL',''))
        valid=(url.scheme=='postgresql' and url.hostname==host and
               unquote(url.username or '')==name and bool(url.password) and
               unquote(url.path)==('/'+name) and not url.query and not url.fragment and
               (url.port is None or 1<=url.port<=65535))
    except ValueError:
        valid=False
    if not valid:
        raise ValueError('DATABASE_URL must target the dedicated tenant database and role; no query overrides.')
    # The provider CA is provisioned by the trusted hosting operator. Require
    # verified TLS, not merely encryption without identity verification.
    ca=Path(env.get('AXIS_DB_SSLROOTCERT',''))
    if not ca.is_absolute() or not ca.is_file():
        raise ValueError('Mount the managed PostgreSQL CA certificate and set AXIS_DB_SSLROOTCERT.')
    return name,str(ca)
