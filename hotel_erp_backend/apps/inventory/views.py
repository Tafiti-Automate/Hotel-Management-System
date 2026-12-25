import csv
import io
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Count, Exists, OuterRef, Q, Subquery, IntegerField, Value
from django.db.models.functions import Coalesce
from django.http import HttpResponse
from django.utils import timezone
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from core.permissions.roles import HotelDjangoModelPermissions
from rest_framework.response import Response
from rest_framework import status
from rest_framework.viewsets import ModelViewSet, ReadOnlyModelViewSet

from apps.employees.models import Employee
from apps.inventory.stores_fulfillment import complete_transit_pickup, fulfill_requisition
from apps.inventory.stocktake_exports import build_stocktake_pdf, build_stocktake_xlsx
from apps.inventory.models import (
    Category,
    DepartmentConsumption,
    InventoryBalance,
    InventoryBatch,
    ReorderRule,
    Item,
    ItemUnitPrice,
    StockAdjustment,
    StockAdjustmentItem,
    StockCount,
    StockCountItem,
    StockIssue,
    StockIssueItem,
    StockLedger,
    StockTransfer,
    StockTransferItem,
    StoreLocation,
    StoreKeeperAssignment,
    StoreRequisition,
    StoreRequisitionItem,
    StoreReturn,
    StoreReturnItem,
    SupplierItemPrice,
    SupplierItemPriceHistory,
    SupplierPriceQuoteProposal,
    UnitOfMeasure,
)
from apps.inventory.serializers import (
    CategorySerializer,
    DepartmentConsumptionSerializer,
    InventoryBalanceSerializer,
    InventoryBatchSerializer,
    ReorderRuleSerializer,
    ItemSerializer,
    ItemUnitPriceSerializer,
    StockAdjustmentItemSerializer,
    StockAdjustmentSerializer,
    StockCountItemSerializer,
    StockCountSerializer,
    StockIssueItemSerializer,
    StockIssueSerializer,
    StockLedgerSerializer,
    StockTransferItemSerializer,
    StockTransferSerializer,
    StoreLocationSerializer,
    StoreKeeperAssignmentSerializer,
    StoreRequisitionItemSerializer,
    StoreRequisitionSerializer,
    StoreReturnItemSerializer,
    StoreReturnSerializer,
    SupplierItemPriceSerializer,
    SupplierPriceQuoteProposalSerializer,
    UnitOfMeasureSerializer,
)
from apps.procurement.models import RequisitionItem
from core.combined_workspace import branch_sector
from core.mixins.viewsets import CreatedByModelMixin
from core.constants.choices import ItemBusinessType, StoreRequisitionStatus, StockCountStatus, StockTransferStatus, StockAdjustmentStatus


def raise_drf_validation_error(error):
    raise ValidationError(getattr(error, "messages", str(error)))


def enforce_readiness(readiness):
    if readiness["blockers"]:
        raise ValidationError(
            {
                "detail": "Complete the required steps before continuing.",
                "blockers": readiness["blockers"],
                "warnings": readiness["warnings"],
            }
        )


MASTER_DATA_ROLES = ("System Administrator", "Cost Controller")


def has_role(user, *roles):
    return bool(
        user
        and user.is_authenticated
        and (user.is_superuser or user.groups.filter(name__in=roles).exists())
    )


def is_department_head(user):
    return bool(
        user
        and user.is_authenticated
        and user.groups.filter(name="Department Head").exists()
    )


def assigned_store_ids(user):
    employee = getattr(user, "employee_profile", None)
    if not employee:
        return StoreLocation.objects.none().values_list("pk", flat=True)
    return StoreKeeperAssignment.objects.filter(
        employee=employee,
        is_active=True,
        store__is_active=True,
    ).values_list("store_id", flat=True)


def scope_financial_stock_audit(queryset, user, store_lookup="store"):
    """Bound Cost Control/Finance stock audit evidence to an assigned property.

    Ordinary staff must not use global stocktake views to read another hotel.
    Technical administrator behavior is unchanged by this read-scope helper;
    separate role checks continue to guard posting and approval actions.
    """
    if not user.is_authenticated or user.is_superuser:
        return queryset
    if not user.groups.filter(
        name__in=("Cost Controller", "Financial Manager", "General Manager")
    ).exists():
        return queryset
    employee = getattr(user, "employee_profile", None)
    if not employee or not employee.is_active or not employee.branch_id:
        return queryset.none()
    branch = employee.branch
    # An empty lookup means queryset is already a StoreLocation queryset.
    prefix = f"{store_lookup}__" if store_lookup else ""
    if getattr(branch, "hotel_id", None):
        return queryset.filter(**{f"{prefix}branch__hotel_id": branch.hotel_id})
    return queryset.filter(**{f"{prefix}branch_id": branch.pk})


def scope_store_requisitions(queryset, user):
    if user.is_superuser or has_role(user, "System Administrator"):
        return queryset
    employee = getattr(user, "employee_profile", None)
    if not employee:
        return queryset.none()
    if is_department_head(user):
        return queryset.filter(
            department=employee.department,
            requested_by__branch=employee.branch,
        ).exclude(status=StoreRequisitionStatus.DRAFT)
    if has_role(user, "Store Keeper"):
        # New requests already carry the requester's chosen issuing store. Keep
        # the branch fallback only for legacy submitted requests with no store.
        store_ids = assigned_store_ids(user)
        branch_ids = StoreLocation.objects.filter(pk__in=store_ids).values_list("branch_id", flat=True)
        return queryset.filter(department_approved_by__isnull=False).filter(
            Q(store_id__in=store_ids)
            | Q(
                status=StoreRequisitionStatus.SUBMITTED,
                store__isnull=True,
                requested_by__branch_id__in=branch_ids,
            )
        ).distinct()
    # Only an explicitly assigned Requester may originate/track Department requests.
    if has_role(user, "Department Supervisor", "Outlet Supervisor", "Supervisor"):
        return queryset.filter(requested_by=employee)
    # All other operational roles start from their own workflow document/stage.
    return queryset.none()


class CostControllerAuthorityMixin:
    """Cost Controller owns item, UOM, conversion and supplier quote master data."""

    def _require_master_data_authority(self):
        if not has_role(self.request.user, *MASTER_DATA_ROLES):
            raise PermissionDenied("Only the Cost Controller can maintain procurement master data.")

    def perform_create(self, serializer):
        self._require_master_data_authority()
        super().perform_create(serializer)

    def perform_update(self, serializer):
        self._require_master_data_authority()
        super().perform_update(serializer)

    def perform_destroy(self, instance):
        self._require_master_data_authority()
        super().perform_destroy(instance)


class CatalogueGroupPermission(HotelDjangoModelPermissions):
    """Authorize catalogue read/write to canonical Cost Controllers by role.

    Live role assignments can precede a permissions-template sync. Other
    employees still need inventory.view_category to read; they cannot create,
    alter or delete groups unless the master-data role check passes as well.
    """

    def has_permission(self, request, view):
        if (
            getattr(request.user, "is_active", False)
            and has_role(request.user, *MASTER_DATA_ROLES)
        ):
            return True
        return super().has_permission(request, view)


class CategoryViewSet(CostControllerAuthorityMixin, CreatedByModelMixin, ModelViewSet):
    permission_classes = (CatalogueGroupPermission,)
    queryset = Category.objects.select_related("parent")
    serializer_class = CategorySerializer
    filterset_fields = ("parent", "is_active")
    search_fields = ("name", "code", "description", "parent__name")
    ordering_fields = ("name", "code", "parent__name", "created_at")


class UnitOfMeasureViewSet(CostControllerAuthorityMixin, CreatedByModelMixin, ModelViewSet):
    queryset = UnitOfMeasure.objects.all()
    serializer_class = UnitOfMeasureSerializer
    filterset_fields = ("is_active",)
    search_fields = ("name", "abbreviation")
    ordering_fields = ("name", "created_at")


