"""Deployment-level industry mode. Not a tenant-isolation boundary."""
from django.core.exceptions import ImproperlyConfigured


def deployment_profile(environment):
    profile=environment.get("AXIS_DEPLOYMENT_PROFILE","hospitality").strip().lower()
    if profile not in ("hospitality","retail_preview"):
        raise ImproperlyConfigured("AXIS_DEPLOYMENT_PROFILE must be hospitality or retail_preview.")
    if profile=="retail_preview" and environment.get("AXIS_RETAIL_ISOLATED_INSTALLATION")!="1":
        raise ImproperlyConfigured("Retail preview requires explicit confirmation of a dedicated isolated installation.")
    if profile=='retail_preview' and environment.get('AXIS_RETAIL_CASH_PILOT')=='1':
        if environment.get('AXIS_RETAIL_FISCAL_POLICY') not in ('internal_test','non_fiscal_confirmed'):
            raise ImproperlyConfigured('Retail cash pilot requires documented fiscal policy: internal_test or non_fiscal_confirmed. EFRIS-required live selling is not supported.')
    return profile
