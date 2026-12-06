"""One-time destructive demo cleanup, retaining the authentication/access graph."""
from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone
from apps.organization.models import Hotel
from apps.departments.models import Branch, Department
from apps.employees.models import Employee, Designation
from apps.inventory.models import StoreLocation, StoreKeeperAssignment
from apps.materials_control.models import OutletAssignment
from .reseed_operational_data import Command as SnapshotHelper

def fields(obj, names):
    return {name:getattr(obj,name) for name in names}

class Command(BaseCommand):
    help="Clear all hotel operational data, keeping users, hotel name and essential role assignments. No demo seed."
    def add_arguments(self,p):
        p.add_argument("--execute",action="store_true")
        p.add_argument("--confirm",default="")
        p.add_argument("--target-hotel",default="")
        p.add_argument("--accept-permanent-data-loss",action="store_true")

    @transaction.atomic
    def handle(self,*args,**o):
        User=get_user_model()
        hotels=list(Hotel.objects.all()[:2])
        if len(hotels)!=1:
            raise CommandError("Exactly one hotel required.")
        hotel=hotels[0]
        branches=list(Branch.objects.all()[:2])
        if len(branches)!=1 or branches[0].hotel_id!=hotel.pk:
            raise CommandError("Exactly one property belonging to the hotel is required.")
        branch=branches[0]
        users=list(User.objects.order_by("pk"))
        if not any(u.is_superuser and u.is_active for u in users):
            raise CommandError("An active recovery administrator is required.")
        employees=list(Employee.objects.select_related("department","designation_record").order_by("pk"))
        # Retain only existing access dependencies, never invent or widen scope.
        outlets=list(OutletAssignment.objects.all())
        keepers=list(StoreKeeperAssignment.objects.all())
        store_ids={r.outlet_id for r in outlets}|{r.store_id for r in keepers}
        stores=list(StoreLocation.objects.filter(pk__in=store_ids))
        deps={e.department_id for e in employees}
        designations={e.designation_record_id for e in employees if e.designation_record_id}
        records=[
            (Hotel,[fields(hotel,["id","name","is_active"])]),
            (Branch,[fields(branch,["id","hotel_id","name","branch_code","branch_type","is_head_office","is_active"])]),
            (Department,[fields(x,["id","name","is_active"]) for x in Department.objects.filter(pk__in=deps)]),
            (Designation,[fields(x,["id","department_id","title","is_active"]) for x in Designation.objects.filter(pk__in=designations)]),
            (Employee,[fields(x,["id","user_id","department_id","branch_id","designation_record_id","designation","is_active"]) for x in employees]),
            (StoreLocation,[fields(x,["id","branch_id","name","is_active","is_default","is_virtual_transit","enable_menu_planning"]) for x in stores]),
            (StoreKeeperAssignment,[fields(x,["id","store_id","employee_id","is_active"]) for x in keepers]),
            (OutletAssignment,[fields(x,["id","outlet_id","employee_id","is_primary","is_active"]) for x in outlets]),
        ]
        if any(s.branch_id!=branch.pk for s in stores) or any(e.branch_id not in (None,branch.pk) for e in employees):
            raise CommandError("Unexpected property scope; refusing cleanup.")
        retained={model:len(rows) for model,rows in records}
        labels={a.label for a in apps.get_app_configs() if a.name.startswith("apps.")}
        models=[m for m in apps.get_models() if m._meta.app_label in labels and m._meta.managed and not m._meta.proxy and m is not User]
        counts={m._meta.label:m._default_manager.count()-retained.get(m,0) for m in models}
        self.stdout.write(f"Hotel: {hotel.name}; accounts retained: {len(users)}; employee access profiles retained: {len(employees)}.")
        self.stdout.write(f"Application rows to remove: {sum(counts.values())}.")
        for label,n in sorted(counts.items()):
            if n:self.stdout.write(f"  {label}: {n}")
        self.stdout.write("No operational data will be seeded. Authentication sessions are cleared.")
        if not o["execute"]:
            self.stdout.write("DRY RUN ONLY. Nothing changed.")
            return
        if o["target_hotel"]!=hotel.name or o["confirm"]!="CLEAR-HOTEL-OPERATIONS" or not o["accept_permanent_data_loss"]:
            raise CommandError("Require exact hotel name, --confirm CLEAR-HOTEL-OPERATIONS and --accept-permanent-data-loss.")
        helper=SnapshotHelper()
        accounts=helper._snapshot_accounts(users)
        groups=helper._snapshot_groups()
        call_command("flush",interactive=False,verbosity=0)
        helper._restore_accounts(User,accounts,groups)
        for model,rows in records:
            for row in rows:
                model.objects.create(**row)
        for snap in accounts:
            u=User.objects.get(pk=snap["fields"][User._meta.pk.attname])
            if u.password!=snap["fields"]["password"] or u.is_active!=snap["fields"]["is_active"] or u.is_superuser!=snap["fields"]["is_superuser"] or set(u.groups.values_list("name",flat=True))!=set(snap["groups"]) or set(u.user_permissions.values_list("content_type__app_label","codename"))!=set(snap["permissions"]):
                raise CommandError("Account verification failed; transaction rolled back.")
        if User.objects.count()!=len(users) or Hotel.objects.get().name!=hotel.name:
            raise CommandError("User or hotel preservation failed.")
        for m in models:
            if m._default_manager.count()!=retained.get(m,0):
                raise CommandError(f"Unexpected records in {m._meta.label}; transaction rolled back.")
        self.stdout.write(self.style.SUCCESS(f"Cleanup complete: {len(users)} accounts preserved; hotel {hotel.name}; no operational data seeded."))