class ItemViewSet(CostControllerAuthorityMixin, CreatedByModelMixin, ModelViewSet):
    queryset = Item.objects.select_related("category", "base_unit").annotate(
        _has_unit_price_usage=Exists(
            ItemUnitPrice.objects.filter(item_id=OuterRef("pk"))
        ),
        _has_inventory_balance_usage=Exists(
            InventoryBalance.objects.filter(item_id=OuterRef("pk"))
        ),
        _has_purchase_requisition_usage=Exists(
            RequisitionItem.objects.filter(item_id=OuterRef("pk"))
        ),
        _has_store_requisition_usage=Exists(
            StoreRequisitionItem.objects.filter(item_id=OuterRef("pk"))
        ),
    )
    serializer_class = ItemSerializer
    filterset_fields = ("category", "unit", "base_unit", "is_active")
    search_fields = ("name", "sku", "barcode", "brand", "category__name")
    ordering_fields = ("name", "sku", "reorder_level", "created_at")

    @action(detail=False, methods=["post"], url_path="import")
    def import_items(self, request):
        """Atomically create or update Articles from a CSV or Excel workbook."""
        self._require_master_data_authority()
        upload = request.FILES.get("file")
        if not upload:
            raise ValidationError({"file": "Choose a CSV or Excel (.xlsx) item file."})
        try:
            rows = self._spreadsheet_rows(upload)
        except (ValueError, UnicodeDecodeError) as error:
            raise ValidationError({"file": str(error)})

        created = updated = 0
        errors = []
        with transaction.atomic():
            for number, raw in enumerate(rows, start=2):
                try:
                    result = self._import_item_row(raw, request)
                    created += result == "created"
                    updated += result == "updated"
                except Exception as error:
                    detail = (
                        getattr(error, "detail", None)
                        or getattr(error, "message_dict", None)
                        or str(error)
                    )
                    errors.append({"row": number, "error": detail})
            if errors:
                transaction.set_rollback(True)
        if errors:
            return Response(
                {
                    "detail": "Nothing was imported. Correct the listed rows and try again.",
                    "errors": errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response({"created": created, "updated": updated, "total": created + updated})

    @staticmethod
    def _spreadsheet_rows(upload):
        name = upload.name.lower()
        if name.endswith(".csv"):
            content = upload.read().decode("utf-8-sig")
            return list(csv.DictReader(io.StringIO(content)))
        if name.endswith(".xlsx"):
            try:
                from openpyxl import load_workbook
            except ImportError as error:
                raise ValueError(
                    "Excel support is not installed on the server; upload CSV instead."
                ) from error
            sheet = load_workbook(upload, read_only=True, data_only=True).active
            values = sheet.iter_rows(values_only=True)
            try:
                headers = [str(value or "").strip() for value in next(values)]
            except StopIteration:
                return []
            return [
                dict(zip(headers, row))
                for row in values
                if any(value is not None for value in row)
            ]
        raise ValueError("Unsupported file type. Upload .csv or .xlsx.")

    @staticmethod
    def _import_item_row(raw, request):
        normalized = {
            str(key).strip().lower().replace(" ", "_"): value
            for key, value in raw.items()
        }
        major_name = str(normalized.get("major_group") or "").strip()
        group_name = str(normalized.get("item_group") or normalized.get("category") or "").strip()
        item_name = str(normalized.get("item_name") or normalized.get("name") or "").strip()
        sku = str(normalized.get("sku") or normalized.get("sku_code") or "").strip().upper()
        unit_name = str(normalized.get("base_unit") or normalized.get("unit") or "").strip()
        if not all((major_name, group_name, item_name, sku, unit_name)):
            raise ValueError(
                "major_group, item_group, item_name, sku and base_unit are required"
            )

        major = Category.objects.filter(name__iexact=major_name).first()
        if major and major.parent_id:
            raise ValueError(f"'{major_name}' is an item group, not a major group")
        if not major:
            major = Category.objects.create(name=major_name, created_by=request.user)

        group = Category.objects.filter(name__iexact=group_name).first()
        if group and group.parent_id != major.id:
            raise ValueError(f"Item group '{group_name}' does not belong to '{major_name}'")
        if group and not group.parent_id:
            raise ValueError(f"'{group_name}' is a major group, not an item group")
        if not group:
            group = Category.objects.create(
                name=group_name,
                parent=major,
                created_by=request.user,
            )

        unit = (
            UnitOfMeasure.objects.filter(abbreviation__iexact=unit_name).first()
            or UnitOfMeasure.objects.filter(name__iexact=unit_name).first()
        )
        if not unit:
            raise ValueError(f"Unknown base unit '{unit_name}'")

        business_value = str(
            normalized.get("business_type")
            or normalized.get("business_classification")
            or ItemBusinessType.CONSUMABLE_EXPENSE
        ).strip()
        business_lookup = {
            str(label).lower(): value for value, label in ItemBusinessType.choices
        }
        business_type = business_lookup.get(
            business_value.lower().replace("_", " "),
            business_value.lower().replace(" ", "_"),
        )
        if business_type not in ItemBusinessType.values:
            raise ValueError(f"Unknown business type '{business_value}'")

        def decimal_value(key, default="0.00", nullable=False):
            value = normalized.get(key)
            if value in (None, ""):
                return None if nullable else Decimal(default)
            try:
                return Decimal(str(value))
            except (InvalidOperation, TypeError, ValueError) as error:
                raise ValueError(f"{key} must be a number") from error

        def boolean_value(key, default=False):
            value = normalized.get(key)
            if value in (None, ""):
                return default
            return str(value).strip().lower() not in {"no", "false", "0", "inactive"}

        payload = {
            "category": group.pk,
            "name": item_name,
            "sku": sku,
            "brand": str(normalized.get("brand") or "").strip(),
            "description": str(normalized.get("description") or "").strip(),
            "barcode": str(normalized.get("barcode") or "").strip() or None,
            "unit": unit.abbreviation or unit.name,
            "base_unit": unit.pk,
            "reorder_level": decimal_value("reorder_level"),
            "maximum_level": decimal_value("maximum_level", nullable=True),
            **({"vat_applicable": boolean_value("vat_applicable")} if "vat_applicable" in normalized and normalized["vat_applicable"] not in (None, "") else {}),
            "batch_tracking": boolean_value("batch_tracking"),
            "expiry_tracking": boolean_value("expiry_tracking"),
            "business_type": business_type,
            "is_active": boolean_value("is_active", True),
        }
        existing = Item.objects.filter(sku__iexact=sku).first()
        serializer = ItemSerializer(
            existing,
            data=payload,
            context={"request": request, "allow_sku_input": True},
        ) if existing else ItemSerializer(
            data=payload,
            context={"request": request, "allow_sku_input": True},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save(
            created_by=existing.created_by if existing else request.user,
        )
        return "updated" if existing else "created"


class ItemUnitPriceViewSet(CostControllerAuthorityMixin, CreatedByModelMixin, ModelViewSet):
    queryset = ItemUnitPrice.objects.select_related("item", "unit")
    serializer_class = ItemUnitPriceSerializer
    filterset_fields = ("item", "unit", "role", "is_active")
    search_fields = ("item__name", "item__sku", "unit__name")
    ordering_fields = ("conversion_factor", "selling_price", "created_at")

    def perform_destroy(self, instance):
        self._require_master_data_authority()
        if instance.is_used_in_transactions():
            raise ValidationError(
                "This conversion is already used by a transaction and cannot be deleted."
            )
        super().perform_destroy(instance)


class StoreLocationViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = StoreLocation.objects.select_related("branch")
    serializer_class = StoreLocationSerializer
    filterset_fields = ("branch", "is_active", "is_default")
    search_fields = ("name", "address", "branch__name")
    ordering_fields = ("name", "created_at")

    def get_queryset(self):
        queryset = super().get_queryset()
        if has_role(self.request.user, "Store Keeper") and not has_role(
            self.request.user, "System Administrator", "General Manager"
        ):
            return queryset.filter(pk__in=assigned_store_ids(self.request.user))
        if has_role(self.request.user, "Cost Controller"):
            return scope_financial_stock_audit(queryset, self.request.user, store_lookup="")
        return queryset

    def perform_create(self, serializer):
        # Creating a store is master-data setup, not a stock transaction.
        # Cost Control can only create it within their own hotel/property.
        if has_role(self.request.user, "Cost Controller") and not has_role(
            self.request.user, "System Administrator"
        ):
            employee = getattr(self.request.user, "employee_profile", None)
            branch = serializer.validated_data.get("branch")
            if not employee or not employee.is_active or not employee.branch_id:
                raise PermissionDenied("Assign the Cost Controller to an active property before creating a store.")
            if not branch:
                raise ValidationError({"branch": "Select the store's property."})
            current = employee.branch
            authorized = (
                branch.hotel_id == current.hotel_id if current.hotel_id
                else branch.pk == current.pk
            )
            if not authorized:
                raise PermissionDenied("You can only create stores within your assigned hotel/property.")
        super().perform_create(serializer)

    def perform_update(self, serializer):
        # Restrict Cost Controller edits to established store master fields.
        # Historical ledger/stock ownership must never move to a new branch.
        if has_role(self.request.user, "Cost Controller") and not has_role(
            self.request.user, "System Administrator"
        ):
            store = serializer.instance
            changed = serializer.validated_data
            editable_fields = {"name", "address", "is_default", "is_active", "branch"}
            forbidden = set(changed) - editable_fields
            if forbidden:
                raise ValidationError({
                    "detail": "Cost Control may only edit a store's name, address, default status and active status."
                })
            requested_branch = changed.get("branch", store.branch)
            if not requested_branch or requested_branch.pk != store.branch_id:
                raise ValidationError({
                    "branch": "The issuing property cannot be changed after store creation."
                })
            if store.is_virtual_transit:
                raise ValidationError({
                    "detail": "System transit locations cannot be edited through Stores Management."
                })
            if changed.get("is_active") is False and store.is_active:
                has_live_stock = InventoryBalance.objects.filter(
                    store=store
                ).filter(
                    Q(quantity_in_stock__gt=0)
                    | Q(quantity_reserved__gt=0)
                    | Q(quantity_quarantined__gt=0)
                ).exists()
                if has_live_stock:
                    raise ValidationError({
                        "is_active": "Clear issued, reserved and quarantined stock before deactivating this store."
                    })
        serializer.save()


class StoreKeeperAssignmentViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = StoreKeeperAssignment.objects.select_related("store", "employee", "employee__user")
    serializer_class = StoreKeeperAssignmentSerializer
    filterset_fields = ("store", "employee", "is_active")
    search_fields = ("store__name", "employee__user__username", "employee__user__employee_code")
    ordering_fields = ("store__name", "employee__user__username", "created_at")

    def _require_administrator(self):
        if not has_role(self.request.user, "System Administrator"):
            raise PermissionDenied("Only the System Administrator can assign Store Keepers to stores.")

    def perform_create(self, serializer):
        self._require_administrator()
        super().perform_create(serializer)

    def perform_update(self, serializer):
        self._require_administrator()
        super().perform_update(serializer)

    def perform_destroy(self, instance):
        self._require_administrator()
        super().perform_destroy(instance)


class InventoryBalanceViewSet(ReadOnlyModelViewSet):
    queryset = InventoryBalance.objects.select_related("item__category", "item__base_unit", "store__branch")
    serializer_class = InventoryBalanceSerializer
    filterset_fields = ("item", "store")
    search_fields = ("item__name", "item__sku", "store__name")
    ordering_fields = ("quantity_in_stock", "reorder_level", "last_updated")

    def get_queryset(self):
        queryset = super().get_queryset()
        if has_role(self.request.user, "Department Supervisor", "Outlet Supervisor", "Supervisor", "Receiving Clerk"):
            return queryset.none()
        if not self.request.user.is_superuser and not has_role(self.request.user, "System Administrator", "General Manager") and has_role(self.request.user, "Store Keeper", "Cost Controller"):
            return scope_batch_register(queryset, self.request.user)
        return queryset

    @action(detail=True, methods=["post"], url_path="reconcile-reservation")
    def reconcile_reservation(self, request, pk=None):
        # Reservations are operational inventory movements. IT may configure
        # the application but must never rewrite stock figures.
        if (
            request.user.is_superuser
            or has_role(request.user, "System Administrator", "General Manager")
            or not has_role(request.user, "Store Keeper")
        ):
            raise PermissionDenied("Only an assigned Store Keeper can reconcile reserved stock.")
        balance = self.get_object()
        if balance.store_id not in set(assigned_store_ids(request.user)):
            raise PermissionDenied("You may reconcile reservations only for your assigned store.")
        with transaction.atomic():
            balance = InventoryBalance.objects.select_for_update().get(pk=balance.pk)
            lines = StoreRequisitionItem.objects.filter(
                item=balance.item,
                requisition__store=balance.store,
                requisition__status__in=(
                    StoreRequisitionStatus.APPROVED,
                    StoreRequisitionStatus.PARTIALLY_APPROVED,
                    StoreRequisitionStatus.PARTIALLY_ISSUED,
                ),
            )
            calculated = sum(
                (line.outstanding_quantity for line in lines if line.outstanding_quantity > 0),
                Decimal("0.00"),
            )
            balance.quantity_reserved = calculated
            balance.save(update_fields=["quantity_reserved", "updated_at"])
        return Response(self.get_serializer(balance).data)


class SupplierItemPriceViewSet(CostControllerAuthorityMixin, CreatedByModelMixin, ModelViewSet):
    queryset = SupplierItemPrice.objects.select_related("supplier", "item", "item__category", "unit")
    serializer_class = SupplierItemPriceSerializer
    filterset_fields = ("supplier", "item", "item__category", "unit", "is_preferred", "is_active")

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.action != "list":
            return queryset
        history_counts = SupplierItemPriceHistory.objects.filter(
            supplier_item_price_id=OuterRef("pk"),
        ).order_by().values("supplier_item_price_id").annotate(
            total=Count("pk"),
        ).values("total")
        return queryset.annotate(
            _history_count=Coalesce(Subquery(history_counts, output_field=IntegerField()), Value(0)),
        )
    search_fields = ("supplier__name", "item__name", "item__sku", "supplier_sku")
    ordering_fields = ("unit_price", "lead_time_days", "minimum_order_quantity", "last_quoted_at", "created_at")

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        from apps.inventory.serializers import SupplierItemPriceHistorySerializer

        price = self.get_object()
        return Response(SupplierItemPriceHistorySerializer(price.price_history.all(), many=True).data)

    @action(detail=False, methods=["post"], url_path="import")
    def import_catalogue(self, request):
        self._require_master_data_authority()
        upload = request.FILES.get("file")
        if not upload:
            raise ValidationError({"file": "Choose a CSV or Excel (.xlsx) supplier catalogue."})
        try:
            rows = self._spreadsheet_rows(upload)
        except (ValueError, UnicodeDecodeError) as error:
            raise ValidationError({"file": str(error)})

        created = updated = 0
        errors = []
        with transaction.atomic():
            for number, raw in enumerate(rows, start=2):
                try:
                    result = self._import_row(raw, request)
                    created += result == "created"
                    updated += result == "updated"
                except Exception as error:  # collect row-specific validation feedback
                    detail = getattr(error, "detail", None) or getattr(error, "message_dict", None) or str(error)
                    errors.append({"row": number, "error": detail})
            if errors:
                transaction.set_rollback(True)
        if errors:
            return Response(
                {"detail": "Nothing was imported. Correct the listed rows and try again.", "errors": errors},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response({"created": created, "updated": updated, "total": created + updated})

    @staticmethod
    def _spreadsheet_rows(upload):
        name = upload.name.lower()
        if name.endswith(".csv"):
            content = upload.read().decode("utf-8-sig")
            return list(csv.DictReader(io.StringIO(content)))
        if name.endswith(".xlsx"):
            try:
                from openpyxl import load_workbook
            except ImportError as error:
                raise ValueError("Excel support is not installed on the server; upload CSV instead.") from error
            sheet = load_workbook(upload, read_only=True, data_only=True).active
            values = sheet.iter_rows(values_only=True)
            try:
                headers = [str(value or "").strip() for value in next(values)]
            except StopIteration:
                return []
            return [dict(zip(headers, row)) for row in values if any(value is not None for value in row)]
        raise ValueError("Unsupported file type. Upload .csv or .xlsx.")

    @staticmethod
    def _import_row(raw, request):
        from apps.vendors.models import Supplier

        normalized = {str(key).strip().lower().replace(" ", "_"): value for key, value in raw.items()}
        supplier_code = str(normalized.get("supplier_code") or "").strip()
        supplier_name = str(normalized.get("supplier") or normalized.get("supplier_name") or "").strip()
        item_sku = str(normalized.get("item_sku") or normalized.get("sku") or "").strip()
        unit_name = str(normalized.get("unit") or normalized.get("purchase_unit") or "").strip()
        if not item_sku or not (supplier_code or supplier_name):
            raise ValueError("supplier/supplier_code and item_sku are required")
        supplier_query = Supplier.objects.filter(supplier_code__iexact=supplier_code) if supplier_code else Supplier.objects.filter(name__iexact=supplier_name)
        supplier = supplier_query.get()
        item = Item.objects.get(sku__iexact=item_sku)
        unit = UnitOfMeasure.objects.filter(abbreviation__iexact=unit_name).first() or UnitOfMeasure.objects.filter(name__iexact=unit_name).first()
        if unit_name and not unit:
            raise ValueError(f"Unknown purchase unit '{unit_name}'")
        try:
            price = Decimal(str(normalized.get("unit_price") or normalized.get("price") or ""))
        except InvalidOperation as error:
            raise ValueError("unit_price must be a number") from error
        effective = normalized.get("effective_from") or date.today()
        if isinstance(effective, datetime):
            effective = effective.date()
        payload = {
            "supplier": supplier.pk,
            "item": item.pk,
            "unit": unit.pk if unit else None,
            "supplier_sku": str(normalized.get("supplier_sku") or "").strip(),
            "unit_price": price,
            "currency": str(normalized.get("currency") or "UGX").strip().upper(),
            "effective_from": effective,
            "minimum_order_quantity": normalized.get("minimum_order_quantity") or 1,
            "lead_time_days": normalized.get("lead_time_days") or 0,
            "quotation_reference": str(normalized.get("quotation_reference") or "").strip(),
            "quotation_valid_until": normalized.get("quotation_valid_until") or None,
            # Supplier quotations are alternatives for Procurement comparison.
            # There is no single preferred-supplier rule in the client workflow.
            "is_preferred": False,
            "is_active": str(normalized.get("is_active") or "yes").strip().lower() not in {"no", "false", "0", "inactive"},
        }
        existing = SupplierItemPrice.objects.filter(supplier=supplier, item=item).first()
        serializer = SupplierItemPriceSerializer(
            existing, data=payload,
            context={"request": request, "quotation_history_source": "import"},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save(created_by=request.user if not existing else existing.created_by)
        return "updated" if existing else "created"


class StockLedgerViewSet(ReadOnlyModelViewSet):
    queryset = StockLedger.objects.select_related("item", "store")
    serializer_class = StockLedgerSerializer
    filterset_fields = ("item", "store", "store__branch", "reference_type", "reference_id")
    search_fields = ("item__name", "item__sku", "store__name", "reference_id")
    ordering_fields = ("created_at", "quantity_in", "quantity_out", "id")
    ordering = ("-created_at", "-id")

    def get_queryset(self):
        queryset = super().get_queryset()
        if has_role(self.request.user, "Store Keeper") and not has_role(
            self.request.user, "System Administrator", "General Manager"
        ):
            return queryset.filter(store_id__in=assigned_store_ids(self.request.user))
        return scope_financial_stock_audit(queryset, self.request.user)


def scope_batch_register(queryset, user):
    """Read-only register follows active staff assignment and workspace."""
    if user.is_superuser or not has_role(user, "Store Keeper", "Cost Controller"):
        return queryset
    employee = getattr(user, "employee_profile", None)
    if not employee or not employee.is_active or not employee.branch_id or not employee.branch.is_active:
        return queryset.none()
    if has_role(user, "Store Keeper"):
        queryset = queryset.filter(store_id__in=assigned_store_ids(user))
    else:
        queryset = scope_financial_stock_audit(queryset, user)
    if getattr(settings, "AXIS_DEPLOYMENT_PROFILE", "") == "combined":
        if branch_sector(employee.branch_id) not in ("hospitality", "retail"):
            return queryset.none()
        queryset = queryset.filter(store__branch_id=employee.branch_id)
    return queryset


class InventoryBatchViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = InventoryBatch.objects.select_related("item__base_unit", "store", "purchase_order_item")
    serializer_class = InventoryBatchSerializer
    filterset_fields = {"item": ["exact"], "store": ["exact"], "store__branch": ["exact"], "expiry_date": ["exact", "gte", "lte"], "purchase_order_item": ["exact"]}
    search_fields = ("batch_number", "item__name", "item__sku", "store__name")
    ordering_fields = ("expiry_date", "remaining_quantity", "unit_cost", "created_at", "received_date", "id")
    ordering = ("expiry_date", "received_date", "id")

    def get_queryset(self):
        return scope_batch_register(super().get_queryset(), self.request.user)


class StockTransferViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = StockTransfer.objects.select_related(
        "from_store",
        "to_store",
        "requested_by",
        "approved_by",
    )
    serializer_class = StockTransferSerializer
    filterset_fields = ("from_store", "to_store", "status", "requested_by", "approved_by")
    search_fields = ("from_store__name", "to_store__name", "note")
    ordering_fields = ("status", "required_date", "created_at")

    def _is_store_keeper(self):
        return has_role(self.request.user, "Store Keeper") and not has_role(
            self.request.user, "System Administrator", "General Manager"
        )

    def _assigned_store_ids(self):
        return set(assigned_store_ids(self.request.user))

    def _require_source_store_control(self, transfer):
        if self._is_store_keeper() and transfer.from_store_id not in self._assigned_store_ids():
            raise PermissionDenied("You can only prepare or dispatch transfers from a store assigned to you.")

    def _require_destination_store_control(self, transfer):
        if self._is_store_keeper() and transfer.to_store_id not in self._assigned_store_ids():
            raise PermissionDenied("You can only receive transfers into a store assigned to you.")

    def get_queryset(self):
        queryset = super().get_queryset()
        if self._is_store_keeper():
            store_ids = assigned_store_ids(self.request.user)
            return queryset.filter(Q(from_store_id__in=store_ids) | Q(to_store_id__in=store_ids)).distinct()
        return queryset

    def perform_create(self, serializer):
        from_store = serializer.validated_data["from_store"]
        if self._is_store_keeper() and from_store.pk not in self._assigned_store_ids():
            raise PermissionDenied("Choose a source store assigned to your Store Keeper account.")
        employee = getattr(self.request.user, "employee_profile", None)
        if self._is_store_keeper() and not employee:
            raise PermissionDenied("An active Store Keeper employee profile is required.")
        serializer.save(
            created_by=self.request.user if self.request.user.is_authenticated else None,
            requested_by=employee or serializer.validated_data.get("requested_by"),
        )

    def perform_update(self, serializer):
        self._require_source_store_control(serializer.instance)
        if serializer.instance.status != StockTransferStatus.PENDING or serializer.instance.approved_by_id:
            raise ValidationError("Approved or dispatched transfers cannot be edited. Create a controlled reversal instead.")
        from_store = serializer.validated_data.get("from_store", serializer.instance.from_store)
        to_store = serializer.validated_data.get("to_store", serializer.instance.to_store)
        if self._is_store_keeper() and from_store.pk not in self._assigned_store_ids():
            raise PermissionDenied("Choose a source store assigned to your Store Keeper account.")
        if from_store.branch_id != to_store.branch_id and (
            not from_store.branch.hotel_id or from_store.branch.hotel_id != to_store.branch.hotel_id
        ):
            raise ValidationError("Transfers between different hotels require separate approval and accounting.")
        serializer.save()

    def perform_destroy(self, instance):
        self._require_source_store_control(instance)
        if instance.status != StockTransferStatus.PENDING or instance.approved_by_id:
            raise ValidationError("Approved or dispatched transfers cannot be deleted.")
        instance.delete()

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        transfer = self.get_object()
        self._require_source_store_control(transfer)
        try:
            transfer.approve(approved_by=getattr(request.user, "employee_profile", None))
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(transfer).data)

    @action(detail=True, methods=["post"], url_path="dispatch")
    def dispatch_transfer(self, request, pk=None):
        transfer = self.get_object()
        self._require_source_store_control(transfer)
        try:
            transfer.dispatch(dispatched_by=getattr(request.user, "employee_profile", None))
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(transfer).data)

    @action(detail=True, methods=["post"])
    def receive(self, request, pk=None):
        transfer = self.get_object()
        self._require_destination_store_control(transfer)
        try:
            transfer.receive(received_by=getattr(request.user, "employee_profile", None))
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(transfer).data)

class StockTransferItemViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = StockTransferItem.objects.select_related("stock_transfer", "item", "unit")
    serializer_class = StockTransferItemSerializer
    filterset_fields = ("stock_transfer", "item", "unit")
    search_fields = ("item__name", "item__sku")
    ordering_fields = ("quantity", "base_quantity", "created_at")

    def _require_source_store_control(self, transfer):
        if has_role(self.request.user, "Store Keeper") and not has_role(
            self.request.user, "System Administrator", "General Manager"
        ) and transfer.from_store_id not in set(assigned_store_ids(self.request.user)):
            raise PermissionDenied("You can only edit transfer lines for a source store assigned to you.")

    def get_queryset(self):
        queryset = super().get_queryset()
        if has_role(self.request.user, "Store Keeper") and not has_role(
            self.request.user, "System Administrator", "General Manager"
        ):
            store_ids = assigned_store_ids(self.request.user)
            return queryset.filter(
                Q(stock_transfer__from_store_id__in=store_ids)
                | Q(stock_transfer__to_store_id__in=store_ids)
            ).distinct()
        return queryset

    def _require_editable_transfer(self, transfer):
        self._require_source_store_control(transfer)
        if transfer.status != StockTransferStatus.PENDING or transfer.approved_by_id:
            raise ValidationError("Approved or dispatched transfer lines cannot be edited.")

    def perform_create(self, serializer):
        self._require_editable_transfer(serializer.validated_data["stock_transfer"])
        super().perform_create(serializer)

    def perform_update(self, serializer):
        if "stock_transfer" in serializer.validated_data and (
            serializer.validated_data["stock_transfer"].pk != serializer.instance.stock_transfer_id
        ):
            raise ValidationError("A transfer line cannot be reassigned to another document.")
        self._require_editable_transfer(serializer.instance.stock_transfer)
        serializer.save()

    def perform_destroy(self, instance):
        self._require_editable_transfer(instance.stock_transfer)
        instance.delete()


def _adjustment_queryset_for_user(queryset, user):
    """Read visibility follows the assigned store or financial property."""
    if not user.is_authenticated or not user.is_active:
        return queryset.none()
    if user.is_superuser or has_role(user, "System Administrator"):
        return queryset
    employee = getattr(user, "employee_profile", None)
    if not employee or not employee.is_active or not employee.branch_id:
        return queryset.none()
    if has_role(user, "Store Keeper"):
        return queryset.filter(
            store_id__in=StoreKeeperAssignment.objects.filter(
                employee=employee, is_active=True, store__is_active=True,
                store__branch_id=employee.branch_id,
            ).values("store_id")
        )
    if has_role(user, "Financial Manager", "Cost Controller"):
        hotel_id = getattr(employee.branch, "hotel_id", None)
        if hotel_id:
            return queryset.filter(store__branch__hotel_id=hotel_id)
        return queryset.filter(store__branch_id=employee.branch_id)
    return queryset.none()


def _require_adjustment_keeper(user, store):
    employee = getattr(user, "employee_profile", None)
    if (
        user.is_superuser
        or not user.is_active
        or not has_role(user, "Store Keeper")
        or has_role(user, "System Administrator")
        or not employee or not employee.is_active
        or employee.branch_id != store.branch_id
        or not StoreKeeperAssignment.objects.filter(
            employee=employee, store=store, is_active=True, store__is_active=True,
        ).exists()
    ):
        raise PermissionDenied("Only an active Store Keeper assigned to this store can change or post its adjustments.")
    return employee


class StockAdjustmentViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = StockAdjustment.objects.select_related("store", "approved_by", "created_by")
    serializer_class = StockAdjustmentSerializer
    filterset_fields = ("store", "status", "approved_by")
    search_fields = ("reference", "reason", "note", "store__name")
    ordering_fields = ("status", "created_at")

    def get_queryset(self):
        return _adjustment_queryset_for_user(super().get_queryset(), self.request.user)

    def perform_create(self, serializer):
        store = serializer.validated_data["store"]
        _require_adjustment_keeper(self.request.user, store)
        serializer.save(created_by=self.request.user)

    def _editable_draft(self, adjustment):
        _require_adjustment_keeper(self.request.user, adjustment.store)
        if adjustment.status != StockAdjustmentStatus.DRAFT:
            raise ValidationError("Only a draft adjustment may be edited or deleted.")
        if adjustment.created_by_id != self.request.user.pk:
            raise PermissionDenied("Only the employee who drafted this adjustment can edit it.")

    def perform_update(self, serializer):
        adjustment = serializer.instance
        self._editable_draft(adjustment)
        store = serializer.validated_data.get("store", adjustment.store)
        if store.pk != adjustment.store_id:
            raise ValidationError("An adjustment cannot be moved to another store.")
        serializer.save()

    def perform_destroy(self, instance):
        self._editable_draft(instance)
        instance.delete()

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        adjustment = self.get_object()
        self._editable_draft(adjustment)
        try:
            adjustment.submit()
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(adjustment).data)

    def _require_finance_approver(self, adjustment):
        employee = getattr(self.request.user, "employee_profile", None)
        if (
            self.request.user.is_superuser or not self.request.user.is_active
            or not has_role(self.request.user, "Financial Manager")
            or has_role(self.request.user, "System Administrator")
            or not employee or not employee.is_active or not employee.branch_id
        ):
            raise PermissionDenied("Only an assigned Financial Manager can approve stock corrections.")
        hotel_id = getattr(employee.branch, "hotel_id", None)
        if hotel_id:
            if adjustment.store.branch.hotel_id != hotel_id:
                raise PermissionDenied("Adjustment is outside your hotel.")
        elif adjustment.store.branch_id != employee.branch_id:
            raise PermissionDenied("Adjustment is outside your property.")
        if adjustment.created_by_id == self.request.user.pk:
            raise PermissionDenied("The adjustment maker cannot approve the same document.")
        return employee

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        adjustment = self.get_object()
        approver = self._require_finance_approver(adjustment)
        try:
            adjustment.approve(approved_by=approver)
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(adjustment).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        adjustment = self.get_object()
        self._require_finance_approver(adjustment)
        reason = str(request.data.get("reason") or "").strip()
        if not reason:
            raise ValidationError({"reason": "Enter the rejection reason."})
        try:
            adjustment.reject(reason=reason)
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(adjustment).data)

    @action(detail=True, methods=["post"])
    def apply(self, request, pk=None):
        adjustment = self.get_object()
        _require_adjustment_keeper(request.user, adjustment.store)
        if adjustment.status != StockAdjustmentStatus.APPROVED or not adjustment.approved_by_id:
            raise ValidationError("Only an independently approved adjustment may be posted.")
        from apps.inventory.stores_fulfillment import require_open_period
        require_open_period(adjustment.store.branch_id, timezone.localdate())
        try:
            adjustment.apply()
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(adjustment).data)


class StockAdjustmentItemViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = StockAdjustmentItem.objects.select_related("stock_adjustment__store", "item", "unit")
    serializer_class = StockAdjustmentItemSerializer
    filterset_fields = ("stock_adjustment", "item", "unit")
    search_fields = ("item__name", "item__sku", "reason")
    ordering_fields = ("quantity_change", "created_at")

    def get_queryset(self):
        headers = _adjustment_queryset_for_user(StockAdjustment.objects.all(), self.request.user)
        return super().get_queryset().filter(stock_adjustment__in=headers)

    def _require_draft(self, adjustment):
        _require_adjustment_keeper(self.request.user, adjustment.store)
        if adjustment.status != StockAdjustmentStatus.DRAFT:
            raise ValidationError("Approved, submitted or posted adjustment lines are immutable.")
        if adjustment.created_by_id != self.request.user.pk:
            raise PermissionDenied("Only the adjustment maker can edit the lines.")

    def perform_create(self, serializer):
        self._require_draft(serializer.validated_data["stock_adjustment"])
        super().perform_create(serializer)

    def perform_update(self, serializer):
        if "stock_adjustment" in serializer.validated_data and (
            serializer.validated_data["stock_adjustment"].pk != serializer.instance.stock_adjustment_id
        ):
            raise ValidationError("An adjustment line cannot be reassigned to another document.")
        self._require_draft(serializer.instance.stock_adjustment)
        serializer.save()

    def perform_destroy(self, instance):
        self._require_draft(instance.stock_adjustment)
        instance.delete()


class ReorderRuleViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = ReorderRule.objects.select_related("item", "store", "preferred_supplier")
    serializer_class = ReorderRuleSerializer
    filterset_fields = ("item", "store", "preferred_supplier", "is_active")
    search_fields = ("item__name", "item__sku", "store__name", "preferred_supplier__name")
    ordering_fields = ("minimum_level", "reorder_quantity", "created_at")

    @action(detail=True, methods=["post"], url_path="create-purchase-requisition")
    def create_purchase_requisition(self, request, pk=None):
        reorder_rule = self.get_object()
        requester = getattr(request.user, "employee_profile", None)
        department = requester.department if requester else None
        try:
            purchase_requisition = reorder_rule.create_purchase_requisition(
                requester=requester,
                department=department,
                reason=request.data.get("reason", ""),
                created_by=request.user if request.user.is_authenticated else None,
            )
        except DjangoValidationError as error:
            raise_drf_validation_error(error)

        from apps.procurement.serializers import PurchaseRequisitionSerializer

        serializer = PurchaseRequisitionSerializer(
            purchase_requisition,
            context=self.get_serializer_context(),
        )
        return Response(serializer.data)


class StoreRequisitionViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = StoreRequisition.objects.select_related(
        "department",
        "store",
        "requested_by",
        "approved_by",
        "department_approved_by",
        "procurement_requisition",
    )
    serializer_class = StoreRequisitionSerializer
    filterset_fields = ("department", "store", "requested_by", "approved_by", "status")
    search_fields = ("requisition_no", "purpose", "department__name", "store__name")
    ordering_fields = ("requisition_no", "status", "required_date", "created_at")
    permission_classes = (IsAuthenticated,)

    def get_queryset(self):
        return scope_store_requisitions(super().get_queryset(), self.request.user)

    def perform_create(self, serializer):
        if not has_role(self.request.user, "Department Supervisor", "Outlet Supervisor", "Supervisor") or self.request.user.is_superuser:
            raise PermissionDenied("Only an assigned Department Supervisor can create a Department request.")
        super().perform_create(serializer)

    def _enforce_requester_edit(self, requisition):
        if has_role(self.request.user, "System Administrator"):
            return
        employee = getattr(self.request.user, "employee_profile", None)
        if (
            has_role(self.request.user, "Department Supervisor", "Outlet Supervisor", "Supervisor")
            and employee
            and requisition.requested_by_id == employee.id
            and requisition.status in (
                StoreRequisitionStatus.DRAFT,
                StoreRequisitionStatus.REJECTED,
            )
        ):
            return
        raise PermissionDenied("Only the requester can edit their draft store request.")

    def perform_update(self, serializer):
        self._enforce_requester_edit(serializer.instance)
        super().perform_update(serializer)

    def perform_destroy(self, instance):
        self._enforce_requester_edit(instance)
        instance.delete()

    def _enforce_store_assignment(self, requisition):
        user = self.request.user
        if has_role(user, "System Administrator"):
            return
        if user.groups.filter(name="Store Keeper").exists() and StoreKeeperAssignment.objects.filter(
            store=requisition.store,
            employee=getattr(user, "employee_profile", None),
            is_active=True,
        ).exists():
            return
        raise PermissionDenied("Only the Store Keeper assigned to this store can process this request.")

    def _enforce_department_head(self, requisition):
        employee = getattr(self.request.user, "employee_profile", None)
        if not is_department_head(self.request.user) or not employee:
            raise PermissionDenied("Only the Department Head can decide this request.")
        if employee.department_id != requisition.department_id:
            raise PermissionDenied("You can only decide requests from your department.")
        requester_branch_id = getattr(requisition.requested_by, "branch_id", None)
        if requester_branch_id and employee.branch_id != requester_branch_id:
            raise PermissionDenied("You can only decide requests from your branch.")
        if employee.pk == requisition.requested_by_id:
            raise PermissionDenied("You cannot approve or reject your own request.")

    @action(detail=False, methods=["get"], url_path="store-options")
    def store_options(self, request):
        queryset = StoreLocation.objects.select_related("branch").filter(is_active=True)
        if not has_role(request.user, "System Administrator") and not request.user.is_superuser:
            employee = getattr(request.user, "employee_profile", None)
            if not employee or not employee.branch_id:
                queryset = queryset.none()
            elif has_role(request.user, "Store Keeper"):
                queryset = queryset.filter(pk__in=assigned_store_ids(request.user))
            else:
                queryset = queryset.filter(branch_id=employee.branch_id)
        return Response(StoreLocationSerializer(queryset.order_by("name"), many=True).data)

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        requisition = self.get_object()
        self._enforce_requester_edit(requisition)
        try:
            requisition.submit(actor=request.user)
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(requisition).data)

    @action(detail=True, methods=["post"], url_path="department-approve")
    def department_approve(self, request, pk=None):
        requisition = self.get_object()
        self._enforce_department_head(requisition)
        try:
            requisition.approve_department(
                approved_by=request.user.employee_profile,
                comments=request.data.get("comments", ""),
                item_quantities=request.data.get("items"),
            )
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        except Exception as error:
            # Record the full traceback in server logs and return a JSON error
            # with a request id.  This avoids the unhelpful generic HTML 500 that
            # previously reached the frontend and makes any remaining production-
            # database issue traceable without exposing database details.
            import logging
            request_id = getattr(request, "request_id", "")
            logging.getLogger(__name__).exception(
                "Unexpected HOD approval failure requisition=%s user=%s request_id=%s",
                requisition.pk,
                request.user.pk,
                request_id,
            )
            return Response(
                {
                    "detail": (
                        f"Department approval could not be saved ({type(error).__name__}). "
                        f"Reference: {request_id or requisition.pk}."
                    ),
                    "code": "hod_approval_failed",
                    "request_id": request_id,
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        # The frontend refreshes its queue after a successful action.  Returning
        # the entire requisition here is unnecessary and used to make approval
        # success depend on a second serialization/query path.
        return Response({
            "id": str(requisition.pk),
            "requisition_no": requisition.requisition_no,
            "status": StoreRequisitionStatus.SUBMITTED,
            "department_approved_at": requisition.department_approved_at,
            "department_approved_by": str(request.user.employee_profile.pk),
        })

    @action(detail=True, methods=["post"], url_path="assign-store")
    def assign_store(self, request, pk=None):
        requisition = self.get_object()
        if not has_role(request.user, "System Administrator", "Store Keeper"):
            raise PermissionDenied("Only the Store Keeper can change the issuing store after submission.")
        if requisition.status != StoreRequisitionStatus.SUBMITTED:
            raise ValidationError("The issuing store can only be changed for a submitted Department request.")
        store_id = request.data.get("store")
        if not store_id:
            raise ValidationError({"store": "Select the issuing store."})
        store = StoreLocation.objects.filter(pk=store_id, is_active=True).first()
        if not store:
            raise ValidationError({"store": "The selected issuing store is not available."})
        if not has_role(request.user, "System Administrator") and not StoreKeeperAssignment.objects.filter(
            store=store, employee=getattr(request.user, "employee_profile", None), is_active=True
        ).exists():
            raise PermissionDenied("You can only route requests to a store assigned to you.")
        requisition.store = store
        requisition.save(update_fields=["store", "updated_at"])
        return Response(self.get_serializer(requisition).data)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        requisition = self.get_object()
        self._enforce_store_assignment(requisition)
        try:
            requisition.approve(
                approved_by=getattr(request.user, "employee_profile", None),
                comments=request.data.get("comments", ""),
            )
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(requisition).data)

    @action(detail=True, methods=["post"], url_path="send-to-procurement")
    def send_to_procurement(self, request, pk=None):
        requisition = self.get_object()
        self._enforce_store_assignment(requisition)
        try:
            purchase = requisition.create_procurement_requisition(
                created_by=request.user,
                reason=request.data.get("reason", ""),
            )
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        from apps.procurement.serializers import PurchaseRequisitionSerializer
        return Response(PurchaseRequisitionSerializer(purchase, context=self.get_serializer_context()).data)

    @action(detail=True, methods=["post"], url_path="resume-after-procurement")
    def resume_after_procurement(self, request, pk=None):
        requisition = self.get_object()
        self._enforce_store_assignment(requisition)
        try:
            requisition.resume_after_procurement(actor=request.user)
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(requisition).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        requisition = self.get_object()
        if requisition.status == StoreRequisitionStatus.PENDING_DEPARTMENT_APPROVAL:
            self._enforce_department_head(requisition)
        elif requisition.status == StoreRequisitionStatus.SUBMITTED and not requisition.store_id and has_role(request.user, "Store Keeper"):
            employee = getattr(request.user, "employee_profile", None)
            requester_branch_id = getattr(requisition.requested_by, "branch_id", None)
            if not employee or not StoreKeeperAssignment.objects.filter(
                employee=employee, is_active=True, store__branch_id=requester_branch_id
            ).exists():
                raise PermissionDenied("Only a Store Keeper assigned within this branch can reject the requisition.")
        else:
            self._enforce_store_assignment(requisition)
        try:
            requisition.reject(
                reason=request.data.get("reason", ""),
                actor=request.user,
            )
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(requisition).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        requisition = self.get_object()
        employee = getattr(request.user, "employee_profile", None)
        try:
            self._enforce_store_assignment(requisition)
            stores_control = True
        except PermissionDenied:
            stores_control = False
        requester_can_cancel = (
            employee
            and requisition.requested_by_id == employee.id
            and requisition.status in (
                StoreRequisitionStatus.DRAFT,
                StoreRequisitionStatus.PENDING_DEPARTMENT_APPROVAL,
                StoreRequisitionStatus.SUBMITTED,
            )
        )
        if not (stores_control or requester_can_cancel):
            raise PermissionDenied(
                "Only the requester may cancel an unapproved request; approved reservations require the Store Keeper."
            )
        try:
            requisition.cancel(actor=request.user)
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(requisition).data)


class StoreRequisitionItemViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = StoreRequisitionItem.objects.select_related("requisition", "item", "unit")
    serializer_class = StoreRequisitionItemSerializer
    filterset_fields = ("requisition", "item", "unit")
    search_fields = ("requisition__requisition_no", "item__name", "item__sku")
    ordering_fields = ("quantity_requested", "quantity_approved", "quantity_issued", "created_at")
    permission_classes = (IsAuthenticated,)

    def get_queryset(self):
        requisitions = scope_store_requisitions(
            StoreRequisition.objects.all(),
            self.request.user,
        )
        return super().get_queryset().filter(requisition__in=requisitions)

    def _enforce_line_edit(self, requisition):
        employee = getattr(self.request.user, "employee_profile", None)
        if not employee or not employee.is_active or not employee.branch_id:
            raise PermissionDenied("An active employee property is required.")
        requester_edit = (
            has_role(self.request.user, "Department Supervisor", "Outlet Supervisor", "Supervisor")
            and (not requisition.store_id or requisition.store.branch_id == employee.branch_id)
            and requisition.requested_by_id == employee.id
            and requisition.status in (
                StoreRequisitionStatus.DRAFT,
                StoreRequisitionStatus.REJECTED,
            )
        )
        keeper_edit = (
            has_role(self.request.user, "Store Keeper")
            and requisition.status == StoreRequisitionStatus.SUBMITTED
            and StoreKeeperAssignment.objects.filter(
                store=requisition.store,
                employee=employee,
                is_active=True,
                store__is_active=True,
                store__branch_id=employee.branch_id,
            ).exists()
        )
        if requester_edit or keeper_edit:
            return
        raise PermissionDenied("You cannot change lines on this store request.")

    def perform_create(self, serializer):
        self._enforce_line_edit(serializer.validated_data["requisition"])
        super().perform_create(serializer)

    def perform_update(self, serializer):
        current = serializer.instance.requisition
        if "requisition" in serializer.validated_data and serializer.validated_data["requisition"].pk != current.pk:
            raise ValidationError("A store request line cannot be reassigned to another document.")
        self._enforce_line_edit(current)
        super().perform_update(serializer)

    @action(detail=True, methods=["post"], url_path="reject-line")
    def reject_line(self, request, pk=None):
        line = self.get_object()
        self._enforce_line_edit(line.requisition)
        if line.requisition.status != StoreRequisitionStatus.SUBMITTED:
            raise ValidationError("Store Keeper item rejection is only available while the request is awaiting Stores review.")
        if line.department_approved_limit <= Decimal("0.00"):
            raise ValidationError("This item was already rejected by the Department Head.")
        reason = str(request.data.get("reason") or "").strip()
        if not reason:
            raise ValidationError({"reason": "Enter the reason for rejecting this item."})
        with transaction.atomic():
            request_lines = list(
                StoreRequisitionItem.objects.select_for_update()
                .filter(requisition=line.requisition)
                .order_by("pk")
            )
            other_viable_lines = [
                candidate for candidate in request_lines
                if candidate.pk != line.pk
                and candidate.department_approved_limit > Decimal("0.00")
                and candidate.rejection_stage != "Store Keeper"
            ]
            if not other_viable_lines:
                raise ValidationError(
                    "This is the last remaining item. Use Reject entire requisition instead."
                )
            locked = next(candidate for candidate in request_lines if candidate.pk == line.pk)
            now = timezone.now()
            StoreRequisitionItem.objects.filter(pk=locked.pk).update(
                quantity_approved=Decimal("0.00"),
                storekeeper_comment=reason,
                rejection_stage="Store Keeper",
                rejection_reason=reason,
                rejected_at=now,
                rejected_by=request.user,
                updated_at=now,
            )
            locked.refresh_from_db()
        return Response(self.get_serializer(locked).data)

    def perform_destroy(self, instance):
        self._enforce_line_edit(instance.requisition)
        if instance.requisition.status not in (
            StoreRequisitionStatus.DRAFT,
            StoreRequisitionStatus.REJECTED,
        ):
            raise ValidationError("Only draft or rejected store request lines can be removed.")
        instance.delete()


class StockIssueViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = StockIssue.objects.select_related(
        "requisition", "requisition__requested_by", "store", "issued_by", "received_by"
    )
    serializer_class = StockIssueSerializer

    def get_permissions(self):
        if self.action in ("acknowledge", "apply"):
            return [IsAuthenticated()]
        return super().get_permissions()

    def get_queryset(self):
        queryset = super().get_queryset()
        if has_role(self.request.user, "Department Supervisor", "Outlet Supervisor", "Supervisor") and not self.request.user.is_superuser:
            employee = getattr(self.request.user, "employee_profile", None)
            return queryset.filter(requisition__requested_by=employee) if employee else queryset.none()
        return queryset
    filterset_fields = ("requisition", "store", "issued_by", "received_by", "inventory_changes_applied")
    search_fields = ("issue_no", "requisition__requisition_no", "store__name", "received_by_name")
    ordering_fields = ("issue_no", "issue_date", "created_at")

    @action(detail=True, methods=["get"])
    def readiness(self, request, pk=None):
        return Response(self.get_object().posting_readiness())

    @action(detail=True, methods=["post"])
    def apply(self, request, pk=None):
        issue = self.get_object()
        if request.user.is_superuser or has_role(request.user, "System Administrator"):
            raise PermissionDenied("IT administrators cannot post inventory issues.")
        if not has_role(request.user, "Store Keeper"):
            raise PermissionDenied("Only an assigned Storekeeper can dispatch issue vouchers.")
        if issue.inventory_changes_applied:
            raise ValidationError("The issue has already been dispatched.")
        quantities = {
            str(line.requisition_item_id): str(line.base_quantity)
            for line in issue.items.all()
        }
        quantities = {
            str(line.pk): quantities.get(str(line.pk), "0")
            for line in issue.requisition.items.all()
            if line.quantity_approved > line.quantity_issued
        }
        try:
            dispatched = fulfill_requisition(
                issue.requisition_id, request.user.employee_profile,
                request.user, quantities=quantities,
            )
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(dispatched).data)

    @action(detail=True, methods=["post"])
    def acknowledge(self, request, pk=None):
        """The assigned department requester signs only a posted issue, once."""
        employee = getattr(request.user, "employee_profile", None)
        if not has_role(request.user, "Department Supervisor", "Outlet Supervisor", "Supervisor"):
            raise PermissionDenied("Only the requesting Outlet Supervisor may confirm pickup.")
        if not employee or not employee.is_active:
            raise PermissionDenied("An active assigned employee is required.")
        with transaction.atomic():
            issue = StockIssue.objects.select_for_update().select_related(
                "requisition__requested_by"
            ).get(pk=self.get_object().pk)
            if issue.fulfillment_status == StockIssue.STATUS_TRANSIT:
                try:
                    completed = complete_transit_pickup(issue.pk, employee, request.user)
                except DjangoValidationError as error:
                    raise_drf_validation_error(error)
                return Response(self.get_serializer(completed).data)
            if issue.requisition.requested_by_id != employee.pk:
                raise PermissionDenied("This handover belongs to another department requester.")
            if not issue.inventory_changes_applied:
                raise ValidationError("Stores must post the issue before department pickup confirmation.")
            if issue.received_by_id or issue.received_by_name:
                raise ValidationError("Pickup has already been signed and cannot be acknowledged twice.")
            issue.received_by = employee
            issue.received_by_name = employee.user.get_full_name() or employee.user.username
            issue.save(update_fields=("received_by", "received_by_name", "updated_at"))
        return Response(self.get_serializer(issue).data)


class StockIssueItemViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = StockIssueItem.objects.select_related("issue", "requisition_item", "item", "unit")
    serializer_class = StockIssueItemSerializer
    filterset_fields = ("issue", "requisition_item", "item", "unit")
    search_fields = ("issue__issue_no", "item__name", "item__sku")
    ordering_fields = ("quantity", "base_quantity", "created_at")


class DepartmentConsumptionViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = DepartmentConsumption.objects.select_related(
        "department", "item", "stock_issue_item", "goods_receipt_item"
    )
    serializer_class = DepartmentConsumptionSerializer
    filterset_fields = ("department", "item", "consumed_on")
    search_fields = ("department__name", "item__name", "item__sku", "purpose")
    ordering_fields = ("consumed_on", "quantity", "unit_cost", "created_at")


def _require_department_return_keeper(user, store):
    """Only a real, active Store Keeper assigned to the issuing property."""
    employee = getattr(user, "employee_profile", None)
    if (
        not user.is_authenticated or user.is_superuser
        or user.groups.filter(name="System Administrator").exists()
        or not user.groups.filter(name="Store Keeper").exists()
        or not employee or not employee.is_active or not employee.branch_id
        or store.branch_id != employee.branch_id
        or not store.is_active
        or not StoreKeeperAssignment.objects.filter(
            employee=employee, store=store, is_active=True,
            store__is_active=True,
        ).exists()
    ):
        raise PermissionDenied("Only the assigned Storekeeper can manage this department return.")
    return employee


class StoreReturnViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = StoreReturn.objects.select_related("department", "store", "received_by")
    serializer_class = StoreReturnSerializer
    filterset_fields = ("department", "store", "received_by", "inventory_changes_applied")
    search_fields = ("return_no", "department__name", "store__name", "reason")
    ordering_fields = ("return_no", "return_date", "created_at")

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user
        employee = getattr(user, "employee_profile", None)
        if (
            not user.is_authenticated or user.is_superuser
            or user.groups.filter(name="System Administrator").exists()
            or not user.groups.filter(name="Store Keeper").exists()
            or not employee or not employee.is_active or not employee.branch_id
        ):
            return queryset.none()
        assigned = StoreKeeperAssignment.objects.filter(
            employee=employee, is_active=True, store__is_active=True,
            store__branch_id=employee.branch_id,
        ).values_list("store_id", flat=True)
        return queryset.filter(store_id__in=assigned)

    def perform_create(self, serializer):
        store = serializer.validated_data["store"]
        employee = _require_department_return_keeper(self.request.user, store)
        if not str(serializer.validated_data.get("reason") or "").strip():
            raise ValidationError({"reason": "Record why the department is returning the goods."})
        if not StockIssue.objects.filter(
            store=store,
            requisition__department=serializer.validated_data["department"],
            fulfillment_status=StockIssue.STATUS_COMPLETED,
            signed_at__isnull=False,
        ).exists():
            raise ValidationError("This department has no signed stock issue from the selected store.")
        serializer.save(received_by=employee)

    def perform_update(self, serializer):
        current = serializer.instance
        _require_department_return_keeper(self.request.user, current.store)
        if current.inventory_changes_applied:
            raise ValidationError("Posted department returns cannot be edited.")
        if any(key in serializer.validated_data for key in ("store", "department", "received_by")):
            raise ValidationError("A return's store, department and receiving employee cannot be reassigned.")
        serializer.save()

    def perform_destroy(self, instance):
        _require_department_return_keeper(self.request.user, instance.store)
        if instance.inventory_changes_applied:
            raise ValidationError("Posted department returns cannot be deleted.")
        instance.delete()

    @action(detail=True, methods=["post"])
    def apply(self, request, pk=None):
        store_return = self.get_object()
        _require_department_return_keeper(request.user, store_return.store)
        # Lock the fiscal period for the physical inventory movement.
        from apps.inventory.stores_fulfillment import require_open_period
        try:
            with transaction.atomic():
                require_open_period(store_return.store.branch_id, timezone.localdate())
                store_return.apply_inventory_changes()
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(store_return).data)


class StoreReturnItemViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = StoreReturnItem.objects.select_related("store_return", "item", "unit")
    serializer_class = StoreReturnItemSerializer
    filterset_fields = ("store_return", "item", "unit")
    search_fields = ("store_return__return_no", "item__name", "item__sku")
    ordering_fields = ("quantity", "base_quantity", "created_at")

    def get_queryset(self):
        user = self.request.user
        employee = getattr(user, "employee_profile", None)
        if (
            not user.is_authenticated or user.is_superuser
            or user.groups.filter(name="System Administrator").exists()
            or not user.groups.filter(name="Store Keeper").exists()
            or not employee or not employee.is_active or not employee.branch_id
        ):
            return super().get_queryset().none()
        assigned = StoreKeeperAssignment.objects.filter(
            employee=employee, is_active=True, store__is_active=True,
            store__branch_id=employee.branch_id,
        ).values_list("store_id", flat=True)
        return super().get_queryset().filter(store_return__store_id__in=assigned)

    def _editable(self, store_return):
        _require_department_return_keeper(self.request.user, store_return.store)
        if store_return.inventory_changes_applied:
            raise ValidationError("Posted department return lines are immutable.")

    def perform_create(self, serializer):
        self._editable(serializer.validated_data["store_return"])
        serializer.save(created_by=self.request.user)

    def perform_update(self, serializer):
        current = serializer.instance
        self._editable(current.store_return)
        if (
            "store_return" in serializer.validated_data
            and serializer.validated_data["store_return"].pk != current.store_return_id
        ):
            raise ValidationError("Department return lines cannot be reassigned to another document.")
        serializer.save()

    def perform_destroy(self, instance):
        self._editable(instance.store_return)
        instance.delete()


def require_stocktake_store(user, store_id):
    if user.is_superuser or not user.is_active or not has_role(user, "Cost Controller") or has_role(user, "System Administrator", "Store Keeper", "Financial Manager", "General Manager"):
        raise PermissionDenied("Only Cost Control may manage physical inventory.")
    employee = getattr(user, "employee_profile", None)
    if not employee or not employee.is_active or not employee.branch_id:
        raise PermissionDenied("An active Cost Controller and property assignment are required.")
    if not StoreLocation.objects.filter(pk=store_id, branch_id=employee.branch_id, is_active=True, is_virtual_transit=False).exists():
        raise PermissionDenied("Select an active physical store in your property.")
    return employee


class StocktakeAccessPermission(IsAuthenticated):
    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        if request.user.is_superuser or has_role(request.user, "Store Keeper", "System Administrator"):
            return False
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return has_role(request.user, "Cost Controller", "Financial Manager", "General Manager")
        if getattr(view, "action", "") == "approve":
            return has_role(request.user, "Financial Manager") and not has_role(request.user, "Cost Controller")
        return has_role(request.user, "Cost Controller")


class StockCountViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = StockCount.objects.select_related(
        "store", "conducted_by__user", "approved_by", "created_by", "correction_of"
    )
    serializer_class = StockCountSerializer
    filterset_fields = ("store", "conducted_by", "approved_by", "status", "inventory_changes_applied")
    search_fields = ("count_no", "store__name", "note")
    ordering_fields = ("count_no", "count_date", "status", "created_at")

    permission_classes = (StocktakeAccessPermission,)

    def get_queryset(self):
        employee = getattr(self.request.user, "employee_profile", None)
        if not employee or not employee.is_active or not employee.branch_id:
            return self.queryset.none()
        return super().get_queryset().filter(store__branch_id=employee.branch_id)

    def _require_count_entry(self, count):
        require_stocktake_store(self.request.user, count.store_id)
        if count.inventory_changes_applied or count.status not in (
            StockCountStatus.DRAFT, StockCountStatus.IN_PROGRESS
        ):
            raise ValidationError("Submitted, approved, or booked stocktakes are locked.")

    def perform_update(self, serializer):
        self._require_count_entry(serializer.instance)
        if ("store" in serializer.validated_data
                and serializer.validated_data["store"].pk != serializer.instance.store_id):
            raise ValidationError("Cannot move an existing stocktake to another store.")
        if ("conducted_by" in serializer.validated_data
                and serializer.validated_data["conducted_by"].pk != serializer.instance.conducted_by_id):
            raise ValidationError("Cannot reassign the person conducting an existing count.")
        serializer.save()

    def perform_destroy(self, instance):
        self._require_count_entry(instance)
        instance.delete()

    def perform_create(self, serializer):
        store = serializer.validated_data["store"]
        employee = require_stocktake_store(self.request.user, store.pk)
        serializer.save(created_by=self.request.user, conducted_by=employee)

    @action(detail=True, methods=["post"])
    def populate(self, request, pk=None):
        stock_count = self.get_object()
        self._require_count_entry(stock_count)
        stock_count.populate_from_system_balances()
        return Response(self.get_serializer(stock_count).data)

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        stock_count = self.get_object()
        self._require_count_entry(stock_count)
        try:
            stock_count.submit()
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(stock_count).data)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        if (request.user.is_superuser
                or has_role(request.user, "System Administrator", "Store Keeper")
                or not has_role(request.user, "Financial Manager")):
            raise PermissionDenied("Only the Financial Manager may approve a submitted stocktake.")
        employee = getattr(request.user, "employee_profile", None)
        if not employee or not employee.is_active or not employee.branch_id:
            raise PermissionDenied("An active Financial Manager employee and property are required.")
        stock_count = self.get_object()
        if stock_count.conducted_by_id == employee.pk:
            raise PermissionDenied("You cannot approve a stocktake that you conducted.")
        try:
            stock_count.approve(approved_by=employee)
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(stock_count).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        stock_count = self.get_object()
        self._require_count_entry(stock_count)
        try:
            stock_count.cancel()
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(stock_count).data)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def reopen(self, request, pk=None):
        stock_count = self.get_object()
        require_stocktake_store(request.user, stock_count.store_id)
        reason = str(request.data.get("reason") or "").strip()
        if len(reason) < 8:
            raise ValidationError("Enter a clear correction reason of at least 8 characters.")
        stock_count = StockCount.objects.select_for_update().get(pk=stock_count.pk)
        if stock_count.inventory_changes_applied or stock_count.status == StockCountStatus.APPLIED:
            raise ValidationError(
                "Applied stocktakes cannot be reopened. Create a correction count instead."
            )
        if stock_count.status not in (StockCountStatus.SUBMITTED, StockCountStatus.APPROVED):
            raise ValidationError("Only a submitted or approved stocktake can be reopened.")
        previous_status = stock_count.status
        stock_count.status = StockCountStatus.IN_PROGRESS
        stock_count.approved_by = None
        stock_count.note = (
            f"{stock_count.note}\nReopened for correction: {reason}".strip()
        )
        stock_count.save(update_fields=("status", "approved_by", "note", "updated_at"))
        from apps.audit_logs.models import AuditLog
        AuditLog.objects.create(
            actor=request.user,
            action="stock_count_reopened",
            entity_type="inventory.StockCount",
            entity_id=stock_count.pk,
            metadata={
                "count_no": stock_count.count_no,
                "previous_status": previous_status,
                "reason": reason,
            },
            created_by=request.user,
        )
        return Response(self.get_serializer(stock_count).data)

    @action(detail=True, methods=["post"], url_path="create-correction")
    @transaction.atomic
    def create_correction(self, request, pk=None):
        source = self.get_object()
        employee = require_stocktake_store(request.user, source.store_id)
        reason = str(request.data.get("reason") or "").strip()
        if len(reason) < 8:
            raise ValidationError("Enter a clear correction reason of at least 8 characters.")
        source = StockCount.objects.select_for_update().get(pk=source.pk)
        if source.status != StockCountStatus.APPLIED or not source.inventory_changes_applied:
            raise ValidationError(
                "Use reopen for an unposted stocktake. Correction counts are for applied stocktakes."
            )
        open_correction = source.correction_counts.exclude(
            status__in=(StockCountStatus.CANCELLED, StockCountStatus.APPLIED)
        ).first()
        if open_correction:
            raise ValidationError(
                f"Correction count {open_correction.count_no} is already open for this stocktake."
            )
        correction = StockCount.objects.create(
            store=source.store,
            conducted_by=employee,
            count_date=timezone.localdate(),
            correction_of=source,
            correction_reason=reason,
            note=f"Correction of {source.count_no}: {reason}",
            created_by=request.user,
        )
        correction.populate_from_system_balances()
        from apps.audit_logs.models import AuditLog
        AuditLog.objects.create(
            actor=request.user,
            action="stock_count_correction_created",
            entity_type="inventory.StockCount",
            entity_id=correction.pk,
            metadata={
                "count_no": correction.count_no,
                "correction_of": str(source.pk),
                "source_count_no": source.count_no,
                "reason": reason,
            },
            created_by=request.user,
        )
        return Response(self.get_serializer(correction).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["get"], url_path="variance-export")
    def variance_export(self, request, pk=None):
        stock_count = self.get_object()
        if stock_count.status not in (StockCountStatus.SUBMITTED, StockCountStatus.APPROVED, StockCountStatus.APPLIED):
            raise ValidationError("Submit the physical count before exporting theoretical quantities and variances.")
        # DRF reserves the 'format' query parameter for renderer negotiation.
        output_format = str(request.query_params.get("output_format") or request.query_params.get("format") or "xlsx").lower()
        group_by = str(request.query_params.get("group_by") or "detail").lower()
        try:
            if output_format == "xlsx":
                output = build_stocktake_xlsx(stock_count, group_by)
                content_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                extension = "xlsx"
            elif output_format == "pdf":
                output = build_stocktake_pdf(stock_count, group_by)
                content_type = "application/pdf"
                extension = "pdf"
            else:
                raise ValidationError("Export format must be xlsx or pdf.")
        except ValueError as error:
            raise ValidationError(str(error)) from error
        response = HttpResponse(output.getvalue(), content_type=content_type)
        response["Content-Disposition"] = (
            f'attachment; filename="stocktake-{stock_count.count_no}-{group_by}.{extension}"'
        )
        return response

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def apply(self, request, pk=None):
        stock_count = self.get_object()
        require_stocktake_store(request.user, stock_count.store_id)
        from apps.inventory.stores_fulfillment import require_open_period
        require_open_period(stock_count.store.branch_id, timezone.localdate())
        stock_count = StockCount.objects.select_for_update().get(pk=stock_count.pk)
        if not stock_count.approved_by_id or stock_count.approved_by_id == stock_count.conducted_by_id:
            raise PermissionDenied("Independent Finance approval is required.")
        for line in stock_count.items.select_related("item"):
            if line.physical_quantity is None or line.variance == 0:
                continue
            balance = InventoryBalance.objects.select_for_update().filter(store_id=stock_count.store_id, item_id=line.item_id).first()
            if not balance or balance.weighted_average_cost <= 0:
                raise ValidationError(f"{line.item}: reconcile verified acquisition cost before posting.")
            if line.item.batch_tracking or line.item.expiry_tracking or InventoryBatch.objects.filter(store_id=stock_count.store_id, item_id=line.item_id).exists():
                raise ValidationError(f"{line.item}: reconcile batch quantities in the month-end inventory workflow before posting.")
        try:
            stock_count.apply_variances()
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(stock_count).data)


class StockCountItemViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = StockCountItem.objects.select_related("stock_count", "item", "item__base_unit")
    serializer_class = StockCountItemSerializer
    filterset_fields = ("stock_count", "item")
    search_fields = ("stock_count__count_no", "item__name", "item__sku")
    ordering_fields = ("system_quantity", "physical_quantity", "created_at")

    permission_classes = (StocktakeAccessPermission,)

    def _require_editable_count(self, stock_count):
        require_stocktake_store(self.request.user, stock_count.store_id)
        if stock_count.inventory_changes_applied or stock_count.status not in (
            StockCountStatus.DRAFT, StockCountStatus.IN_PROGRESS
        ):
            raise ValidationError("Submitted, approved, or booked stock counts are locked.")

    def perform_create(self, serializer):
        self._require_editable_count(serializer.validated_data["stock_count"])
        if serializer.validated_data.get("physical_quantity") is None:
            raise ValidationError("Explicit physical count required (zero is valid).")
        count = serializer.validated_data["stock_count"]
        item = serializer.validated_data["item"]
        if not item.is_active:
            raise ValidationError("Select an active article.")
        if StockCountItem.objects.filter(stock_count=count,item=item).exists():
            raise ValidationError("This article is already on the count sheet.")
        balance = InventoryBalance.objects.filter(store_id=count.store_id,item=item).first()
        serializer.save(
            created_by=self.request.user,
            system_quantity=balance.quantity_in_stock if balance else Decimal("0.0000"),
            unit_cost_snapshot=(
                balance.weighted_average_cost
                if balance and balance.weighted_average_cost > Decimal("0")
                else None
            ),
        )

    def perform_update(self, serializer):
        self._require_editable_count(serializer.instance.stock_count)
        if serializer.validated_data.get("physical_quantity", "unchanged") is None:
            raise ValidationError("Physical count cannot be blank; enter zero if none was found.")
        if ("stock_count" in serializer.validated_data
                and serializer.validated_data["stock_count"].pk != serializer.instance.stock_count_id):
            raise ValidationError("An existing count line cannot be moved to another count.")
        if "item" in serializer.validated_data and serializer.validated_data["item"].pk != serializer.instance.item_id:
            raise ValidationError("An existing count line cannot change its article.")
        serializer.save()

    def perform_destroy(self, instance):
        self._require_editable_count(instance.stock_count)
        instance.delete()

    def get_queryset(self):
        employee = getattr(self.request.user, "employee_profile", None)
        if not employee or not employee.is_active or not employee.branch_id:
            return self.queryset.none()
        return super().get_queryset().filter(stock_count__store__branch_id=employee.branch_id)


class SupplierPriceQuoteProposalViewSet(CreatedByModelMixin, ModelViewSet):
    """Buyer-drafted quotes are not published to the commercial price master."""

    queryset = SupplierPriceQuoteProposal.objects.select_related(
        "branch", "supplier", "item", "unit", "created_by"
    )
    serializer_class = SupplierPriceQuoteProposalSerializer
    permission_classes = (IsAuthenticated,)
    filterset_fields = ("status", "branch", "supplier", "item", "currency")
    search_fields = ("quotation_reference", "supplier__name", "item__name", "item__sku")

    @staticmethod
    def _is_buyer(user):
        return has_role(user, "Procurement Officer", "Procurement Manager", "Purchasing Officer")

    @staticmethod
    def _is_cost_controller(user):
        return has_role(user, "Cost Controller")

    def get_queryset(self):
        user = self.request.user
        employee = getattr(user, "employee_profile", None)
        if not employee or not employee.is_active or not employee.branch_id:
            return self.queryset.none()
        if not (self._is_buyer(user) or self._is_cost_controller(user)):
            return self.queryset.none()
        return self.queryset.filter(branch_id=employee.branch_id)

    def perform_create(self, serializer):
        if not self._is_buyer(self.request.user):
            raise PermissionDenied("Only Purchasing may propose supplier quotations.")
        employee = self.request.user.employee_profile
        serializer.save(created_by=self.request.user, branch=employee.branch)

    def perform_update(self, serializer):
        proposal = serializer.instance
        if (not self._is_buyer(self.request.user)
                or proposal.created_by_id != self.request.user.id
                or proposal.status not in ("draft", "rejected")):
            raise PermissionDenied("Only the originating Buyer can edit an unsubmitted quotation.")
        serializer.save()

    def perform_destroy(self, instance):
        if not self._is_buyer(self.request.user) or instance.created_by_id != self.request.user.id or instance.status != "draft":
            raise PermissionDenied("Only the Buyer may discard an unsubmitted quote.")
        instance.delete()

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        with transaction.atomic():
            proposal = SupplierPriceQuoteProposal.objects.select_for_update().get(
                pk=self.get_object().pk
            )
            if not self._is_buyer(request.user) or proposal.created_by_id != request.user.id:
                raise PermissionDenied("Only the originating Buyer can submit this quote.")
            if proposal.status not in ("draft", "rejected"):
                raise ValidationError("This quotation cannot be submitted again.")
            proposal.full_clean()
            proposal.status = "submitted"
            proposal.review_note = ""
            proposal.save(update_fields=["status", "review_note", "updated_at"])
        return Response(self.get_serializer(proposal).data)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        if not self._is_cost_controller(request.user) or request.user.is_superuser or has_role(request.user, "System Administrator"):
            raise PermissionDenied("Only Cost Control may publish a vendor quote to the price catalogue.")
        with transaction.atomic():
            proposal = SupplierPriceQuoteProposal.objects.select_for_update().get(
                pk=self.get_object().pk
            )
            if proposal.status != "submitted":
                raise ValidationError("Only a submitted vendor quote may be approved.")
            price = SupplierItemPrice.objects.select_for_update().filter(
                supplier=proposal.supplier, item=proposal.item
            ).first()
            if price:
                SupplierItemPriceHistory.objects.create(
                    supplier_item_price=price, supplier=price.supplier,
                    item=price.item, unit=price.unit,
                    unit_price=price.unit_price, discount_percent=price.discount_percent,
                    currency=price.currency, effective_from=price.effective_from,
                    effective_to=timezone.localdate(), changed_by=request.user,
                    source="approved_vendor_quote", created_by=request.user,
                )
            else:
                price = SupplierItemPrice(
                    supplier=proposal.supplier, item=proposal.item,
                    created_by=request.user,
                )
            price.unit = proposal.unit
            price.unit_price = proposal.unit_price
            price.discount_percent = proposal.discount_percent
            price.minimum_order_quantity = proposal.fixed_order_quantity
            price.quotation_reference = proposal.quotation_reference
            price.effective_from = proposal.valid_from
            price.quotation_valid_until = proposal.valid_to
            price.currency = proposal.currency
            price.is_active = True
            price.is_preferred = proposal.is_preferred
            price.full_clean()
            price.save()
            if proposal.is_preferred:
                SupplierItemPrice.objects.filter(
                    item=proposal.item, is_preferred=True
                ).exclude(pk=price.pk).update(is_preferred=False)
            proposal.status = "approved"
            proposal.reviewed_by = request.user
            proposal.reviewed_at = timezone.now()
            proposal.review_note = str(request.data.get("note", ""))[:1000]
            proposal.save(update_fields=["status", "reviewed_at", "reviewed_by", "review_note", "updated_at"])
        return Response(self.get_serializer(proposal).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        if not self._is_cost_controller(request.user):
            raise PermissionDenied("Only Cost Control can reject a vendor quotation.")
        note = str(request.data.get("note", "")).strip()
        if not note:
            raise ValidationError({"note": "A rejection reason is required."})
        with transaction.atomic():
            proposal = SupplierPriceQuoteProposal.objects.select_for_update().get(pk=self.get_object().pk)
            if proposal.status != "submitted":
                raise ValidationError("Only a submitted quotation may be rejected.")
            proposal.status = "rejected"
            proposal.review_note = note
            proposal.reviewed_by = request.user
            proposal.reviewed_at = timezone.now()
            proposal.save(update_fields=["status", "review_note", "reviewed_by", "reviewed_at", "updated_at"])
        return Response(self.get_serializer(proposal).data)
