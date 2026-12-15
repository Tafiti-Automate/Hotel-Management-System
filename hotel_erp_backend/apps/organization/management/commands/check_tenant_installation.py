from django.core.management.base import BaseCommand
from apps.organization.tenant_binding import verified


class Command(BaseCommand):
    help='Verify the immutable tenant database binding before starting a private worker.'

    def handle(self,*args,**options):
        verified()
        self.stdout.write('Tenant database binding verified.')
