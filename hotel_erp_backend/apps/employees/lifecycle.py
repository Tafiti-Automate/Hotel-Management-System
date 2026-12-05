"""Immediate, scoped employment transitions. No automatic payroll settlement."""
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from apps.accounts.access_requests import audit, check_actor
from apps.accounts.models import EmployeeAccessRequest
from apps.accounts.lifecycle import revoke_access
from apps.audit_logs.services import record_audit
from apps.departments.models import Branch, Department
from apps.employees.models import Employee, Designation, EmploymentEvent, PayrollProfile, PayrollEntry, SalaryAdvance
from apps.employees.security import require_employee_write_scope, is_system_administrator
from apps.hospitality.models import CashierSession, POSCheck
from apps.inventory.models import StoreKeeperAssignment
from apps.materials_control.models import OutletAssignment

ACTIONS=("suspend_access","transfer","resignation","termination","retirement","rehire")
SEPARATIONS=("resignation","termination","retirement")
PROTECTED={"System Administrator","HR Manager","Payroll Officer","Financial Manager","Financial Controller","General Manager"}

class Transition(serializers.Serializer):
    action=serializers.ChoiceField(choices=ACTIONS)
    effective_date=serializers.DateField()
    reason=serializers.CharField(min_length=12,max_length=500)
    expected_event=serializers.UUIDField(allow_null=True)
    property=serializers.UUIDField(required=False)
    department=serializers.UUIDField(required=False)
    designation_record=serializers.UUIDField(required=False,allow_null=True)
    designation=serializers.CharField(max_length=100,required=False,allow_blank=True)

def latest(employee):
    return employee.employment_events.first()

def state(e,user):
    return {"employment_active":e.is_active,"login_active":user.is_active,
        "property_id":str(e.branch_id or ""),"property":e.branch.name if e.branch_id else "",
        "department_id":str(e.department_id),"department":e.department.name,"designation":e.designation,
        "roles":list(user.groups.order_by("name").values_list("name",flat=True)),
        "outlet_assignments":OutletAssignment.objects.filter(employee=e,is_active=True).count(),
        "store_assignments":StoreKeeperAssignment.objects.filter(employee=e,is_active=True).count()}

def responsibilities(e):
    return {"open_tills":CashierSession.objects.filter(cashier=e,status="open").count(),
        "open_pos_checks":POSCheck.objects.filter(Q(opened_by=e)|Q(assigned_waiter=e),status="open").count(),
        "active_payroll_profile":PayrollProfile.objects.filter(employee=e,is_active=True).exists(),
        "unposted_payroll_entries":PayrollEntry.objects.filter(employee=e).exclude(period__status="posted").count(),
        "outstanding_advances":SalaryAdvance.objects.filter(employee=e,status__in=("draft","approved"),balance__gt=0).count()}

def can_apply(actor,e):
    if actor.pk==e.user_id or e.user.is_superuser:
        return False
    roles=set(e.user.groups.values_list("name",flat=True))
    if "System Administrator" in roles and not actor.is_superuser:return False
    return is_system_administrator(actor) or not bool(roles&PROTECTED)

def event_row(event):
    return {"id":str(event.pk),"action":event.action,"effective_date":event.effective_date.isoformat(),
        "reason":event.reason,"before":event.before,"after":event.after,
        "actor":event.actor.get_full_name() or event.actor.username,"recorded_at":event.recorded_at.isoformat()}

