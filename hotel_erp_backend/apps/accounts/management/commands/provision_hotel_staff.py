"""Provision isolated, branch-scoped staff access with one-time temporary passwords."""
import secrets
import uuid
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.lifecycle import password_check, revoke_access
from apps.audit_logs.models import AuditLog
from apps.audit_logs.services import record_audit
from apps.departments.models import Branch, Department
from apps.employees.models import Employee
from apps.inventory.models import StoreKeeperAssignment, StoreLocation
from apps.materials_control.models import OutletAssignment
from apps.organization.management.commands.bootstrap_tenant import lock_database
from apps.organization.tenant_binding import verified
from core.combined_workspace import branch_sector

ACTION = 'hotel_staff_credentials_created'
PREFIX = 'hotel.staff.'
# Usernames and display names are operational role names, not invented employee identities.
# Deliberately omit System Administrator and never link accounts across workspaces.
ROLES = {
    'manager': ('General Manager', 'Hotel Management'),
    'procurement': ('Procurement Manager', 'Hotel Procurement'),
    'costcontroller': ('Cost Controller', 'Hotel Finance'),
    'finance': ('Financial Manager', 'Hotel Finance'),
    'payables': ('Accounts Payable Clerk', 'Hotel Finance'),
    'storekeeper': ('Store Keeper', 'Hotel Procurement'),
    'receiving': ('Receiving Clerk', 'Hotel Procurement'),
    'hod': ('Department Head', 'Hotel Kitchen supplies'),
    'supervisor': ('Department Supervisor', 'Hotel Kitchen supplies'),
    'hr': ('HR Manager', 'Hotel Human Resources'),
    'payroll': ('Payroll Officer', 'Hotel Human Resources'),
    'frontoffice': ('Front Office Manager', 'Hotel Front Office'),
    'receptionist': ('Receptionist', 'Hotel Front Office'),
    'reservations': ('Reservations Agent', 'Hotel Front Office'),
    'housekeeping': ('Housekeeping Supervisor', 'Hotel Housekeeping supplies'),
    'housekeeper': ('Housekeeper', 'Hotel Housekeeping supplies'),
    'fbmanager': ('F&B Manager', 'Hotel Food and Beverage'),
    'barsupervisor': ('Bar Supervisor', 'Hotel Food and Beverage'),
    'bartender': ('Bartender', 'Hotel Food and Beverage'),
    'waiter': ('Waiter', 'Hotel Food and Beverage'),
    'chef': ('Chef', 'Hotel Kitchen supplies'),
    'cashier': ('Cashier', 'Hotel Food and Beverage'),
    'engineering': ('Engineering Supervisor', 'Hotel Engineering supplies'),
    'laundry': ('Laundry Supervisor', 'Hotel Laundry supplies'),
    'minibar': ('Minibar Supervisor', 'Hotel Housekeeping supplies'),
    'events': ('Banquet & Events Supervisor', 'Hotel Banqueting'),
    'recreation': ('Recreation Supervisor', 'Hotel Recreation'),
}
FOOD_OUTLETS = ('Hotel Kitchen Store', 'Hotel Restaurant', 'Restaurant', 'Main Restaurant')
BAR_OUTLETS = ('Hotel Bar Store', 'Hotel Bar', 'Bar', 'Main Bar')
OUTLETS = {
    'fbmanager': FOOD_OUTLETS + BAR_OUTLETS,
    'waiter': FOOD_OUTLETS + BAR_OUTLETS,
    'cashier': FOOD_OUTLETS + BAR_OUTLETS,
    'chef': FOOD_OUTLETS,
    'barsupervisor': BAR_OUTLETS,
    'bartender': BAR_OUTLETS,
}


def new_password(user):
    password = 'Aa9!' + secrets.token_urlsafe(24)
    password_check(password, user)
    return password


