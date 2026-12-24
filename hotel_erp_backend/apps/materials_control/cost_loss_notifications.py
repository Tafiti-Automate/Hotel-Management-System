"""In-app Cost Control exceptions, based on posted records only."""
from datetime import timedelta

from django.conf import settings
from django.db.models import F
from django.utils import timezone

from apps.employees.models import Employee
from apps.inventory.models import StockCountItem
from apps.materials_control.models import WasteRecord
from apps.notifications.services import notify_employee
from core.constants.choices import StockCountStatus

COST_ROLES = {"Cost Controller", "F&B Cost Controller"}
MANAGEMENT_ROLES = {"Financial Manager", "Financial Controller", "General Manager"}


def sync_cost_loss_notifications(employee):
    if (not settings.INVENTORY_LOSS_ALERTS_ENABLED or not employee or not employee.is_active
            or not employee.user.is_active or not employee.branch_id or not employee.branch.is_active):
        return []
    roles = set(employee.user.groups.values_list("name", flat=True))
    if not roles & (COST_ROLES | MANAGEMENT_ROLES):
        return []
    # Recent posted evidence only, with a unique key per source event and employee.
    cutoff = timezone.now() - timedelta(days=7)
    alerts = []
    counts = StockCountItem.objects.filter(
        stock_count__store__branch_id=employee.branch_id,
        stock_count__store__is_virtual_transit=False,
        stock_count__status=StockCountStatus.APPLIED,
        stock_count__inventory_changes_applied=True,
        stock_count__approved_by__isnull=False,
        stock_count__updated_at__gte=cutoff,
        physical_quantity__lt=F("system_quantity"),
    ).select_related("stock_count__store").order_by("stock_count_id", "pk")
    by_count = {}
    for line in counts.iterator(chunk_size=200):
        entry = by_count.setdefault(line.stock_count_id, [line.stock_count, 0])
        entry[1] += 1
    for count, line_count in by_count.values():
        notice = notify_employee(
            employee, title=f"Stock shortage review: {count.count_no}",
            message=(f"{count.store.name}: {line_count} article(s) counted below recorded stock. "
                     "Review the approved stock count and Stock Loss & Waste Exceptions report. "
                     "A discrepancy is not proof of misconduct; no further adjustment or purchase was made."),
            deduplication_key=f"cost-count-loss:{count.pk}",
        )
        if notice:
            alerts.append(notice)
    waste = WasteRecord.objects.filter(
        outlet__branch_id=employee.branch_id, outlet__is_virtual_transit=False,
        inventory_changes_applied=True,
        status__in=(WasteRecord.STATUS_SUBMITTED, WasteRecord.STATUS_FLAGGED),
    ).select_related("outlet", "item", "usage_group")
    for record in waste.filter(updated_at__gte=cutoff).iterator(chunk_size=200):
        if not roles & COST_ROLES and record.status != WasteRecord.STATUS_FLAGGED:
            continue
        severity = "flagged" if record.status == WasteRecord.STATUS_FLAGGED else "submitted"
        notice = notify_employee(
            employee, title=f"Waste {severity} for review: {record.item.name}"[:255],
            message=(f"{record.outlet.name}: documented quantity {record.base_quantity} in base units. "
                     f"Reason: {record.reason_label}. Review the waste record; no further stock or financial action was taken."),
            deduplication_key=f"cost-waste:{record.pk}:{severity}",
        )
        if notice:
            alerts.append(notice)
    return alerts


def sync_all_cost_loss_notifications():
    if not settings.INVENTORY_LOSS_ALERTS_ENABLED:
        return 0
    employees = Employee.objects.select_related("user", "branch").filter(
        is_active=True, user__is_active=True, branch__is_active=True,
        user__groups__name__in=COST_ROLES | MANAGEMENT_ROLES,
    ).distinct()
    return sum(len(sync_cost_loss_notifications(employee)) for employee in employees)
