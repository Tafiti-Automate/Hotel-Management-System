"""Loopback-only, disposable database for real authenticated browser regressions.

Never use this settings module in a deployment. The workflow creates the
unique /tmp directory and writes only synthetic operational data to it.
"""
import os
from pathlib import Path

if os.environ.get("AXIS_DISPOSABLE_BROWSER_CI") != "1":
    raise RuntimeError("This settings module is only for disposable browser CI.")
if os.environ.get("DATABASE_URL") or os.environ.get("AXIS_TENANT_HOST"):
    raise RuntimeError("A deployment database or routed tenant may not be used by browser CI.")

from .test import *
from core.industry_modules import configured_modules

db = Path(os.environ["AXIS_BROWSER_CI_DB"]).resolve()
if db.name != "axis.sqlite3" or db.parent.parent != Path("/tmp") or not db.parent.name.startswith("axis-browser-ci-"):
    raise RuntimeError("Browser CI requires a dedicated /tmp/axis-browser-ci-* directory.")

DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": str(db)}}
AXIS_DEPLOYMENT_PROFILE = "combined"
AXIS_TENANT_ID = "11111111-1111-4111-8111-111111111111"
AXIS_TENANT_HOST = ""  # local Next.js proxy only; routed TLS covered by gateway CI
AXIS_INDUSTRY_MODULES = configured_modules({}, AXIS_DEPLOYMENT_PROFILE, AXIS_TENANT_ID)
AXIS_COMBINED_BRANCH_SECTORS = {
    "22222222-2222-4222-8222-222222222222": "hospitality",
    "33333333-3333-4333-8333-333333333333": "retail",
}
AXIS_RETAIL_CASH_PILOT = False
AXIS_RETAIL_FICTIONAL_DEMO = False
AXIS_RETAIL_REFUND_PILOT = False
AXIS_RETAIL_STOCK_RECOVERY = False
MEDIA_ROOT = str(db.parent / "media")

# All synthetic staff sign in via the same loopback proxy. Seven independent
# browser journeys share its IP and can exceed the production 10/min limit.
# Keep a finite throttle here only; deployment and security tests retain
# their own configured login limits.
REST_FRAMEWORK = {
    **REST_FRAMEWORK,
    "DEFAULT_THROTTLE_RATES": {**REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"], "login": "60/min"},
}
