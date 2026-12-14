from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError, PermissionDenied
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from apps.sales.models import Sale, SaleItem
from apps.sales.serializers import SaleItemSerializer, SaleSerializer
from core.mixins.viewsets import CreatedByModelMixin
from apps.hospitality.services import assigned_employee
from apps.materials_control.models import OutletAssignment
from apps.departments.models import Branch


def raise_drf_validation_error(error):
    raise ValidationError(getattr(error, "messages", str(error)))


class LegacySaleScope:
    """Legacy sales are not a production retail financial posting engine."""
    def employee(self):
        return assigned_employee(self.request.user)

    def stores(self):
        from apps.inventory.models import StoreLocation
        employee = self.employee()
        q = StoreLocation.objects.filter(branch_id=employee.branch_id, is_active=True, is_virtual_transit=False)
        if self.request.user.groups.filter(name__in=('Cashier','Bartender','Waiter','Waiter/Waitress','Bar Supervisor')).exists():
            q = q.filter(pk__in=OutletAssignment.objects.filter(employee=employee,is_active=True).values('outlet_id'))
        return q

    def lock_branch(self):
        Branch.objects.select_for_update().get(pk=self.employee().branch_id)

    def require_store(self, store):
        if store is None or not self.stores().filter(pk=store.pk).exists():
            raise PermissionDenied('Assigned active property store required.')

    def lock_sale(self, sale):
        self.require_store(sale.store)
        locked=Sale.objects.select_for_update().get(pk=sale.pk)
        self.require_store(locked.store)
        if locked.inventory_changes_applied or locked.is_cancelled:
            raise ValidationError('Completed or cancelled sales are immutable.')
        return locked


class SaleViewSet(LegacySaleScope, CreatedByModelMixin, ModelViewSet):
    queryset = Sale.objects.select_related("customer", "store", "recorded_by", "payment_method", "cancelled_by")
    serializer_class = SaleSerializer
    filterset_fields = ("customer", "store", "status", "payment_method", "is_cancelled")
    search_fields = ("receipt_no", "customer__name", "store__name", "note")
    ordering_fields = ("sale_date", "total_amount", "balance", "created_at")

    def get_queryset(self):
        return self.queryset.filter(store__in=self.stores())

    @transaction.atomic
    def perform_create(self, serializer):
        self.lock_branch()
        self.require_store(serializer.validated_data.get('store'))
        serializer.save(created_by=self.request.user,recorded_by=self.employee(),total_amount=0,
                        is_cancelled=False,cancelled_by=None,cancelled_at=None,cancellation_reason='',status='draft')

    @transaction.atomic
    def perform_update(self, serializer):
        self.lock_branch()
        locked=self.lock_sale(serializer.instance)
        store=serializer.validated_data.get('store',locked.store)
        self.require_store(store)
        if store.pk != locked.store_id and locked.items.exists():
            raise ValidationError('Remove draft lines before changing the store.')
        serializer.instance=locked
        serializer.save(recorded_by=locked.recorded_by,total_amount=locked.total_amount,
                        is_cancelled=locked.is_cancelled,cancelled_by=locked.cancelled_by,
                        cancelled_at=locked.cancelled_at,cancellation_reason=locked.cancellation_reason,
                        status=locked.status)

    @transaction.atomic
    def perform_destroy(self, instance):
        self.lock_branch()
        self.lock_sale(instance).delete()

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def complete(self, request, pk=None):
        self.lock_branch()
        sale = self.lock_sale(self.get_object())
        if not request.user.has_perm('sales.change_sale'):
            raise PermissionDenied('Sale completion permission required.')
        try:
            sale.complete_sale()
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        serializer = self.get_serializer(sale)
        return Response(serializer.data)


class SaleItemViewSet(LegacySaleScope, CreatedByModelMixin, ModelViewSet):
    queryset = SaleItem.objects.select_related("sale", "item", "unit")
    serializer_class = SaleItemSerializer
    filterset_fields = ("sale", "item", "unit")
    search_fields = ("sale__receipt_no", "item__name", "item__sku")
    ordering_fields = ("quantity", "base_quantity", "unit_price", "created_at")

    def get_queryset(self):
        return self.queryset.filter(sale__store__in=self.stores())

    @transaction.atomic
    def perform_create(self, serializer):
        self.lock_branch()
        sale=self.lock_sale(serializer.validated_data['sale'])
        serializer.save(sale=sale,created_by=self.request.user)

    @transaction.atomic
    def perform_update(self, serializer):
        self.lock_branch()
        sale=self.lock_sale(serializer.instance.sale)
        if serializer.validated_data.get('sale',sale).pk != sale.pk:
            raise ValidationError('A sale line cannot be moved to another sale.')
        serializer.instance=SaleItem.objects.select_for_update().get(pk=serializer.instance.pk,sale=sale)
        serializer.save(sale=sale)

    @transaction.atomic
    def perform_destroy(self, instance):
        self.lock_branch()
        sale=self.lock_sale(instance.sale)
        instance.delete()
        sale.update_total_amount()
