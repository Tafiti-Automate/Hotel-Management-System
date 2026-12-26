"""Check startup configuration without connecting to a live database."""

import os
from pathlib import Path
import subprocess
import sys

import pytest

BACKEND = Path(__file__).resolve().parents[1]


def production_import(secret):
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("AXIS_", "DJANGO_", "DB_", "AUDIT_"))
    }
    env["DATABASE_URL"] = "postgresql://ci:ci-only@127.0.0.1:5432/axis_ci"
    if secret is not None:
        env["DJANGO_SECRET_KEY"] = secret
    return subprocess.run(
        [sys.executable, "-c", "from core.settings import prod; assert prod.SECRET_KEY"],
        cwd=BACKEND, env=env, capture_output=True, text=True, check=False,
    )


@pytest.mark.parametrize("secret", [None, "", "short", "x" * 64, "django-insecure-" + "abc123" * 12])
def test_production_rejects_missing_or_weak_secret(secret):
    result = production_import(secret)
    assert result.returncode != 0
    assert "Set a strong DJANGO_SECRET_KEY in production." in result.stderr


def test_production_accepts_explicit_strong_secret():
    result = production_import("synthetic-ci-only-key-abcd1234-" * 2)
    assert result.returncode == 0, result.stderr
