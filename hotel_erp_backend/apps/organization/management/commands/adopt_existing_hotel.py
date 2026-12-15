"""Bind a verified, isolated restored hotel database without reinitializing it."""
import re
from uuid import UUID
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.core.management import call_command
from django.core.management.base import BaseCommand,CommandError
from django.db import transaction
from rest_framework.authtoken.models import Token
from apps.organization.models import Hotel,TenantInstallation
from apps.organization.tenant_binding import expected,verified
from apps.departments.models import Branch
from apps.employees.models import Employee
from apps.audit_logs.services import record_audit
from apps.organization.management.commands.bootstrap_tenant import lock_database


class Command(BaseCommand):
    help='Adopt an isolated, reconciled hotel restore. Never run against live legacy database.'
    def add_arguments(self,parser):
        parser.add_argument('--company-id',required=True)
        parser.add_argument('--admin',required=True)
        parser.add_argument('--reconciliation-sha256',required=True)
        parser.add_argument('--confirm-shadow-only',action='store_true')

    def handle(self,*args,**opts):
        tenant,host,profile=expected()
        if profile!='hospitality' or not opts['confirm_shadow_only']:
            raise CommandError('Explicit hospitality shadow adoption confirmation is required.')
        digest=opts['reconciliation_sha256']
        if not re.fullmatch(r'[0-9a-f]{64}',digest):raise CommandError('Verified reconciliation manifest SHA-256 required.')
        try:company_id=UUID(opts['company_id'])
        except ValueError as exc:raise CommandError('Invalid company identity.') from exc
        with transaction.atomic():
            lock_database()
            if TenantInstallation.objects.exists():
                marker=verified()
                if marker.initial_company_id!=company_id or marker.initial_admin_username!=opts['admin']:
                    raise CommandError('Existing tenant identity differs.')
                self.stdout.write('Already bound; no records changed.')
                return
            if Hotel.objects.count()!=1 or not Hotel.objects.filter(pk=company_id,is_active=True).exists():
                raise CommandError('Exactly one explicitly identified active company is required. Review multi-company data separately.')
            if not Branch.objects.filter(hotel_id=company_id,is_active=True).exists() or Branch.objects.exclude(hotel_id=company_id).exists():
                raise CommandError('All properties must be assigned to the adopting company.')
            user=get_user_model().objects.filter(username=opts['admin'],is_active=True,is_superuser=False,groups__name='System Administrator').first()
            if not user or not Employee.objects.filter(user=user,is_active=True,branch__hotel_id=company_id,branch__is_active=True).exists():
                raise CommandError('Use an existing authorized employee System Administrator. No account will be created or promoted.')
            # Preserve original HMAC key; if verification fails, no writes.
            call_command('verify_audit_chain',stdout=self.stdout)
            TenantInstallation.objects.create(tenant_id=tenant,hostname=host,profile=profile,initial_company_id=company_id,initial_admin_username=user.username)
            # Prevent cloned credentials from authenticating copied sessions.
            # Password hashes, staff accounts, permissions and all operations remain intact.
            tokens=Token.objects.count();sessions=Session.objects.count()
            Token.objects.all().delete();Session.objects.all().delete()
            record_audit(action='tenant_adopted',entity_type='organization.TenantInstallation',entity_id=tenant,actor=user,
                metadata={'profile':profile,'hostname':host,'reconciliation_sha256':digest,'revoked_tokens':tokens,'revoked_sessions':sessions})
            call_command('verify_audit_chain',stdout=self.stdout)
        self.stdout.write('Shadow hotel bound. Fresh login required. Public cutover is not authorized by this command.')
