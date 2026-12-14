"""Dedicated disposable PostgreSQL test service; never use deployment settings."""
import os
from .test import *

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": "axis_ci",
        "USER": "axis_ci",
        "PASSWORD": "axis_ci_local_only",
        "HOST": "127.0.0.1",
        "PORT": "5432",
        "CONN_MAX_AGE": 0,
        "OPTIONS": {"connect_timeout": 5, "options": "-c lock_timeout=10000 -c statement_timeout=30000"},
        "TEST": {"NAME": "test_axis_ci"},
    }
}
if os.environ.get("AXIS_DISPOSABLE_POSTGRES_CI") != "1":
    raise RuntimeError("This settings module is only for the disposable CI database.")
