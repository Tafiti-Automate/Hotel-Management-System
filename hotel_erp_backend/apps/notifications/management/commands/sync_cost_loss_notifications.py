from django.conf import settings
from django.core.management.base import BaseCommand

from apps.materials_control.cost_loss_notifications import sync_all_cost_loss_notifications


class Command(BaseCommand):
    help = "Notify authorized staff about posted physical shortages and waste requiring review."

    def handle(self, *args, **options):
        if not settings.INVENTORY_LOSS_ALERTS_ENABLED:
            self.stdout.write("Cost loss alerts disabled for this tenant.")
            return
        self.stdout.write(f"Reviewed {sync_all_cost_loss_notifications()} current recipient alerts.")
