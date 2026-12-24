import os
from pathlib import Path
from core.deployment_profile import deployment_profile
from core.product_brand import configured_product_brand
from django.core.exceptions import ImproperlyConfigured
from core.tenant_identity import tenant_identity
from core.industry_modules import configured_modules
from core.combined_workspace import parse_branch_sectors

try:
    AXIS_PRODUCT_BRAND = configured_product_brand(os.environ)
except ValueError as exc:
    raise ImproperlyConfigured(str(exc)) from exc
AXIS_DEPLOYMENT_PROFILE = deployment_profile(os.environ)
AXIS_TENANT_ID, AXIS_TENANT_HOST = tenant_identity(os.environ)
AXIS_INDUSTRY_MODULES = configured_modules(os.environ, AXIS_DEPLOYMENT_PROFILE, AXIS_TENANT_ID)
AXIS_COMBINED_BRANCH_SECTORS = parse_branch_sectors(os.environ, AXIS_DEPLOYMENT_PROFILE)


BASE_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BASE_DIR.parent

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "unsafe-development-secret-key")
DEBUG = os.environ.get("DJANGO_DEBUG", "False").lower() in {"1", "true", "yes"}
ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if host.strip()
]

JAZZMIN_APPS = [
    "jazzmin",
]

DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

THIRD_PARTY_APPS = [
    "corsheaders",
    "rest_framework",
    "rest_framework.authtoken",
    "django_filters",
]

LOCAL_APPS = [
    "apps.accounts",
    "apps.organization",
    "apps.departments",
    "apps.employees",
    "apps.vendors",
    "apps.inventory",
    "apps.procurement",
    "apps.approvals",
    "apps.finance",
    "apps.customers",
    "apps.sales",
    "apps.notifications",
    "apps.reports",
    "apps.audit_logs",
    "apps.materials_control",
    "apps.hospitality",
    "apps.front_office_booking",
    "apps.front_office_billing",
    "apps.front_office_day_close",
]

INSTALLED_APPS = JAZZMIN_APPS + DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

MIDDLEWARE = [
    "core.middleware.tenant_host.TenantHostMiddleware",
    "core.middleware.industry_modules.IndustryModuleMiddleware",
    "core.middleware.request_telemetry.RequestTelemetryMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "core.middleware.account_access.AccountAccessMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "core.middleware.request_id.RequestIDMiddleware",
    "core.middleware.audit_context.AuditRequestContextMiddleware",
]

ROOT_URLCONF = "core.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "core.wsgi.application"
ASGI_APPLICATION = "core.asgi.application"
# Database Configuration
# Local Development  -> SQLite
# Production (Neon)  -> PostgreSQL via DATABASE_URL

if os.environ.get("DATABASE_URL"):
    import dj_database_url

    DATABASES = {
        "default": dj_database_url.parse(
            os.environ["DATABASE_URL"],
            conn_max_age=600,          # Reuse database connections
            conn_health_checks=True,   # Verify connection before reuse
            ssl_require=True,          # Required by Neon
        )
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": os.environ.get(
                "DB_ENGINE",
                "django.db.backends.sqlite3",
            ),
            "NAME": os.environ.get(
                "DB_NAME",
                str(BASE_DIR / "db.sqlite3"),
            ),
            "USER": os.environ.get("DB_USER", ""),
            "PASSWORD": os.environ.get("DB_PASSWORD", ""),
            "HOST": os.environ.get("DB_HOST", ""),
            "PORT": os.environ.get("DB_PORT", ""),
            "CONN_MAX_AGE": 600,
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

AUTH_USER_MODEL = "accounts.User"

LANGUAGE_CODE = "en-us"
TIME_ZONE = os.environ.get("DJANGO_TIME_ZONE", "Africa/Kampala")
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

EMAIL_BACKEND = os.environ.get(
    "EMAIL_BACKEND",
    "django.core.mail.backends.smtp.EmailBackend",
)
EMAIL_HOST = os.environ.get("EMAIL_HOST", "").strip()
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "").strip()
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.environ.get("EMAIL_USE_TLS", "True").lower() in {
    "1", "true", "yes",
}
EMAIL_USE_SSL = os.environ.get("EMAIL_USE_SSL", "False").lower() in {
    "1", "true", "yes",
}
EMAIL_TIMEOUT = int(os.environ.get("EMAIL_TIMEOUT", "20"))
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "procurement@localhost").strip()
PASSWORD_RESET_FRONTEND_URL = os.environ.get("PASSWORD_RESET_FRONTEND_URL", "").strip()
PASSWORD_RESET_TIMEOUT = int(os.environ.get("PASSWORD_RESET_TIMEOUT", "1800"))
PROCUREMENT_MIN_QUOTATIONS = int(os.environ.get("PROCUREMENT_MIN_QUOTATIONS", "3"))
PROCUREMENT_QUOTATION_THRESHOLD = float(
    os.environ.get("PROCUREMENT_QUOTATION_THRESHOLD", "1000000")
)
INVENTORY_EXPIRY_WARNING_DAYS = int(
    os.environ.get("INVENTORY_EXPIRY_WARNING_DAYS", "90")
)

