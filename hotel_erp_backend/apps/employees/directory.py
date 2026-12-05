"""Server-paginated HR directory and scoped employee profile read models."""
from django.contrib.auth.models import Group
from django.db.models import Case, When, Value, CharField, Exists, OuterRef, Q, Count
from django.core.paginator import Paginator, EmptyPage
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from apps.accounts.models import EmployeeAccessRequest
from apps.accounts.access_requests import visible, row as request_row, check_actor
from apps.employees.security import is_system_administrator, assigned_branch
from apps.materials_control.models import OutletAssignment

ACCESS_STATES=("enabled","password_setup_pending","temporary_password_expired","requested","approved","suspended","not_provisioned","configuration_required","employment_inactive")
LABELS={"enabled":"Enabled","password_setup_pending":"Password setup pending","temporary_password_expired":"Temporary password expired","requested":"Access requested","approved":"Approved — not provisioned","suspended":"Suspended","not_provisioned":"Not provisioned","configuration_required":"Configuration required","employment_inactive":"Employment inactive"}

class DirectoryFilters(serializers.Serializer):
    search=serializers.CharField(required=False,allow_blank=True,max_length=150)
    property=serializers.UUIDField(required=False)
    department=serializers.UUIDField(required=False)
    employment=serializers.ChoiceField(choices=("all","active","inactive"),default="all")
    access=serializers.ChoiceField(choices=("all",*ACCESS_STATES),default="all")
    page=serializers.IntegerField(min_value=1,max_value=100000,default=1)

def require_directory(user):
    check_actor(user)
    if not user.has_perm("employees.view_employee"):
        raise PermissionDenied("Employee directory permission required.")

def annotated(query):
    requests=EmployeeAccessRequest.objects.filter(employee_id=OuterRef("pk"))
    memberships=Group.objects.filter(user=OuterRef("user_id"))
    return query.annotate(
        has_role=Exists(memberships),
        pending_request=Exists(requests.filter(status="pending")),
        approved_request=Exists(requests.filter(status="approved")),
    ).annotate(access_state=Case(
        When(is_active=False,then=Value("employment_inactive")),
        When(Q(user__is_active=True)&(Q(branch__isnull=True)|Q(branch__is_active=False)|Q(department__is_active=False)|Q(has_role=False)|Q(user__password__startswith="!")|Q(user__password="")),then=Value("configuration_required")),
        When(Q(user__is_active=True,user__must_change_password=True)&(Q(user__temporary_password_expires_at__isnull=True)|Q(user__temporary_password_expires_at__lte=timezone.now())),then=Value("temporary_password_expired")),
        When(user__is_active=True,user__must_change_password=True,then=Value("password_setup_pending")),
        When(user__is_active=True,then=Value("enabled")),
        When(approved_request=True,then=Value("approved")),
        When(pending_request=True,then=Value("requested")),
        When(Q(has_role=True)&~Q(user__password__startswith="!")&~Q(user__password=""),then=Value("suspended")),
        default=Value("not_provisioned"),output_field=CharField()
    ))

def photo(e,request):
    if not e.photo:return ""
    try:return request.build_absolute_uri(e.photo.url)
    except (ValueError,NotImplementedError):return ""

def item(e,request):
    return {"id":str(e.pk),"name":e.user.get_full_name() or e.user.username,
        "employee_code":e.user.employee_code,"photo":photo(e,request),"property":e.branch.name if e.branch_id else "Unassigned",
        "department":e.department.name,"designation":e.designation,"date_joined":e.date_joined.isoformat() if e.date_joined else None,
        "employment":"active" if e.is_active else "inactive","access_state":e.access_state,"access_label":LABELS[e.access_state]}

def response(data):
    result=Response(data);result["Cache-Control"]="no-store";return result

def directory(query,request):
    require_directory(request.user)
    form=DirectoryFilters(data=request.query_params);form.is_valid(raise_exception=True);f=form.validated_data
    scoped=query.order_by()
    # Filter choices include historical properties/department records only inside the actor's scope.
    properties=[{"id":str(x["branch_id"]),"name":x["branch__name"]} for x in scoped.filter(branch__isnull=False).values("branch_id","branch__name").distinct().order_by("branch__name","branch_id")]
    departments=[{"id":str(x["department_id"]),"name":x["department__name"]} for x in scoped.values("department_id","department__name").distinct().order_by("department__name","department_id")]
    q=annotated(scoped)
    if f.get("property"):q=q.filter(branch_id=f["property"])
    if f.get("department"):q=q.filter(department_id=f["department"])
    if f.get("search"):
        for term in f["search"].split():
            q=q.filter(Q(user__first_name__icontains=term)|Q(user__last_name__icontains=term)|Q(user__employee_code__icontains=term)|Q(designation__icontains=term)|Q(department__name__icontains=term))
    if f["employment"]!="all":q=q.filter(is_active=f["employment"]=="active")
    if f["access"]!="all":q=q.filter(access_state=f["access"])
    counts=q.aggregate(total=Count("pk"),active=Count("pk",filter=Q(is_active=True)),enabled=Count("pk",filter=Q(access_state="enabled")),pending=Count("pk",filter=Q(access_state__in=("requested","approved","password_setup_pending","temporary_password_expired"))))
    paginator=Paginator(q.order_by("user__first_name","user__last_name","pk"),25)
    try:page=paginator.page(f["page"])
    except EmptyPage:raise ValidationError({"page":"Page no longer exists. Refresh from page 1."})
    return response({"employees":[item(e,request) for e in page],"summary":[counts],"pagination":[{"page":page.number,"pages":paginator.num_pages,"total":paginator.count}],"properties":properties,"departments":departments,"access_states":[{"id":k,"name":LABELS[k]} for k in ACCESS_STATES]})

def profile(query,request,employee_id):
    require_directory(request.user)
    from rest_framework.exceptions import NotFound
    e=annotated(query).filter(pk=employee_id).first()
    if not e:raise NotFound("Employee not found in your authorized scope.")
    from apps.employees.lifecycle import latest, responsibilities, can_apply, event_row
    current=item(e,request)
    current.update({"first_name":e.user.first_name,"last_name":e.user.last_name,"email":e.user.email,
        "phone":e.contact or e.user.phone,"address":e.address,"gender":e.gender,
        "property_id":str(e.branch_id or ""),"department_id":str(e.department_id),
        "designation_id":str(e.designation_record_id or ""),
        "role":", ".join(e.user.groups.order_by("name").values_list("name",flat=True)) or "Unassigned",
        "username":e.user.username if is_system_administrator(request.user) else "",
        "last_login":e.user.last_login.isoformat() if e.user.last_login else None})
    history=list(visible(request.user).filter(employee=e).order_by("-requested_at")[:51])
    outlets=OutletAssignment.objects.filter(employee=e,is_active=True,outlet__branch_id=e.branch_id,outlet__is_active=True).select_related("outlet").order_by("-is_primary","outlet__name")
    last=latest(e)
    events=list(e.employment_events.select_related("actor")[:51])
    return response({"employee":[current],"access_history":[request_row(r) for r in history[:50]],
        "employment_history":[event_row(event) for event in events[:50]],
        "employment_controls":[{"can_apply":can_apply(request.user,e) and request.user.has_perm("employees.change_employee"),"latest_event":str(last.pk) if last else None,"today":timezone.localdate().isoformat(),"more":len(events)>50,**responsibilities(e)}],
        "outlets":[{"id":str(o.outlet_id),"name":o.outlet.name,"primary":o.is_primary} for o in outlets],
        "history_meta":[{"more":len(history)>50}]})
