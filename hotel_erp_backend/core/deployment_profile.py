"""Deployment-level industry mode. Not a tenant-isolation boundary."""
from django.core.exceptions import ImproperlyConfigured


def deployment_profile(environment):
    profile=environment.get("AXIS_DEPLOYMENT_PROFILE","hospitality").strip().lower()
    if profile not in ("hospitality","retail_preview"):
        raise ImproperlyConfigured("AXIS_DEPLOYMENT_PROFILE must be hospitality or retail_preview.")
    if profile=="retail_preview" and environment.get("AXIS_RETAIL_ISOLATED_INSTALLATION")!="1":
        raise ImproperlyConfigured("Retail preview requires explicit confirmation of a dedicated isolated installation.")
    return profile
