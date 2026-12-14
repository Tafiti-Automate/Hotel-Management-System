"""Explicit deployment-controlled configuration for a native cash POS pilot."""
import json
from django.conf import settings
from rest_framework.exceptions import ValidationError


def deployment_cash_config(outlet_id):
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


def cash_config(outlet_id):
    cfg=deployment_cash_config(outlet_id)
    if not cfg or cfg.get("use_approved_account_mapping") is not True:
        return cfg
    from apps.inventory.models import StoreLocation
    from apps.finance.operational_mapping import approved_accounts
    outlet=StoreLocation.objects.filter(pk=outlet_id,is_active=True).first()
    if not outlet:
        raise ValidationError("Active property outlet required for POS mapping.")
    accounts=approved_accounts(outlet.branch_id,'pos_cash',outlet.pk)
    if not accounts:
        raise ValidationError("Approved POS account mapping required before settlement.")
    # Preserve all other configuration: tax rates, authorizations, limits,
    # payment method and pilot gates. No enablement from database mappings.
    return {**cfg,"accounts":accounts}
