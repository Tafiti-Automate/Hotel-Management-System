import os

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403,F401

# Do not run an internet-facing installation with the development fallback,
# an empty secret, or a trivially guessable key. Never log the configured value.
_production_secret = os.environ.get("DJANGO_SECRET_KEY", "")
if (
    len(_production_secret) < 50
    or len(set(_production_secret)) < 5
    or _production_secret.startswith("django-insecure-")
):
    raise ImproperlyConfigured("Set a strong DJANGO_SECRET_KEY in production.")
SECRET_KEY = _production_secret
del _production_secret


# ---------------------------------------------------------
# Database
# ---------------------------------------------------------

# Production must always use PostgreSQL/Neon.
if not os.environ.get("DATABASE_URL"):
    raise RuntimeError(
        "DATABASE_URL is required in production. "
        "Add the Neon PostgreSQL connection string to the deployment environment."
    )


DEBUG = False


# ---------------------------------------------------------
# Reverse proxy and HTTPS
# ---------------------------------------------------------

# Vercel, Railway and Northflank terminate HTTPS before forwarding requests to Django.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True


# ---------------------------------------------------------
# Allowed hosts
# ---------------------------------------------------------

# Start with hosts supplied manually through:
# DJANGO_ALLOWED_HOSTS=backend.example.com,another.example.com
ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get(
        "DJANGO_ALLOWED_HOSTS",
        "localhost,127.0.0.1",
    ).split(",")
    if host.strip()
]


# Northflank injects the exact public hostnames assigned to this service.
# Keep host validation enabled; do not allow a wildcard for code.run.
NORTHFLANK_PUBLIC_HOSTS = [
    host.strip()
    for host in os.environ.get("NF_HOSTS", "").split(",")
    if host.strip()
]
for host in NORTHFLANK_PUBLIC_HOSTS:
    if host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(host)


# Support Railway automatically.
RAILWAY_PUBLIC_DOMAIN = os.environ.get(
    "RAILWAY_PUBLIC_DOMAIN",
    "",
).strip()

if RAILWAY_PUBLIC_DOMAIN and RAILWAY_PUBLIC_DOMAIN not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(RAILWAY_PUBLIC_DOMAIN)


# Support Vercel automatically.
# VERCEL_URL normally contains only the hostname, without https://.
VERCEL_URL = os.environ.get("VERCEL_URL", "").strip()

if VERCEL_URL and VERCEL_URL not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(VERCEL_URL)


# Optional permanent production domain supplied manually.
VERCEL_PROJECT_PRODUCTION_URL = os.environ.get(
    "VERCEL_PROJECT_PRODUCTION_URL",
    "",
).strip()

if (
    VERCEL_PROJECT_PRODUCTION_URL
    and VERCEL_PROJECT_PRODUCTION_URL not in ALLOWED_HOSTS
):
    ALLOWED_HOSTS.append(VERCEL_PROJECT_PRODUCTION_URL)


# ---------------------------------------------------------
# CORS
# ---------------------------------------------------------

DEFAULT_FRONTEND_ORIGIN = "https://hotel-management-system-five-livid.vercel.app"

CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "CORS_ALLOWED_ORIGINS",
        DEFAULT_FRONTEND_ORIGIN,
    ).split(",")
    if origin.strip()
]

CORS_URLS_REGEX = r"^/api/.*$"


# ---------------------------------------------------------
# CSRF
# ---------------------------------------------------------

CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "DJANGO_CSRF_TRUSTED_ORIGINS",
        "",
    ).split(",")
    if origin.strip()
]


# Trust the backend's own Northflank HTTPS origins for Django admin.
# The separate frontend origin must still be configured explicitly.
for host in NORTHFLANK_PUBLIC_HOSTS:
    origin = f"https://{host}"
    if origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(origin)


# Trust the Railway public origin automatically.
if RAILWAY_PUBLIC_DOMAIN:
    railway_origin = f"https://{RAILWAY_PUBLIC_DOMAIN}"

    if railway_origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(railway_origin)


# Trust the current Vercel deployment URL automatically.
if VERCEL_URL:
    vercel_origin = f"https://{VERCEL_URL}"

    if vercel_origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(vercel_origin)


# Trust the permanent Vercel production URL automatically.
if VERCEL_PROJECT_PRODUCTION_URL:
    vercel_production_origin = f"https://{VERCEL_PROJECT_PRODUCTION_URL}"

    if vercel_production_origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(vercel_production_origin)



