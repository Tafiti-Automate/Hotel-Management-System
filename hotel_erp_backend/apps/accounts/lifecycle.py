"""Account lifecycle helpers: employee records do not automatically grant login."""
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import ValidationError
from apps.audit_logs.services import record_audit

def employment_allows_access(user):
    employee=getattr(user,"employee_profile",None)
    return employee is None or (
        employee.is_active and employee.department.is_active
        and (employee.branch_id is None or employee.branch.is_active)
    )

def revoke_access(user,actor=None,action="account_access_changed"):
    from apps.accounts.workspace_access import revoke_linked_sessions
    revoke_linked_sessions(user)
    Token.objects.filter(user=user).delete()
    record_audit(actor=actor,action=action,entity_type="accounts.User",entity_id=str(user.pk),
                 metadata={"active":user.is_active,"role_names":list(user.groups.values_list("name",flat=True))})

def password_check(password,user):
    if not isinstance(password,str) or not 12<=len(password)<=256:
        raise ValidationError({"password":"Use 12–256 characters for the new password."})
    try:validate_password(password,user=user)
    except DjangoValidationError as error:
        raise ValidationError({"password":error.messages})

def approved_roles():
    from apps.accounts.role_templates import ROLE_SPECS,HOSPITALITY_ROLE_SPECS
    return set(ROLE_SPECS)|set(HOSPITALITY_ROLE_SPECS)
