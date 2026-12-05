import os
import uuid

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.contrib.auth.models import Group
from rest_framework import serializers

from apps.employees.models import Designation, Employee
from apps.employees.security import is_system_administrator
from apps.accounts.lifecycle import revoke_access
from core.phone_validation import normalize_uganda_phone


class DesignationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Designation
        fields = "__all__"
        read_only_fields = ("id", "created_at", "updated_at", "created_by")


class EmployeeSerializer(serializers.ModelSerializer):
    first_name = serializers.CharField(source="user.first_name")
    last_name = serializers.CharField(source="user.last_name")
    username = serializers.CharField(source="user.username", required=False, allow_blank=True)
    email = serializers.EmailField(source="user.email", required=False, allow_blank=True)
    employee_code = serializers.CharField(source="user.employee_code", required=False, allow_blank=True)
    user_phone = serializers.CharField(source="user.phone", required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, required=False, allow_blank=True)
    role = serializers.PrimaryKeyRelatedField(queryset=Group.objects.all(), write_only=True, required=False, allow_null=True)
    access_request_role = serializers.CharField(max_length=150,required=False,allow_blank=True,write_only=True)
    access_request_reason = serializers.CharField(max_length=500,required=False,allow_blank=True,write_only=True)
    role_name = serializers.SerializerMethodField()
    account_active = serializers.BooleanField(source='user.is_active',read_only=True)
    account_provisioned = serializers.SerializerMethodField()
    department_name = serializers.CharField(source="department.name", read_only=True)
    branch_name = serializers.CharField(source="branch.name", read_only=True)


    def validate_user_phone(self, value):
        return normalize_uganda_phone(value)

    def validate_contact(self, value):
        return normalize_uganda_phone(value)

    def validate_gender(self, value):
        value = str(value or "").strip().title()
        if value and value not in {"Male", "Female"}:
            raise serializers.ValidationError("Gender must be Male or Female.")
        return value

    def validate_photo(self, value):
        if value is None:
            return value

        max_size = 5 * 1024 * 1024
        if value.size > max_size:
            raise serializers.ValidationError("The employee photo must be 5 MB or smaller.")

        allowed_types = {"image/png", "image/jpeg", "image/webp"}
        content_type = getattr(value, "content_type", "")
        if content_type and content_type not in allowed_types:
            raise serializers.ValidationError("Upload a PNG, JPG/JPEG, or WEBP image.")

        running_on_vercel = bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_URL"))
        blob_ready = bool(getattr(settings, "VERCEL_BLOB_CONFIGURED", False))
        if running_on_vercel and not blob_ready:
            raise serializers.ValidationError(
                "Media storage is not configured. Connect a Vercel Blob store to the backend project or add BLOB_READ_WRITE_TOKEN, redeploy, and try again."
            )
        return value

    class Meta:
        model = Employee
        fields = (
            "id",
            "user",
            "first_name",
            "last_name",
            "username",
            "email",
            "employee_code",
            "user_phone",
            "password",
            "role",
            "role_name",
            "access_request_role",
            "access_request_reason",
            "account_active",
            "account_provisioned",
            "branch",
            "branch_name",
            "department",
            "department_name",
            "designation_record",
            "designation",
            "gender",
            "contact",
            "address",
            "date_joined",
            "is_active",
            "photo",
            "created_at",
            "updated_at",
            "created_by",
        )
        read_only_fields = ("id", "user", "created_at", "updated_at", "created_by")

    def validate(self, attrs):
        user_data = attrs.get("user", {})
        if not self.instance:
            if not user_data.get("first_name"):
                raise serializers.ValidationError({"first_name": "First name is required."})
            if not user_data.get("last_name"):
                raise serializers.ValidationError({"last_name": "Last name is required."})
            if not attrs.get("branch") and self.context.get("request") is not None:
                raise serializers.ValidationError({"branch":"Select an active property."})

        request = self.context.get("request")
        actor = getattr(request, "user", None)
        if attrs.get("password"):
            raise serializers.ValidationError({"password":"Register without a password. Provision access in User accounts."})
        if attrs.get("role") is not None:
            raise serializers.ValidationError({"role":"Assign roles in User accounts."})
        request_role=attrs.get("access_request_role","")
        request_reason=attrs.get("access_request_reason","")
        if "access_request_role" in attrs or "access_request_reason" in attrs:
            if self.instance:
                raise serializers.ValidationError({"access_request_role":"Use the Access requests workspace for existing employees."})
            if request_role or request_reason:
                from apps.accounts.access_requests import check_actor, roles
                if not actor or check_actor(actor)!="hr":
                    raise serializers.ValidationError({"access_request_role":"Only HR may request system access during registration."})
                if request_role not in roles() or not Group.objects.filter(name=request_role).exists():
                    raise serializers.ValidationError({"access_request_role":"Choose a configured approved operational role."})
                if len(request_reason.strip())<12:
                    raise serializers.ValidationError({"access_request_reason":"Provide at least 12 characters of business justification."})
        branch=attrs.get("branch",getattr(self.instance,"branch",None))
        department=attrs.get("department",getattr(self.instance,"department",None))
        designation=attrs.get("designation_record",getattr(self.instance,"designation_record",None))
        if ("branch" in attrs or not self.instance) and branch and not branch.is_active:
            raise serializers.ValidationError({"branch":"Select an active property."})
        if ("department" in attrs or not self.instance) and department and not department.is_active:
            raise serializers.ValidationError({"department":"Select an active department."})
        if designation and (not designation.is_active or not department or designation.department_id!=department.pk):
            raise serializers.ValidationError({"designation_record":"Choose an active designation in the selected department."})
        if not self.instance and designation:
            attrs["designation"]=designation.title
        if not self.instance:
            if user_data.get("employee_code") or user_data.get("username"):
                raise serializers.ValidationError({"employee_code":"Employee identifiers are generated automatically."})
        else:
            for key in ("username","employee_code"):
                if user_data.get(key) and user_data[key]!=getattr(self.instance.user,key):
                    raise serializers.ValidationError({key:"Employee identifiers are immutable."})
                user_data.pop(key,None)
            user=self.instance.user
            protected=user.is_superuser or user.groups.filter(name__in=("System Administrator","HR Manager","Payroll Officer","Financial Manager","Financial Controller","General Manager")).exists()
            changed_scope=any(key in attrs and getattr(self.instance,key)!=attrs[key] for key in ("branch","department","is_active"))
            if request is not None and changed_scope and (user.pk==getattr(actor,"pk",None) or (user.is_superuser and not actor.is_superuser) or (not is_system_administrator(actor) and protected)):
                raise serializers.ValidationError({"is_active":"Protected or own account employment changes require separate authorized review."})
            if "email" in user_data and user_data["email"]!=user.email:
                raise serializers.ValidationError({"email":"IT must update the recovery email in User accounts."})
            user_data.pop("email",None)
        return attrs

    def get_role_name(self, obj):
        group = obj.user.groups.first()
        return group.name if group else "Unassigned"

    def get_account_provisioned(self,obj):
        return obj.user.has_usable_password() and obj.user.groups.exists()

    @staticmethod
    def _next_employee_code():
        # Database uniqueness plus random UUID identity avoids count-based races.
        return "EMP-"+uuid.uuid4().hex.upper()

    @transaction.atomic
    def create(self, validated_data):
        validated_data["is_active"]=True
        request_role=validated_data.pop("access_request_role","")
        request_reason=validated_data.pop("access_request_reason","")
        user_data=validated_data.pop("user",{})
        validated_data.pop("password",None)
        validated_data.pop("role",None)
        user_data.pop("employee_code",None)
        user_data.pop("username",None)
        code=self._next_employee_code()
        user=get_user_model().objects.create_user(username=code.lower(),employee_code=code,
            password=None,is_active=False,account_type=get_user_model().ACCOUNT_EMPLOYEE,**user_data)
        employee=Employee.objects.create(user=user,**validated_data)
        actor=getattr(self.context.get("request"),"user",None)
        revoke_access(user,actor,"employee_identity_registered")
        if request_role:
            from apps.accounts.models import EmployeeAccessRequest
            from apps.accounts.access_requests import audit
            access_request=EmployeeAccessRequest.objects.create(
                employee=employee,property=employee.branch,department=employee.department,
                requested_role=request_role,reason=request_reason,requested_by=actor,
            )
            audit(access_request,actor,"employee_access_requested")
        return employee

    @transaction.atomic
    def update(self, instance, validated_data):
        user=get_user_model().objects.select_for_update().get(pk=instance.user_id)
        instance=Employee.objects.select_for_update().get(pk=instance.pk)
        user_data=validated_data.pop("user",{})
        validated_data.pop("password",None)
        validated_data.pop("role",None)
        old_branch=instance.branch_id
        scope_changed=any(key in validated_data and getattr(instance,key)!=validated_data[key] for key in ("branch","department"))
        disabled=validated_data.get("is_active") is False
        for field,value in user_data.items():
            setattr(user,field,value)
        if scope_changed or disabled:
            user.is_active=False
        user.save()
        result=super().update(instance,validated_data)
        if old_branch!=result.branch_id:
            from apps.materials_control.models import OutletAssignment
            OutletAssignment.objects.filter(employee=result,is_active=True).update(is_active=False,is_primary=False)
            from apps.inventory.models import StoreKeeperAssignment
            StoreKeeperAssignment.objects.filter(employee=result,is_active=True).update(is_active=False)
        if scope_changed or disabled:
            revoke_access(user,getattr(self.context.get("request"),"user",None),"employee_scope_or_status_changed")
        return result
