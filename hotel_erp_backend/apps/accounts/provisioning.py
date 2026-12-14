"""Role-aware provisioning reuses canonical property outlet assignments."""
from django.db import transaction
from rest_framework.exceptions import ValidationError
from apps.inventory.models import StoreLocation
from apps.materials_control.models import OutletAssignment
from apps.hospitality.models import CashierSession
from apps.audit_logs.services import record_audit

OUTLET_ROLES={"Bartender","Waiter","Cashier","Bar Supervisor","Chef","F&B Manager","Minibar Supervisor"}
ASSIGNABLE_ROLES=OUTLET_ROLES|{"Department Supervisor"}

def current(employee):
    if not employee:return []
    return list(OutletAssignment.objects.filter(employee=employee,is_active=True).select_related("outlet").order_by("outlet__name","outlet_id"))

def choices(employee):
    if not employee or not employee.branch_id or not employee.branch.is_active:return StoreLocation.objects.none()
    return StoreLocation.objects.filter(branch_id=employee.branch_id,is_active=True,is_virtual_transit=False).order_by("name","pk")

def provisioning_options(user):
    employee=getattr(user,"employee_profile",None)
    assigned=current(employee)
    return {"property":employee.branch.name if employee and employee.branch_id else "",
            "property_id":str(employee.branch_id) if employee and employee.branch_id else "",
            "outlets":[{"id":str(o.pk),"name":o.name} for o in choices(employee)],
            "assigned_outlet_ids":[str(x.outlet_id) for x in assigned],
            "primary_outlet_id":str(next((x.outlet_id for x in assigned if x.is_primary),"")),
            "outlet_roles":sorted(OUTLET_ROLES),"assignable_roles":sorted(ASSIGNABLE_ROLES)}

def validate_assignment(user,role,active,attrs):
    employee=getattr(user,"employee_profile",None)
    old_role=user.groups.first().name if user and user.groups.exists() else ""
    changed_role=old_role!=role
    explicit="outlet_ids" in attrs or "primary_outlet_id" in attrs
    old=current(employee)
    if not employee:
        if explicit:raise ValidationError({"outlet_ids":"Only linked employees can be assigned outlets."})
        return
    if not explicit and not changed_role and not (active and not user.is_active):
        return
    if explicit and ("outlet_ids" not in attrs or "primary_outlet_id" not in attrs):
        raise ValidationError({"outlet_ids":"Supply both outlet_ids and primary_outlet_id."})
    if explicit:
        ids=attrs["outlet_ids"];primary=attrs["primary_outlet_id"]
        if len(ids)!=len(set(ids)):
            raise ValidationError({"outlet_ids":"Duplicate outlets are not allowed."})
        if set(choices(employee).filter(pk__in=ids).values_list("pk",flat=True))!=set(ids):
            raise ValidationError({"outlet_ids":"All outlets must be active, non-transit and in the employee's property."})
        if (ids and primary not in ids) or (not ids and primary is not None):
            raise ValidationError({"primary_outlet_id":"Select one primary outlet from the assigned outlets."})
        if ids and role not in ASSIGNABLE_ROLES:
            raise ValidationError({"outlet_ids":"This role does not use operational outlet assignments."})
    else:
        ids=[x.outlet_id for x in old if x.outlet.branch_id==employee.branch_id and x.outlet.is_active and not x.outlet.is_virtual_transit]
        primary=next((x.outlet_id for x in old if x.is_primary and x.outlet_id in ids),None)
        if changed_role and old:
            raise ValidationError({"outlet_ids":"Explicitly confirm outlet assignments when changing roles."})
    if active and role in OUTLET_ROLES and (not ids or primary not in ids):
        raise ValidationError({"outlet_ids":"This role requires an authorized outlet and primary outlet before activation."})
    if CashierSession.objects.filter(cashier=employee,status="open").exists():
        if changed_role or any(x.outlet_id not in ids for x in old):
            raise ValidationError({"outlet_ids":"Close or reconcile the cashier's open till before changing role or removing outlet access."})

@transaction.atomic
def apply_assignment(user,ids,primary,actor):
    employee=getattr(user,"employee_profile",None)
    if not employee:return
    before=[{"outlet":str(x.outlet_id),"primary":x.is_primary} for x in current(employee)]
    OutletAssignment.objects.filter(employee=employee,is_active=True).exclude(outlet_id__in=ids).update(is_active=False,is_primary=False)
    for oid in ids:
        OutletAssignment.objects.update_or_create(employee=employee,outlet_id=oid,defaults={"is_active":True,"is_primary":oid==primary})
    after=[{"outlet":str(x.outlet_id),"primary":x.is_primary} for x in current(employee)]
    if before!=after:
        record_audit(actor=actor,action="account_outlet_assignments_changed",entity_type="accounts.User",entity_id=str(user.pk),metadata={"previous":before,"current":after})
