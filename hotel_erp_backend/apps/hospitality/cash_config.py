"""Explicit deployment-controlled configuration for a native cash POS pilot."""
import json
from django.conf import settings
from rest_framework.exceptions import ValidationError


def cash_config(outlet_id):
    raw = getattr(settings, "POS_CASH_SETTLEMENT_CONFIG", "")
    if not raw:
        return None
    try:
        config = json.loads(raw) if isinstance(raw, str) else raw
        if not isinstance(config, dict):
            raise ValueError
        row = config.get(str(outlet_id))
        if row is None:
            return None
        if not isinstance(row, dict):
            raise ValueError
        return row if row.get("enabled") is True and row.get("native_only") is True else None
    except (ValueError, TypeError):
        raise ValidationError("Invalid POS cash configuration; contact Finance.")
