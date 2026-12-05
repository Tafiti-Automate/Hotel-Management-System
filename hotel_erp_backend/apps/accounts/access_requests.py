"""HR requests, independent IT review, and explicitly linked account provisioning."""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError, NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.accounts.models import EmployeeAccessRequest
from apps.accounts.lifecycle import approved_roles, employment_allows_access
from apps.accounts.provisioning import provisioning_options
from apps.audit_logs.services import record_audit
from apps.employees.models import Employee
from apps.employees.security import assigned_branch, employee_queryset_for_user, is_system_administrator
User=get_user_model()
OPEN=("pending","approved")

def check_actor(user):
    if not user.is_active or not employment_allows_access(user):
        raise PermissionDenied("Active access required.")
    if is_system_administrator(user):return "it"
    if user.groups.filter(name="HR Manager").exists() and assigned_branch(user):return "hr"
    raise PermissionDenied("Only HR Managers and System Administrators may manage access requests.")

def roles():
    return sorted(approved_roles()-{"System Administrator"})

def targets(user):
    query=employee_queryset_for_user(Employee.objects.select_related("user","branch","department"),user)
    return query.filter(is_active=True,branch__is_active=True,department__is_active=True,user__is_active=False,user__account_type="employee",user__is_superuser=False).exclude(user__groups__name="System Administrator").exclude(user=user)

def visible(user):
    query=EmployeeAccessRequest.objects.select_related("employee__user","property","department","requested_by","reviewed_by","fulfilled_by","cancelled_by")
    if is_system_administrator(user):return query
    branch=assigned_branch(user)
    if not branch:return query.none()
    if branch.hotel_id:return query.filter(property__hotel_id=branch.hotel_id,employee__branch__hotel_id=branch.hotel_id)
    return query.filter(property=branch,employee__branch=branch)

def output(data,status=200):
    result=Response(data,status=status);result["Cache-Control"]="no-store";return result

def name(user):
    return (user.get_full_name() or user.username) if user else ""

def row(r):
    return {"id":str(r.pk),"employee":name(r.employee.user),"employee_code":r.employee.user.employee_code,
        "property":r.property.name,"department":r.department.name,"requested_role":r.requested_role,
        "reason":r.reason,"status":r.status,"requested_by":name(r.requested_by),"requested_at":r.requested_at.isoformat(),
        "reviewed_by":name(r.reviewed_by),"reviewed_at":r.reviewed_at.isoformat() if r.reviewed_at else None,"review_note":r.review_note,
        "fulfilled_by":name(r.fulfilled_by),"fulfilled_at":r.fulfilled_at.isoformat() if r.fulfilled_at else None,
        "cancelled_by":name(r.cancelled_by),"cancelled_at":r.cancelled_at.isoformat() if r.cancelled_at else None,"cancellation_note":r.cancellation_note}

def audit(r,actor,action):
    record_audit(actor=actor,action=action,entity_type="accounts.EmployeeAccessRequest",entity_id=str(r.pk),
        metadata={"employee_id":str(r.employee_id),"property_id":str(r.property_id),"role":r.requested_role,"status":r.status})

def eligible(r,employee,user):
    if (not employee.is_active or not employee.branch_id or not employee.branch.is_active or not employee.department.is_active
        or employee.branch_id!=r.property_id or employee.department_id!=r.department_id or user.is_active
        or user.is_superuser or user.account_type!="employee" or user.groups.filter(name="System Administrator").exists()
        or r.requested_role not in roles()):
        raise ValidationError("Employment, property, department, account or role changed. Cancel this request and submit a fresh one.")

class Submit(serializers.Serializer):
    employee=serializers.UUIDField()
    requested_role=serializers.ChoiceField(choices=[]) # current canonical roles supplied at runtime
    reason=serializers.CharField(min_length=12,max_length=500)
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields["requested_role"].choices=roles()

class Review(serializers.Serializer):
    decision=serializers.ChoiceField(choices=("approved","rejected","cancelled"))
    note=serializers.CharField(min_length=12,max_length=500)

class Fulfill(serializers.Serializer):
    password=serializers.CharField(min_length=12,max_length=256,trim_whitespace=False,write_only=True)
    outlet_ids=serializers.ListField(child=serializers.UUIDField(),max_length=100,required=False)
    primary_outlet_id=serializers.UUIDField(required=False,allow_null=True)

class AccessRequests(APIView):
    permission_classes=[IsAuthenticated]
    def get(self,request):
        mode=check_actor(request.user)
        status=request.query_params.get("status","open")
        if status not in ("open","all","pending","approved","rejected","cancelled","fulfilled"):
            raise ValidationError("Unknown request status.")
        q=visible(request.user)
        if status=="open":q=q.filter(status__in=OPEN)
        elif status!="all":q=q.filter(status=status)
        search=request.query_params.get("search","").strip()
        if len(search)>150:raise ValidationError("Search is too long.")
        if search:q=q.filter(Q(employee__user__first_name__icontains=search)|Q(employee__user__last_name__icontains=search)|Q(employee__user__employee_code__icontains=search)|Q(requested_role__icontains=search))
        records=list(q[:201])
        if len(records)>200:raise ValidationError("More than 200 requests match. Narrow the status or search.")
        return output({"requests":[row(r) for r in records],"roles":[{"name":role} for role in roles()],"capabilities":[{"submit":mode=="hr","review":mode=="it"}]})

    @transaction.atomic
    def post(self,request):
        if check_actor(request.user)!="hr":raise PermissionDenied("HR submits employee access requests; IT reviews them.")
        data=Submit(data=request.data);data.is_valid(raise_exception=True);values=data.validated_data
        target=targets(request.user).filter(pk=values["employee"]).first()
        if not target:raise NotFound("Eligible inactive employee account not found in your hotel.")
        user=User.objects.select_for_update().get(pk=target.user_id)
        employee=targets(request.user).filter(pk=target.pk).first()
        if not employee:raise ValidationError("Employee eligibility changed. Refresh and review.")
        if EmployeeAccessRequest.objects.filter(employee=employee,status__in=OPEN).exists():
            raise ValidationError("An open access request already exists for this employee.")
        r=EmployeeAccessRequest.objects.create(employee=employee,property=employee.branch,department=employee.department,
            requested_role=values["requested_role"],reason=values["reason"],requested_by=request.user)
        audit(r,request.user,"employee_access_requested")
        return output(row(r),201)

