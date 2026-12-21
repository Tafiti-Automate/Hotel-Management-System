from django.conf import settings
from django.core.management.base import BaseCommand,CommandError
from django.db import connection
from apps.organization.tenant_binding import verified


class Command(BaseCommand):
    help='Verify the immutable tenant database binding before starting a private worker.'

    def handle(self,*args,**options):
        verified()
        if getattr(settings, 'AXIS_DEPLOYMENT_PROFILE', '') == 'combined':
            from core.combined_workspace import branch_sector
            from apps.departments.models import Branch
            from apps.hospitality.models import Room, RoomType, Reservation, POSCheck
            from apps.inventory.models import RetailOffer
            from apps.sales.models import RetailTill
            mapping = settings.AXIS_COMBINED_BRANCH_SECTORS
            existing = {str(pk) for pk in Branch.objects.values_list('pk', flat=True)}
            if set(mapping) - existing:
                raise CommandError('Combined sector configuration references an unknown branch.')
            for model in (Room, RoomType, Reservation, POSCheck):
                if any(branch_sector(pk) != 'hospitality' for pk in model.objects.values_list('branch_id', flat=True).distinct()):
                    raise CommandError('Existing hotel records conflict with the combined branch-sector configuration.')
            for model in (RetailOffer, RetailTill):
                if any(branch_sector(pk) != 'retail' for pk in model.objects.values_list('store__branch_id', flat=True).distinct()):
                    raise CommandError('Existing retail records conflict with the combined branch-sector configuration.')
        if getattr(settings,'AXIS_CLOUD_RETAIL_WORKER',False):
            with connection.cursor() as cur:
                cur.execute('SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()')
                row=cur.fetchone()
            if not row or not row[0]:raise CommandError('Cloud retail database connection is not TLS protected.')
            if settings.CACHES['default']['LOCATION'] not in connection.introspection.table_names():
                raise CommandError('Retail cache table missing. Run createcachetable in the dedicated database.')
        self.stdout.write('Tenant database binding verified.')
