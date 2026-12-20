"""Initialize a fresh private worker; no changes to existing tenant accounts."""
import getpass
import json
import sys
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand,CommandError
from django.db import connection,transaction
from django.utils import timezone
from apps.accounts.role_templates import sync_client_roles
from apps.audit_logs.services import record_audit
from apps.departments.models import Department,Branch
from apps.employees.models import Employee
from apps.organization.models import Hotel,TenantInstallation
from apps.organization.tenant_binding import expected,verified


def lock_database():
    with connection.cursor() as cur:
        cur.execute('SELECT pg_advisory_xact_lock(781240113)')


class Command(BaseCommand):
    help='Bootstrap an empty, explicitly identified tenant database using private JSON stdin or an interactive terminal.'

    def add_arguments(self,parser):
        parser.add_argument('--interactive',action='store_true')
        parser.add_argument('--company')
        parser.add_argument('--username')

    def handle(self,*args,**options):
        tenant,host,profile=expected()
        if options['interactive']:
            if not options['company'] or not options['username'] or not sys.stdin.isatty():
                raise CommandError('Interactive bootstrap needs a private terminal, company and username.')
            password=getpass.getpass('Temporary administrator password: ')
            if password!=getpass.getpass('Repeat temporary administrator password: '):
                raise CommandError('Passwords do not match.')
            raw=json.dumps({'tenant_id':tenant,'company':options['company'],'username':options['username'],'password':password})
        else:
            if options['company'] or options['username']:
                raise CommandError('Company and username flags require --interactive.')
            raw=sys.stdin.read(8193)
        if len(raw)>8192:raise CommandError('Bootstrap payload too large.')
        try:
            d=json.loads(raw)
            if not isinstance(d,dict) or set(d)!={'tenant_id','company','username','password'}:raise ValueError()
            if d['tenant_id']!=tenant:raise ValueError()
            name=d['company'].strip();username=d['username'].strip();password=d['password']
            if not name or len(name)>150 or not 3<=len(username)<=150 or not 16<=len(password)<=256:raise ValueError()
            UnicodeUsernameValidator()(username)
        except (ValueError,AttributeError,TypeError,ValidationError) as exc:raise CommandError('Invalid tenant bootstrap input.') from exc
        User=get_user_model()
        with transaction.atomic():
            lock_database()
            if TenantInstallation.objects.exists():
                marker=verified()
                if marker.initial_admin_username!=username:raise CommandError('Existing tenant bootstrap identity differs. No account changed.')
                self.stdout.write('Tenant already initialized; no credentials or operational data changed.')
                return
            # Dedicated fresh databases may have migration-created lookup rows,
            # but must never have an organization, branch, user or employee.
            if any(q.exists() for q in (Hotel.objects.all(),Branch.objects.all(),User.objects.all(),Employee.objects.all())):
                raise CommandError('Non-empty operational database. Existing-business adoption requires a separate migration workflow.')
            user=User(username=username,employee_code='AXIS-ADMIN',first_name='Business',last_name='Administrator',is_active=True,is_staff=True,is_superuser=False)
            try:validate_password(password,user=user)
            except ValidationError as exc:raise CommandError('Temporary password does not meet password policy.') from exc
            groups=sync_client_roles()
            user.account_type=User.ACCOUNT_EMPLOYEE
            user.must_change_password=True
            user.temporary_password_expires_at=timezone.now()+timedelta(hours=24)
            user.set_password(password);user.save()
            user.groups.set([groups['System Administrator']])
            company=Hotel.objects.create(name=name,legal_name=name,brand_primary_color='#172C40',brand_secondary_color='#36514B',use_logo_theme=False,created_by=user)
            branch=Branch.objects.create(hotel=company,name='Main Branch',branch_code='MAIN',is_head_office=True,created_by=user)
            department,_=Department.objects.get_or_create(name='Administration',defaults={'created_by':user})
            Employee.objects.create(user=user,branch=branch,department=department,designation='System Administrator',created_by=user)
            marker=TenantInstallation.objects.create(tenant_id=tenant,hostname=host,profile=profile,initial_company_id=company.pk,initial_admin_username=username)
            record_audit(action='tenant_bootstrapped',entity_type='organization.TenantInstallation',entity_id=tenant,actor=user,metadata={'profile':profile,'hostname':host})
        self.stdout.write('Tenant initialized. Administrator must change temporary password before first login.')
