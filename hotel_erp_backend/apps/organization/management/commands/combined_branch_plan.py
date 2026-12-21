"""Print the operator-managed operating-branch mapping without modifying data."""
import json
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from apps.departments.models import Branch
from apps.organization.tenant_binding import verified


class Command(BaseCommand):
    help = 'List existing combined-workspace branches and their configured sectors.'

    def handle(self, *args, **options):
        if getattr(settings, 'AXIS_DEPLOYMENT_PROFILE', '') != 'combined':
            raise CommandError('This command is only available in combined mode.')
        verified()
        mapping = settings.AXIS_COMBINED_BRANCH_SECTORS
        self.stdout.write(json.dumps([
            {'id': str(branch.pk), 'name': branch.name, 'active': branch.is_active,
             'sector': mapping.get(str(branch.pk), 'unclassified')}
            for branch in Branch.objects.order_by('name')
        ], indent=2))