class Command(BaseCommand):
    help = 'Preview or provision isolated Hotel staff logins with unique 24-hour temporary passwords.'

    def add_arguments(self, parser):
        parser.add_argument('--tenant-id', required=True)
        parser.add_argument('--branch-id', required=True)
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--confirm-isolated', action='store_true')
        parser.add_argument('--role', action='append', choices=tuple(ROLES))
        parser.add_argument('--rotate', action='store_true', help='Rotate only explicitly selected accounts created by this command.')

    def handle(self, *args, **options):
        try:
            tenant_id, branch_id = uuid.UUID(options['tenant_id']), uuid.UUID(options['branch_id'])
        except (TypeError, ValueError) as error:
            raise CommandError('Valid tenant and branch UUIDs are required.') from error
        if getattr(settings, 'AXIS_DEPLOYMENT_PROFILE', '') != 'combined':
            raise CommandError('Requires a combined installation.')
        if options['apply'] and not options['confirm_isolated']:
            raise CommandError('Explicit --confirm-isolated required for evaluation accounts.')
        if options['rotate'] and (not options['apply'] or not options['role']):
            raise CommandError('Rotation requires --apply and at least one explicit --role.')
        keys = list(dict.fromkeys(options['role'] or ROLES))
        results, missing_assignments = [], []
        with transaction.atomic():
            if options['apply']:
                lock_database()
            marker = verified()
            if marker.tenant_id != tenant_id or branch_sector(branch_id) != 'hospitality':
                raise CommandError('Tenant mismatch or target is not a registered Hotel branch.')
            branches = Branch.objects.filter(pk=branch_id, hotel_id=marker.initial_company_id, is_active=True)
            branch = (branches.select_for_update() if options['apply'] else branches).first()
            if not branch or branch.name != 'Hotel':
                raise CommandError('Expected the active Hotel branch in the bound company.')
            retail = [str(b.pk) for b in Branch.objects.filter(hotel_id=branch.hotel_id) if branch_sector(b.pk) == 'retail']
            if not AuditLog.objects.filter(action='supermarket_history_seeded', entity_id__in=retail, metadata__synthetic=True).exists():
                raise CommandError('Only the combined evaluation tenant with synthetic supermarket history is supported.')
            groups = {g.name:g for g in Group.objects.filter(name__in=[ROLES[key][0] for key in keys])}
            missing = [ROLES[key][0] for key in keys if ROLES[key][0] not in groups]
            if missing:
                raise CommandError('Required role groups are missing: ' + ', '.join(missing))
            user_model = get_user_model()
            # Check all selected usernames, reserved employee codes and departments before writes.
            checked = []
            for key in keys:
                role, department_name = ROLES[key]
                username = PREFIX + key
                code = 'I3-HOTEL-' + key.upper()
                query = user_model.objects.filter(username=username)
                user = (query.select_for_update() if options['apply'] else query).first()
                if user:
                    employee = getattr(user, 'employee_profile', None)
                    managed = AuditLog.objects.filter(action=ACTION, entity_id=str(user.pk), metadata__branch=str(branch.pk)).exists()
                    if (not managed or not employee or employee.branch_id != branch.pk or user.employee_code != code
                            or user.is_staff or user.is_superuser or not user.is_active or not employee.is_active
                            or set(user.groups.values_list('name', flat=True)) != {role}
                            or user.user_permissions.exists() or employee.department.name != department_name or not employee.department.is_active):
                        raise CommandError(f'Reserved username {username} is not an unchanged managed Hotel account; nothing changed.')
                elif user_model.objects.filter(employee_code=code).exists():
                    raise CommandError(f'Reserved employee code {code} already exists; nothing changed.')
                elif options['rotate']:
                    raise CommandError(f'Cannot rotate missing managed account {username}.')
                if Department.objects.filter(name=department_name, is_active=False).exists():
                    raise CommandError(f'Inactive department {department_name}; nothing changed.')
                checked.append((key, role, department_name, username, code, user))
            if not options['apply']:
                self.stdout.write(f'PREVIEW ONLY: {branch.name}; {len(checked)} staff roles.')
                for _, role, _, username, _, user in checked:
                    self.stdout.write(f'{username:35} {role:32} {"Preserve" if user else "Create"}')
                return
            for key, role, department_name, username, code, user in checked:
                created = user is None
                if created:
                    department, _ = Department.objects.get_or_create(name=department_name)
                    first_name, _, last_name = role.partition(' ')
                    user = user_model(username=username, employee_code=code, first_name=first_name,
                        last_name=last_name, is_active=True, is_staff=False, is_superuser=False,
                        must_change_password=True, temporary_password_expires_at=timezone.now()+timedelta(hours=24))
                    password = new_password(user)
                    user.set_password(password)
                    user.save(force_insert=True)
                    user.groups.add(groups[role])
                    employee = Employee.objects.create(user=user, department=department, branch=branch,
                        designation=role, is_active=True, date_joined=timezone.localdate())
                    record_audit(action=ACTION, entity_type='accounts.User', entity_id=str(user.pk),
                        metadata={'branch':str(branch.pk), 'role':role, 'purpose':'isolated workflow evaluation'})
                else:
                    employee = user.employee_profile
                    password = None
                    if options['rotate']:
                        password = new_password(user)
                        user.set_password(password)
                        user.must_change_password = True
                        user.temporary_password_expires_at = timezone.now()+timedelta(hours=24)
                        user.save(update_fields=('password','must_change_password','temporary_password_expires_at'))
                        revoke_access(user, action='hotel_staff_temporary_password_rotated')
                # Assignment only to this branch. Preserve pre-existing assignment state on rerun.
                stores = StoreLocation.objects.filter(branch=branch, is_active=True, is_virtual_transit=False)
                if key == 'storekeeper':
                    if not stores.exists():
                        missing_assignments.append(f'{username}: no active stores')
                    for store in stores:
                        StoreKeeperAssignment.objects.get_or_create(store=store, employee=employee, defaults={'is_active':True})
                if key in OUTLETS:
                    outlets = stores.filter(name__in=OUTLETS[key]).order_by('name','pk')
                    if not outlets.exists():
                        missing_assignments.append(f'{username}: no matching food/beverage outlet; rerun after history import')
                    for outlet in outlets:
                        OutletAssignment.objects.get_or_create(employee=employee, outlet=outlet, defaults={'is_active':True})
                results.append((username,role,department_name,password))
        # Reveal secrets once, only after the complete transaction has committed.
        self.stdout.write(self.style.SUCCESS('I3 SOLUTIONS - HOTEL STAFF ACCESS'))
        self.stdout.write('New temporary passwords expire after 24 hours. Change them on first login.')
        for username, role, department, password in results:
            self.stdout.write(f'Username: {username}\nRole: {role}\nDepartment: {department}\nPassword: {password or "UNCHANGED (not displayed)"}\n' + '-'*60)
        for warning in missing_assignments:
            self.stdout.write(self.style.WARNING(warning))
        self.stdout.write('Store the passwords privately. Existing non-managed accounts and supermarket users were not modified.')