# ---------------------------------------------------------
# Cache-backed durable sessions
# ---------------------------------------------------------

# cached_db keeps the database as the durable source of truth while Redis
# accelerates session reads. If REDIS_URL is omitted, Django still uses the
# database-backed session copy and the cache becomes a safe no-op.
REDIS_URL = os.environ.get("REDIS_URL", "").strip()
if REDIS_URL:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": REDIS_URL,
            "TIMEOUT": 300,
        }
    }
else:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.dummy.DummyCache",
        }
    }

SESSION_ENGINE = "django.contrib.sessions.backends.cached_db"
SESSION_COOKIE_AGE = int(os.environ.get("SESSION_COOKIE_AGE", "14400"))
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_SAVE_EVERY_REQUEST = False
SESSION_COOKIE_NAME = os.environ.get("SESSION_COOKIE_NAME", "__Secure-hotel_session")

# Separate API-token ceilings because the React client currently authenticates
# with DRF tokens rather than relying on the Django session cookie.
AUTH_TOKEN_MAX_AGE_SECONDS = int(os.environ.get("AUTH_TOKEN_MAX_AGE_SECONDS", "14400"))
AUTH_TOKEN_IDLE_TIMEOUT_SECONDS = int(os.environ.get("AUTH_TOKEN_IDLE_TIMEOUT_SECONDS", "1800"))

# Used to HMAC-chain application audit records. Set a dedicated high-entropy
# value in production; SECRET_KEY is retained only as a compatibility fallback.
AUDIT_LOG_HMAC_KEY = os.environ.get("AUDIT_LOG_HMAC_KEY", SECRET_KEY)

# ---------------------------------------------------------
# Production security
# ---------------------------------------------------------

SECURE_SSL_REDIRECT = os.environ.get(
    "DJANGO_SECURE_SSL_REDIRECT",
    "True",
).lower() in {
    "1",
    "true",
    "yes",
}

SECURE_HSTS_SECONDS = int(
    os.environ.get(
        "DJANGO_SECURE_HSTS_SECONDS",
        "31536000",
    )
)

SECURE_HSTS_INCLUDE_SUBDOMAINS = os.environ.get(
    "DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS",
    "True",
).lower() in {
    "1",
    "true",
    "yes",
}

SECURE_HSTS_PRELOAD = os.environ.get(
    "DJANGO_SECURE_HSTS_PRELOAD",
    "True",
).lower() in {
    "1",
    "true",
    "yes",
}

SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"

SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True

SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = False

X_FRAME_OPTIONS = "DENY"


# ---------------------------------------------------------
# Cross-origin cookie settings
# ---------------------------------------------------------

# Required only when the React frontend uses Django session authentication
# across separate frontend and backend domains.
SESSION_COOKIE_SAMESITE = os.environ.get(
    "SESSION_COOKIE_SAMESITE",
    "Lax",
)

CSRF_COOKIE_SAMESITE = os.environ.get(
    "CSRF_COOKIE_SAMESITE",
    "Lax",
)



# Jazzmin/Bootstrap bundles can reference optional source-map files that are
# not shipped in some package builds. CompressedStaticFilesStorage compresses
# and serves those assets without manifest URL rewriting, so collectstatic does
# not fail on missing *.map development files.

# ---------------------------------------------------------
# Persistent uploaded media (Vercel Blob)
# ---------------------------------------------------------
# Vercel serverless functions cannot persist files under /var/task. When a
# Blob store is connected to this backend project, Vercel injects
# BLOB_READ_WRITE_TOKEN and Django stores ImageField/FileField uploads there.
BLOB_READ_WRITE_TOKEN = os.environ.get("BLOB_READ_WRITE_TOKEN", "").strip()
VERCEL_BLOB_CONFIGURED = bool(BLOB_READ_WRITE_TOKEN)

if VERCEL_BLOB_CONFIGURED:
    STORAGES = {
        "default": {
            "BACKEND": "core.storage.VercelBlobStorage",
        },
        "staticfiles": {
            "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
        },
    }
else:
    # Local development keeps the normal writable media directory. Production
    # uploads are rejected by serializer validation when Blob is not configured.
    STORAGES = {
        "default": {
            "BACKEND": "django.core.files.storage.FileSystemStorage",
        },
        "staticfiles": {
            "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
        },
    }
