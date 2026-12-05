"""Read-only production release check. Does not change users or employee records."""
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.cache.backends.dummy import DummyCache
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count
from django.db.models.functions import Lower
from apps.accounts.lifecycle import employment_allows_access
from apps.accounts.provisioning import OUTLET_ROLES,current,choices
from apps.inventory.models import StoreKeeperAssignment
from django.utils import timezone
import json

class Command(BaseCommand):
    help="Audit login and employee access configuration; no employee mutations."

    def add_arguments(self,parser):
        parser.add_argument("--strict",action="store_true")

    def handle(self,*args,**options):
        User=get_user_model()
        counts={"active_without_usable_password":0,"inactive_employment_or_property":0,"unlinked_employee_accounts":0,"missing_role":0,"multiple_roles":0,"missing_outlet_or_primary":0,"missing_store":0,"expired_temporary_password":0}
        for user in User.objects.filter(is_active=True).select_related("employee_profile__branch","employee_profile__department"):
            if user.is_superuser:continue
            if not user.has_usable_password():counts["active_without_usable_password"]+=1
            if not employment_allows_access(user):counts["inactive_employment_or_property"]+=1
            e=getattr(user,"employee_profile",None)
            if user.account_type=="employee" and not e:counts["unlinked_employee_accounts"]+=1
            roles=list(user.groups.values_list("name",flat=True))
            if not roles:counts["missing_role"]+=1
            if len(roles)>1:counts["multiple_roles"]+=1
            if any(role in OUTLET_ROLES for role in roles):
                eligible=set(choices(e).values_list("pk",flat=True))
                assignments=[a for a in current(e) if a.outlet_id in eligible]
                if not assignments or sum(a.is_primary for a in assignments)!=1:counts["missing_outlet_or_primary"]+=1
            if "Store Keeper" in roles and (not e or not StoreKeeperAssignment.objects.filter(employee=e,is_active=True,store__is_active=True,store__branch_id=e.branch_id).exists()):counts["missing_store"]+=1
            if user.must_change_password and (not user.temporary_password_expires_at or user.temporary_password_expires_at<=timezone.now()):counts["expired_temporary_password"]+=1
        counts["duplicate_recovery_email_groups"]=User.objects.exclude(email="").annotate(normalized=Lower("email")).values("normalized").annotate(n=Count("pk")).filter(n__gt=1).count()
        counts["shared_cache_missing"]=int(isinstance(cache, DummyCache) or not cache.__class__.__module__.startswith("django.core.cache.backends.redis"))
        self.stdout.write(json.dumps(counts,sort_keys=True))
        if options["strict"] and any(counts.values()):
            raise CommandError("Employee access release check found unresolved configuration issues. Review counts before deployment.")