class RequestCandidates(APIView):
    permission_classes=[IsAuthenticated]
    def get(self,request):
        if check_actor(request.user)!="hr":raise PermissionDenied("Only HR submits requests.")
        search=request.query_params.get("search","").strip()
        if len(search)>150:raise ValidationError("Search is too long.")
        q=targets(request.user).exclude(access_requests__status__in=OPEN)
        if search:q=q.filter(Q(user__first_name__icontains=search)|Q(user__last_name__icontains=search)|Q(user__employee_code__icontains=search))
        records=list(q.order_by("user__first_name","user__last_name","pk")[:101])
        if len(records)>100:raise ValidationError("More than 100 eligible employees; search by name or employee reference.")
        return output({"employees":[{"id":str(e.pk),"name":name(e.user),"code":e.user.employee_code,"property":e.branch.name,"department":e.department.name} for e in records]})

def locked_request(actor,request_id):
    initial=visible(actor).filter(pk=request_id).first()
    if not initial:raise NotFound("Access request not found.")
    # Same user lock order as account updates and employment changes.
    user=User.objects.select_for_update().get(pk=initial.employee.user_id)
    r=EmployeeAccessRequest.objects.select_for_update().get(pk=initial.pk)
    employee=Employee.objects.select_related("branch","department").get(pk=r.employee_id)
    if not visible(actor).filter(pk=r.pk).exists():raise NotFound("Access request not found.")
    return r,employee,user

class RequestReview(APIView):
    permission_classes=[IsAuthenticated]
    @transaction.atomic
    def post(self,request,request_id):
        mode=check_actor(request.user)
        data=Review(data=request.data);data.is_valid(raise_exception=True);decision=data.validated_data["decision"];note=data.validated_data["note"]
        r,employee,user=locked_request(request.user,request_id)
        if decision=="cancelled":
            if r.status not in OPEN or (mode!="it" and r.requested_by_id!=request.user.pk):
                raise PermissionDenied("Only the requester or IT may cancel an open request.")
            r.status="cancelled";r.cancelled_by=request.user;r.cancelled_at=timezone.now();r.cancellation_note=note
            r.save(update_fields=["status","cancelled_by","cancelled_at","cancellation_note"])
        else:
            if mode!="it" or request.user.pk in (r.requested_by_id,user.pk):raise PermissionDenied("Independent IT review is required.")
            if r.status!="pending":raise ValidationError("Only pending requests can be reviewed.")
            if decision=="approved":eligible(r,employee,user)
            r.status=decision;r.reviewed_by=request.user;r.reviewed_at=timezone.now();r.review_note=note
            r.save(update_fields=["status","reviewed_by","reviewed_at","review_note"])
        audit(r,request.user,"employee_access_"+decision)
        return output(row(r))

class RequestFulfillment(APIView):
    permission_classes=[IsAuthenticated]
    def get(self,request,request_id):
        if check_actor(request.user)!="it":raise PermissionDenied("Only IT provisions access.")
        r=visible(request.user).filter(pk=request_id,status="approved").first()
        if not r:raise NotFound("Approved request not found.")
        options=provisioning_options(r.employee.user)
        return output({"request":[row(r)],"outlets":options["outlets"],"assigned":[{"id":oid,"primary":oid==options["primary_outlet_id"]} for oid in options["assigned_outlet_ids"]],"policy":[{"required":r.requested_role in options["outlet_roles"],"assignable":r.requested_role in options["assignable_roles"]}]})
    @transaction.atomic
    def post(self,request,request_id):
        if check_actor(request.user)!="it":raise PermissionDenied("Only IT provisions access.")
        data=Fulfill(data=request.data);data.is_valid(raise_exception=True)
        r,employee,user=locked_request(request.user,request_id)
        if r.status!="approved":raise ValidationError("An approved, unfulfilled request is required.")
        if request.user.pk in (r.requested_by_id,user.pk) or not r.reviewed_by_id or r.reviewed_by_id in (r.requested_by_id,user.pk):
            raise PermissionDenied("Independent IT approval and provisioning are required.")
        eligible(r,employee,user)
        group=Group.objects.filter(name=r.requested_role).first()
        if not group:raise ValidationError("Approved role is no longer configured.")
        from apps.accounts.serializers import UserSerializer
        payload={"is_active":True,"role":str(group.pk),**data.validated_data}
        serializer=UserSerializer(user,data=payload,partial=True,context={"request":request,"approved_access_request":r.pk})
        serializer.is_valid(raise_exception=True);serializer.save()
        r.status="fulfilled";r.fulfilled_by=request.user;r.fulfilled_at=timezone.now()
        r.save(update_fields=["status","fulfilled_by","fulfilled_at"])
        audit(r,request.user,"employee_access_fulfilled")
        return output(row(r))
