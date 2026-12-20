from django.conf import settings
from django.core.management.base import BaseCommand,CommandError
from django.db import connection
from apps.organization.tenant_binding import verified


class Command(BaseCommand):
    help='Verify the immutable tenant database binding before starting a private worker.'

    def handle(self,*args,**options):
        verified()
        if getattr(settings,'AXIS_CLOUD_RETAIL_WORKER',False):
            with connection.cursor() as cur:
                cur.execute('SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()')
                row=cur.fetchone()
            if not row or not row[0]:raise CommandError('Cloud retail database connection is not TLS protected.')
            if settings.CACHES['default']['LOCATION'] not in connection.introspection.table_names():
                raise CommandError('Retail cache table missing. Run createcachetable in the dedicated database.')
        self.stdout.write('Tenant database binding verified.')
