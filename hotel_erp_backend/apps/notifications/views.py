from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.viewsets import ReadOnlyModelViewSet

from apps.inventory.replenishment import sync_replenishment_notifications_for_employee
from apps.materials_control.cost_loss_notifications import sync_cost_loss_notifications
from apps.notifications.models import Notification
from apps.notifications.serializers import NotificationSerializer
from apps.notifications.services import sync_expiry_notifications_for_employee
from apps.sales.retail_till_control import notify_for_employee


class NotificationViewSet(ReadOnlyModelViewSet):
    queryset = Notification.objects.select_related("employee")
    serializer_class = NotificationSerializer
    permission_classes = [IsAuthenticated]
    filterset_fields = ("employee", "is_read")
    search_fields = ("title", "message", "employee__user__employee_code")
    ordering_fields = ("is_read", "created_at")

    def get_queryset(self):
        sync_expiry_notifications_for_employee(
            getattr(self.request.user, "employee_profile", None)
        )
        if self.action == "list" and settings.INVENTORY_REPLENISHMENT_ALERTS_ENABLED:
            employee = getattr(self.request.user, "employee_profile", None)
            if employee and cache.add(f"replenishment-inbox:{employee.pk}", True, timeout=60):
                sync_replenishment_notifications_for_employee(employee)
        if self.action == "list" and settings.INVENTORY_LOSS_ALERTS_ENABLED:
            employee = getattr(self.request.user, "employee_profile", None)
            if employee and cache.add(f"cost-loss-inbox:{employee.pk}", True, timeout=60):
                sync_cost_loss_notifications(employee)
        if self.action == "list":
            employee = getattr(self.request.user, "employee_profile", None)
            if employee and cache.add(f"retail-till-inbox:{employee.pk}", True, timeout=60):
                notify_for_employee(employee)
        return super().get_queryset().filter(employee__user=self.request.user)

    @action(detail=True, methods=("post",), url_path="mark-read")
    def mark_read(self, request, *args, **kwargs):
        notification = self.get_object()
        if not notification.is_read:
            notification.is_read = True
            notification.save(update_fields=("is_read", "updated_at"))
        return Response(self.get_serializer(notification).data)

    @action(detail=False, methods=("post",), url_path="mark-all-read")
    def mark_all_read(self, request, *args, **kwargs):
        updated = self.get_queryset().filter(is_read=False).update(
            is_read=True,
            updated_at=timezone.now(),
        )
        return Response({"updated": updated})
