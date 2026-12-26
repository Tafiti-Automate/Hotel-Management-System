"""Optional table-service handoffs. Never open, settle, void, or post a check."""
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from apps.audit_logs.services import record_audit
from apps.departments.models import Branch
from apps.hospitality.models import POSCheck
from apps.hospitality.services import require_property, require_outlet


@transaction.atomic
def record_table_service(user, check, action):
    employee = require_property(user, check.branch_id)
    require_outlet(employee, check.outlet)
    if not user.groups.filter(name__in=("Waiter", "Bartender", "Bar Supervisor")).exists() or not user.has_perm("hospitality.change_poscheck"):
        raise PermissionDenied("Assigned restaurant service operator required.")
    # Serialize with existing POS opening/settlement transactions on the property.
    Branch.objects.select_for_update().get(pk=check.branch_id)
    check = POSCheck.objects.select_for_update().get(pk=check.pk)
    if not check.table_id or check.reservation_id:
        raise ValidationError("Only restaurant table checks support this service action.")
    if action == "request_bill":
        if check.status != POSCheck.STATUS_OPEN:
            raise ValidationError("Only an open table check can request a bill.")
        if not check.order_lines.filter(voided_at__isnull=True).exists():
            raise ValidationError("Add order items before requesting the bill.")
        if check.bill_requested_at:
            return check
        from apps.hospitality.day_close import require_open_day
        require_open_day(check.outlet_id)
        check.bill_requested_at = timezone.now()
        fields = ("bill_requested_at", "updated_at")
    elif action == "clear":
        if check.status != POSCheck.STATUS_SETTLED or not check.bill_requested_at:
            raise ValidationError("Only a settled table check with a bill request can be cleared.")
        if check.table_cleared_at:
            return check
        if POSCheck.objects.filter(table_id=check.table_id).exclude(pk=check.pk).filter(
            status=POSCheck.STATUS_OPEN
        ).exists() or POSCheck.objects.filter(table_id=check.table_id).order_by("-created_at", "-pk").first().pk != check.pk:
            raise ValidationError("This table has a newer or open check. Refresh the floor plan.")
        check.table_cleared_at = timezone.now()
        fields = ("table_cleared_at", "updated_at")
    else:
        raise ValidationError("Unsupported table service action.")
    check.save(update_fields=fields)
    record_audit(action="pos_table_" + action, entity_type="hospitality.POSCheck",
                 entity_id=str(check.pk), actor=user, metadata={"table": str(check.table_id), "outlet": str(check.outlet_id)})
    return check
