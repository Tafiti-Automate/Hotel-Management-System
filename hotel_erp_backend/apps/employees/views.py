from django.db import transaction
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import UploadedFile
from rest_framework import serializers
import hashlib
import json
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.decorators import action
from rest_framework.response import Response
from apps.departments.models import Branch, Department
from django.contrib.auth.models import Group
from apps.employees.security import assigned_branch
from rest_framework.viewsets import ModelViewSet

from apps.employees.models import Designation, Employee
from apps.employees.serializers import DesignationSerializer, EmployeeSerializer
from apps.employees.security import (
    employee_queryset_for_user, is_system_administrator, require_employee_write_scope,
)
from core.mixins.viewsets import CreatedByModelMixin


PROTECTED_ACCOUNT_ROLES = frozenset({
    'System Administrator', 'HR Manager', 'Payroll Officer',
    'Financial Manager', 'Financial Controller', 'General Manager',
})


class EmployeeViewSet(CreatedByModelMixin, ModelViewSet):
    parser_classes = (JSONParser, FormParser, MultiPartParser)
    queryset = Employee.objects.select_related("user", "department", "branch", "designation_record")
    serializer_class = EmployeeSerializer
    filterset_fields = ("department", "branch", "designation_record", "is_active")
    search_fields = (
        "user__username",
        "user__employee_code",
        "user__first_name",
        "user__last_name",
        "designation",
        "department__name",
    )
    ordering_fields = ("designation", "created_at", "department__name")

    def get_queryset(self):
        return employee_queryset_for_user(super().get_queryset(), self.request.user)

    @action(detail=False,methods=["get"],url_path="directory")
    def directory(self,request):
        from apps.employees.directory import directory
        return directory(self.get_queryset(),request)

    @action(detail=True,methods=["get"],url_path="profile")
    def profile(self,request,pk=None):
        from apps.employees.directory import profile
        # Resolve the ordinary scoped object first, including the UUID lookup.
        employee=self.get_object()
        return profile(self.get_queryset(),request,employee.pk)

    @action(detail=True,methods=["post"],url_path="employment-transition")
    def employment_transition(self,request,pk=None):
        from apps.employees.lifecycle import transition
        employee=self.get_object()
        result=Response(transition(request.user,employee.pk,request.data))
        result["Cache-Control"]="no-store"
        return result

    @action(detail=False,methods=["get"],url_path="registration-options")
    def registration_options(self,request):
        actor=request.user
        admin=is_system_administrator(actor)
        home=assigned_branch(actor)
        if not actor.is_active or (not admin and (not home or not actor.groups.filter(name="HR Manager").exists())):
            raise PermissionDenied("Only HR and IT can register employees.")
        properties=Branch.objects.filter(is_active=True)
        if not admin:
            properties=properties.filter(hotel_id=home.hotel_id) if home.hotel_id else properties.filter(pk=home.pk)
        departments=Department.objects.filter(is_active=True)
        designations=Designation.objects.filter(is_active=True,department__is_active=True)
        from apps.accounts.access_requests import roles
        configured=set(Group.objects.filter(name__in=roles()).values_list("name",flat=True))
        result=Response({
            "properties":[{"id":str(b.pk),"name":b.name,"hotel":b.hotel.name if b.hotel_id else ""} for b in properties.select_related("hotel").order_by("name","pk")],
            "departments":[{"id":str(d.pk),"name":d.name} for d in departments.order_by("name","pk")],
            "designations":[{"id":str(d.pk),"department":str(d.department_id),"title":d.title} for d in designations.order_by("title","pk")],
            "roles":[{"name":r} for r in sorted(configured)] if not admin else [],
        })
        result["Cache-Control"]="no-store"
        return result

    @transaction.atomic
    def create(self,request,*args,**kwargs):
        data=request.data.copy()
        raw_key=data.pop("registration_key",None)
        if isinstance(raw_key,list):raw_key=raw_key[0] if len(raw_key)==1 else None
        if raw_key is None:
            return super().create(request,*args,**kwargs)
        key=serializers.UUIDField().run_validation(raw_key)
        # Lock the registering operator, serializing same-actor retries on PostgreSQL.
        actor=get_user_model().objects.select_for_update().get(pk=request.user.pk)
        if not actor.is_active:
            raise PermissionDenied("Active account required.")
        digest_data={}
        for field,value in data.items():
            if isinstance(value,UploadedFile):
                if value.size>5*1024*1024:raise ValidationError("Employee photograph exceeds 5 MB.")
                sha=hashlib.sha256()
                for chunk in value.chunks():sha.update(chunk)
                value.seek(0)
                digest_data[field]={"sha256":sha.hexdigest(),"name":value.name}
            else:digest_data[field]=value
        digest=hashlib.sha256(json.dumps(digest_data,sort_keys=True,separators=(",",":"),default=str).encode()).hexdigest()
        from apps.employees.models import EmployeeRegistrationReceipt
        receipt=EmployeeRegistrationReceipt.objects.filter(actor=actor,key=key).first()
        if receipt:
            employee=self.get_queryset().filter(pk=receipt.employee_id).first()
            if not employee:raise PermissionDenied("The original employee is no longer in your authorized scope.")
            require_employee_write_scope(request.user,employee.branch)
            if receipt.digest!=digest:raise ValidationError("This registration was already saved with different details. Review the employee directory before opening a new registration.")
            result=Response(self.get_serializer(employee).data,status=200)
            result["Cache-Control"]="no-store"
            return result
        serializer=self.get_serializer(data=data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        EmployeeRegistrationReceipt.objects.create(actor=actor,key=key,employee=serializer.instance,digest=digest)
        result=Response(serializer.data,status=201,headers=self.get_success_headers(serializer.data))
        result["Cache-Control"]="no-store"
        return result

    def perform_create(self, serializer):
        require_employee_write_scope(self.request.user, serializer.validated_data.get("branch"))
        super().perform_create(serializer)

    def perform_update(self, serializer):
        # Check both the original and proposed property to prevent cross-hotel reassignment.
        require_employee_write_scope(self.request.user, serializer.instance.branch)
        require_employee_write_scope(
            self.request.user, serializer.validated_data.get("branch", serializer.instance.branch),
        )
        serializer.save()

    @transaction.atomic
    def perform_destroy(self, instance):
        """Retain employment history while immediately disabling system access."""
        actor = self.request.user
        require_employee_write_scope(actor, instance.branch)
        if instance.user_id == actor.pk or (instance.user.is_superuser and not actor.is_superuser) or (not is_system_administrator(actor) and instance.user.groups.filter(name__in=PROTECTED_ACCOUNT_ROLES).exists()):
            raise PermissionDenied("Only the System Administrator may deactivate a protected account.")
        raise ValidationError("Use the employee profile Employment lifecycle action; employee records are retained.")


class DesignationViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = Designation.objects.select_related("department")
    serializer_class = DesignationSerializer
    filterset_fields = ("department", "is_active")
    search_fields = ("title", "department__name", "description")
    ordering_fields = ("title", "department__name", "created_at")