@transaction.atomic
def transition(actor,employee_id,data):
    check_actor(actor)
    if not actor.has_perm("employees.change_employee"):raise PermissionDenied("Employee change permission required.")
    form=Transition(data=data);form.is_valid(raise_exception=True);f=form.validated_data
    if f["effective_date"]!=timezone.localdate():
        raise ValidationError("Only today's effective date is supported. Scheduled and backdated employment changes require a separate workflow.")
    original=Employee.objects.get(pk=employee_id)
    user=get_user_model().objects.select_for_update().get(pk=original.user_id)
    e=Employee.objects.select_for_update().get(pk=employee_id)
    require_employee_write_scope(actor,e.branch)
    if not can_apply(actor,e):raise PermissionDenied("Protected or own accounts require separate authorized review.")
    last=latest(e)
    if (last.pk if last else None)!=f["expected_event"]:
        raise ValidationError("Employment history changed. Refresh the profile before submitting.")
    action=f["action"]
    if action=="rehire" and e.is_active:raise ValidationError("Only inactive employees may be re-employed.")
    if action!="rehire" and not e.is_active:raise ValidationError("This employee is already inactive.")
    if action=="suspend_access" and not user.is_active:
        raise ValidationError("Login access is already disabled.")
    blockers=responsibilities(e)
    if action!="suspend_access":
        if blockers["open_tills"] or blockers["open_pos_checks"]:
            raise ValidationError("Resolve open cashier tills and POS checks before changing employment. Urgent login suspension remains available.")
        if blockers["active_payroll_profile"] or blockers["unposted_payroll_entries"] or blockers["outstanding_advances"]:
            raise ValidationError("Payroll or advance clearance is outstanding. Final pay and mid-period employment allocation are not supported by this workflow. Refer to HR and Finance; do not disable payroll merely to bypass this gate.")
    new_branch=e.branch;new_department=e.department;new_designation=e.designation_record;new_title=e.designation
    if action=="transfer":
        if not f.get("property") or not f.get("department") or not f.get("designation"):
            raise ValidationError("Choose the destination property, department and designation.")
        new_branch=Branch.objects.filter(pk=f["property"],is_active=True).first()
        new_department=Department.objects.filter(pk=f["department"],is_active=True).first()
        if not new_branch or not new_department:raise ValidationError("Choose active employment assignments.")
        require_employee_write_scope(actor,new_branch)
        if e.branch_id!=new_branch.pk and (not e.branch_id or not e.branch.hotel_id or e.branch.hotel_id!=new_branch.hotel_id):
            raise ValidationError("Cross-hotel transfers require a separate historical-data and payroll review.")
        new_designation=None
        if f.get("designation_record"):
            new_designation=Designation.objects.filter(pk=f["designation_record"],department=new_department,is_active=True).first()
            if not new_designation:raise ValidationError("Choose an active designation in the selected department.")
        new_title=new_designation.title if new_designation else f["designation"]
        if (e.branch_id,e.department_id,e.designation_record_id,e.designation)==(new_branch.pk,new_department.pk,getattr(new_designation,"pk",None),new_title):
            raise ValidationError("No employment assignment changed.")
    elif any(key in f for key in ("property","department","designation_record","designation")):
        raise ValidationError("Destination fields are only accepted for a transfer.")
    before=state(e,user)
    # A suspension does not end employment or remove payroll eligibility. Invalidate
    # credentials as well as tokens so old Django sessions cannot resume on reactivation.
    user.is_active=False;user.set_unusable_password();user.must_change_password=False;user.temporary_password_expires_at=None
    user.save(update_fields=["is_active","password","must_change_password","temporary_password_expires_at"])
    if action!="suspend_access":
        user.groups.clear();user.user_permissions.clear()
        OutletAssignment.objects.filter(employee=e,is_active=True).update(is_active=False,is_primary=False)
        StoreKeeperAssignment.objects.filter(employee=e,is_active=True).update(is_active=False)
    if action=="transfer":
        e.branch=new_branch;e.department=new_department;e.designation_record=new_designation;e.designation=new_title
    elif action in SEPARATIONS:e.is_active=False
    elif action=="rehire":e.is_active=True
    e.save(update_fields=["branch","department","designation_record","designation","is_active","updated_at"])
    for request in EmployeeAccessRequest.objects.select_for_update().filter(employee=e,status__in=("pending","approved")):
        request.status="cancelled";request.cancelled_by=actor;request.cancelled_at=timezone.now();request.cancellation_note="Employment/access transition: "+action
        request.save(update_fields=["status","cancelled_by","cancelled_at","cancellation_note"])
        audit(request,actor,"employee_access_cancelled")
    revoke_access(user,actor,"employment_lifecycle_"+action)
    event=EmploymentEvent.objects.create(employee=e,action=action,effective_date=f["effective_date"],reason=f["reason"],before=before,after=state(e,user),actor=actor)
    record_audit(actor=actor,action="employment_transition_applied",entity_type="employees.EmploymentEvent",entity_id=str(event.pk),metadata={"employee_id":str(e.pk),"action":action,"effective_date":str(f["effective_date"])})
    return event_row(event)
