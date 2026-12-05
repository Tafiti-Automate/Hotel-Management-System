from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from rest_framework import serializers
from django.db import transaction
from django.utils import timezone
from datetime import timedelta
from apps.accounts.lifecycle import approved_roles,password_check,revoke_access
from apps.accounts.provisioning import validate_assignment,apply_assignment

from core.phone_validation import normalize_uganda_phone


User = get_user_model()


TECHNICAL_ROLE_NAMES = {
    "administrator", "system administrator", "platform administrator",
    "technical support", "implementation consultant",
}


class UserSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False, trim_whitespace=False, max_length=256)
    role = serializers.CharField(write_only=True, required=False, allow_blank=True)
    outlet_ids = serializers.ListField(child=serializers.UUIDField(),required=False,write_only=True,max_length=100)
    primary_outlet_id = serializers.UUIDField(required=False,allow_null=True,write_only=True)
    role_name = serializers.SerializerMethodField()
    linked_employee = serializers.SerializerMethodField()
    password_configured = serializers.SerializerMethodField()
    is_superuser = serializers.BooleanField(read_only=True)

    class Meta:
        model = User
        fields = (
            "id",
            "username",
            "password",
            "email",
            "first_name",
            "last_name",
            "employee_code",
            "phone",
            "account_type",
            "linked_employee",
            "is_active",
            "is_staff",
            "is_superuser",
            "password_configured",
            "must_change_password",
            "temporary_password_expires_at",
            "date_joined",
            "last_login",
            "role",
            "role_name",
            "outlet_ids",
            "primary_outlet_id",
        )
        read_only_fields = ("id", "date_joined", "last_login", "linked_employee", "is_staff", "is_superuser", "password_configured", "employee_code", "must_change_password", "temporary_password_expires_at")


    def validate_phone(self, value):
        return normalize_uganda_phone(value)

    def get_password_configured(self,obj):
        return obj.has_usable_password()

    def validate(self, attrs):
        user=self.instance
        actor=getattr(self.context.get("request"),"user",None)
        account_type=attrs.get("account_type",getattr(user,"account_type",User.ACCOUNT_EMPLOYEE))
        if user and account_type!=user.account_type:
            raise serializers.ValidationError({"account_type":"Account type cannot be changed."})
        if not user and account_type!=User.ACCOUNT_SYSTEM:
            raise serializers.ValidationError({"account_type":"Register employees in the employee directory."})
        employee=getattr(user,"employee_profile",None)
        if user and account_type==User.ACCOUNT_EMPLOYEE and employee is None and not user.is_superuser:
            raise serializers.ValidationError({"account_type":"Employee account has no linked employee."})
        if user and account_type==User.ACCOUNT_SYSTEM and employee is not None:
            raise serializers.ValidationError({"account_type":"System accounts cannot link to an employee."})
        if employee:
            for key in ("first_name","last_name"):
                if key in attrs and attrs[key]!=getattr(user,key):
                    raise serializers.ValidationError({key:"Edit employee names in the employee directory."})
        allowed=TECHNICAL_ROLE_NAMES if account_type==User.ACCOUNT_SYSTEM else {n.lower() for n in approved_roles()}
        role_present="role" in attrs
        if role_present:
            role=attrs.get("role")
            if role:
                try:group=Group.objects.get(pk=role)
                except (Group.DoesNotExist,ValueError,TypeError):
                    raise serializers.ValidationError({"role":"Select a valid approved role."})
                if group.name.lower() not in allowed:
                    raise serializers.ValidationError({"role":"Select an approved role for this account type."})
                attrs["role"]=str(group.pk)
            else:group=None
        else:group=user.groups.first() if user else None
        role_name=group.name if group else ""
        privileged=bool(user and (user.is_superuser or user.groups.filter(name="System Administrator").exists()))
        if actor and user and user.pk==actor.pk:
            raise serializers.ValidationError("Another authorized administrator must manage your access. Use password recovery for your own credentials.")
        if actor and not actor.is_superuser and (privileged or role_name=="System Administrator"):
            raise serializers.ValidationError("Only a superuser can provision or change administrator access.")
        active=attrs.get("is_active",getattr(user,"is_active",False))
        if not user and not role_name:
            raise serializers.ValidationError({"role":"Select an approved technical role."})
        if active and not (user and user.is_superuser):
            if role_name.lower() not in allowed:
                raise serializers.ValidationError({"role":"An approved role is required before enabling access."})
            if account_type==User.ACCOUNT_EMPLOYEE and (not employee or not employee.is_active or not employee.branch_id or not employee.branch.is_active or not employee.department.is_active):
                raise serializers.ValidationError({"is_active":"Active employment, property and department are required."})
            if not attrs.get("password") and not (user and user.has_usable_password()):
                raise serializers.ValidationError({"password":"Set a password before enabling access."})
        if employee and active and not user.is_active:
            from apps.accounts.models import EmployeeAccessRequest
            open_request=EmployeeAccessRequest.objects.filter(employee=employee,status__in=("pending","approved")).first()
            if open_request and (open_request.status!="approved" or self.context.get("approved_access_request")!=open_request.pk):
                raise serializers.ValidationError({"is_active":"Complete the open employee access request before activating this account."})
        validate_assignment(user,role_name,active,attrs)
        password=attrs.get("password")
        if password:
            candidate=User(username=attrs.get("username",getattr(user,"username","")),email=attrs.get("email",getattr(user,"email","")),first_name=attrs.get("first_name",getattr(user,"first_name","")),last_name=attrs.get("last_name",getattr(user,"last_name","")))
            password_check(password,candidate)
        email=attrs.get("email",getattr(user,"email","")).strip()
        if email and ("email" in attrs or active):
            if User.objects.filter(email__iexact=email).exclude(pk=getattr(user,"pk",None)).exists():
                raise serializers.ValidationError({"email":"Recovery email is already associated with another account."})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        import uuid
        role=validated_data.pop("role","")
        password=validated_data.pop("password",None)
        validated_data["employee_code"]="SYS-"+uuid.uuid4().hex.upper()
        validated_data.setdefault("is_active",False)
        user=User(**validated_data)
        if password:
            user.set_password(password)
            user.must_change_password=True
            user.temporary_password_expires_at=timezone.now()+timedelta(hours=24)
        else:user.set_unusable_password()
        user.save()
        if role:user.groups.set([Group.objects.get(pk=role)])
        revoke_access(user,getattr(self.context.get("request"),"user",None),"system_account_created")
        return user

    @transaction.atomic
    def update(self, instance, validated_data):
        role=validated_data.pop("role",None)
        password=validated_data.pop("password",None)
        outlet_ids=validated_data.pop("outlet_ids",None)
        primary_outlet=validated_data.pop("primary_outlet_id",None)
        security_changed=any(k in validated_data and validated_data[k]!=getattr(instance,k) for k in ("is_active","username","email")) or password is not None or role is not None
        instance=super().update(instance,validated_data)
        if role is not None:
            instance.groups.set([Group.objects.get(pk=role)] if role else [])
            instance.user_permissions.clear()
        if password:
            instance.set_password(password)
            instance.must_change_password=True
            instance.temporary_password_expires_at=timezone.now()+timedelta(hours=24)
            instance.save(update_fields=["password","must_change_password","temporary_password_expires_at"])
        actor=getattr(self.context.get("request"),"user",None)
        if outlet_ids is not None:
            apply_assignment(instance,outlet_ids,primary_outlet,actor)
        if security_changed or outlet_ids is not None:
            revoke_access(instance,actor)
        return instance

    def get_linked_employee(self, obj):
        employee = getattr(obj, "employee_profile", None)
        if not employee:
            return None
        photo_url = ""
        if employee.photo:
            try:
                photo_url = employee.photo.url
                request = self.context.get("request")
                if request is not None and photo_url and not str(photo_url).startswith(("http://", "https://")):
                    photo_url = request.build_absolute_uri(photo_url)
            except (ValueError, AttributeError):
                photo_url = ""
        return {
            "id": str(employee.id),
            "name": employee.user.get_full_name() or employee.user.username,
            "department": employee.department.name,
            "property": employee.branch.name if employee.branch_id else "",
            "is_active": employee.is_active,
            "photo_url": str(photo_url or ""),
        }

    def get_role_name(self, obj):
        group = obj.groups.first()
        return group.name if group else ("Administrator" if obj.is_superuser else "Unassigned")


class RoleSerializer(serializers.ModelSerializer):
    system_role = serializers.SerializerMethodField()
    permission_ids = serializers.PrimaryKeyRelatedField(
        source="permissions", many=True, read_only=True
    )
    user_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Group
        fields = ("id", "name", "permission_ids", "user_count", "system_role")

    def get_system_role(self, obj):
        from apps.accounts.role_policy import SYSTEM_ROLE_NAMES
        return obj.name in SYSTEM_ROLE_NAMES

    def validate_name(self, value):
        from apps.accounts.role_policy import SYSTEM_ROLE_NAMES
        if self.instance and self.instance.name in SYSTEM_ROLE_NAMES and value != self.instance.name:
            raise serializers.ValidationError("Predefined workflow role names cannot be changed.")
        return value


class PermissionSerializer(serializers.ModelSerializer):
    app_label = serializers.CharField(source="content_type.app_label", read_only=True)
    model = serializers.CharField(source="content_type.model", read_only=True)

    class Meta:
        model = Permission
        fields = ("id", "name", "codename", "app_label", "model")
