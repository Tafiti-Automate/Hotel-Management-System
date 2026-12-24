from django.conf import settings
from django.core.management.base import BaseCommand

from apps.inventory.replenishment import sync_all_replenishment_notifications


class Command(BaseCommand):
    help = "Generate in-app stock replenishment advice for authorized staff; no purchasing transactions."

    def handle(self, *args, **options):
        if not settings.INVENTORY_REPLENISHMENT_ALERTS_ENABLED:
            self.stdout.write("Replenishment alerts disabled for this tenant.")
            return
        count = sync_all_replenishment_notifications()
        self.stdout.write(self.style.SUCCESS(f"Reviewed {count} current recipient alerts (including existing alerts)."))