INVENTORY_REPLENISHMENT_ALERTS_ENABLED = os.environ.get(
    "INVENTORY_REPLENISHMENT_ALERTS_ENABLED", ""
).lower() in {"1", "true", "yes"}

INVENTORY_LOSS_ALERTS_ENABLED = os.environ.get(
    "INVENTORY_LOSS_ALERTS_ENABLED", ""
).lower() in {"1", "true", "yes"}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "EXCEPTION_HANDLER": "core.exceptions.api_exception_handler",
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "core.authentication.ExpiringTokenAuthentication",
        "core.authentication.EmploymentSessionAuthentication",
    ],
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_PAGINATION_CLASS": "core.pagination.BoundedPageNumberPagination",
    "PAGE_SIZE": 25,
    "DEFAULT_PERMISSION_CLASSES": [
        "core.permissions.roles.HotelDjangoModelPermissions",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "login": os.environ.get("LOGIN_THROTTLE_RATE", "10/min"),
        "password_reset_request": "5/hour",
        "password_reset_confirm": "10/hour",
        "kitchen_password": "5/min",
    },
}

# Disabled by default; per-outlet, explicitly approved cash pilot JSON.
POS_CASH_SETTLEMENT_CONFIG = os.environ.get("POS_CASH_SETTLEMENT_CONFIG", "")
AXIS_RETAIL_CASH_PILOT = os.environ.get("AXIS_RETAIL_CASH_PILOT", "") == "1"
AXIS_RETAIL_FICTIONAL_DEMO = os.environ.get("AXIS_RETAIL_FICTIONAL_DEMO", "") == "1"
AXIS_RETAIL_FEFO_PILOT = os.environ.get("AXIS_RETAIL_FEFO_PILOT", "") == "1"
AXIS_RETAIL_REFUND_PILOT = os.environ.get("AXIS_RETAIL_REFUND_PILOT", "") == "1"
AXIS_RETAIL_STOCK_RECOVERY = os.environ.get("AXIS_RETAIL_STOCK_RECOVERY", "") == "1"
AXIS_RETAIL_CASH_PAYMENT_METHOD = os.environ.get("AXIS_RETAIL_CASH_PAYMENT_METHOD", "")
HOTEL_PROFITABILITY_MAPPING = os.environ.get("HOTEL_PROFITABILITY_MAPPING", "")
POS_ELECTRONIC_EVIDENCE_OUTLETS = os.environ.get("POS_ELECTRONIC_EVIDENCE_OUTLETS", "")

# Authentication sessions are intentionally short for shared operational terminals.
AUTH_TOKEN_MAX_AGE_SECONDS = int(os.environ.get("AUTH_TOKEN_MAX_AGE_SECONDS", "14400"))
AUTH_TOKEN_IDLE_TIMEOUT_SECONDS = int(os.environ.get("AUTH_TOKEN_IDLE_TIMEOUT_SECONDS", "1800"))

# Django's server-side session settings protect admin/session-authenticated views.
SESSION_COOKIE_AGE = AUTH_TOKEN_MAX_AGE_SECONDS
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_SAVE_EVERY_REQUEST = False

from .jazzmin import JAZZMIN_SETTINGS, JAZZMIN_UI_TWEAKS  # noqa: E402,F401

POS_MOMO_ENABLED = os.environ.get("POS_MOMO_ENABLED", "") == "true"
POS_MOMO_BRANCH = os.environ.get("POS_MOMO_BRANCH", "")
POS_MOMO_OUTLETS = os.environ.get("POS_MOMO_OUTLETS", "")
POS_MOMO_BASE_URL = os.environ.get("POS_MOMO_BASE_URL", "")
POS_MOMO_API_USER = os.environ.get("POS_MOMO_API_USER", "")
POS_MOMO_API_KEY = os.environ.get("POS_MOMO_API_KEY", "")
POS_MOMO_SUBSCRIPTION_KEY = os.environ.get("POS_MOMO_SUBSCRIPTION_KEY", "")

# Opt in after log-volume and retention review. No request payloads are logged.
AXIS_REQUEST_TELEMETRY = os.environ.get("AXIS_REQUEST_TELEMETRY", "").lower() in {"1", "true", "yes"}
AXIS_SLOW_REQUEST_MS = max(1, int(os.environ.get("AXIS_SLOW_REQUEST_MS", "1000")))
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"axis_metrics": {"format": "%(message)s"}},
    "handlers": {"axis_metrics": {"class": "logging.StreamHandler", "formatter": "axis_metrics"}},
    "loggers": {"axis.request_metrics": {"handlers": ["axis_metrics"], "level": "INFO", "propagate": False}},
}
