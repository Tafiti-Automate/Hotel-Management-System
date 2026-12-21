"""Fail closed if a newly provisioned worker is pointed at a different database."""
from django.conf import settings
from django.core.management.base import CommandError
from django.db import connection
from apps.organization.models import TenantInstallation


def expected():
    tenant=getattr(settings,'AXIS_TENANT_ID','')
    host=getattr(settings,'AXIS_TENANT_HOST','')
    profile=getattr(settings,'AXIS_DEPLOYMENT_PROFILE','')
    if not tenant or not host or profile not in ('hospitality','retail_preview','combined'):
        raise CommandError('Explicit tenant worker identity is required.')
    if connection.vendor!='postgresql' or connection.settings_dict['NAME']!='axis_'+tenant.replace('-',''):
        raise CommandError('Provisioning requires the dedicated tenant PostgreSQL database name.')
    return tenant,host,profile


def verified():
    tenant,host,profile=expected()
    marker=TenantInstallation.objects.filter(pk=1).first()
    if not marker or (str(marker.tenant_id),marker.hostname,marker.profile)!=(tenant,host,profile):
        raise CommandError('Database tenant binding is missing or mismatched. Do not start this worker.')
    return marker
