from copy import copy
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import models, transaction
from django.db.models import Count, Sum
from django.utils import timezone
from rest_framework import serializers

from apps.inventory.models import (
    Category,
    DepartmentConsumption,
    InventoryBalance,
    InventoryBatch,
    Item,
    ItemUnitPrice,
    ReorderRule,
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
    StoreRequisition,
    StoreRequisitionItem,
    StoreReturn,
    StoreReturnItem,
    SupplierItemPrice,
    SupplierItemPriceHistory,
    SupplierPriceQuoteProposal,
    StoreKeeperAssignment,
    UnitOfMeasure,
)
from core.constants.choices import StoreRequisitionStatus, LedgerReferenceType


def validate_configured_item_unit(item, unit):
    if not item or not unit:
        return
    try:
        item.conversion_factor_for_unit(unit)
    except DjangoValidationError as error:
        detail = getattr(error, "message_dict", None) or getattr(error, "messages", None) or str(error)
        raise serializers.ValidationError(detail)


class CategorySerializer(serializers.ModelSerializer):
    parent_name = serializers.CharField(source="parent.name", read_only=True)
    hierarchy_level = serializers.IntegerField(read_only=True)
    group_type = serializers.CharField(read_only=True)
    hierarchy_path = serializers.CharField(read_only=True)
    children_count = serializers.SerializerMethodField()
    direct_item_count = serializers.SerializerMethodField()
    item_count = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = (
            "id",
            "name",
            "code",
            "parent",
            "parent_name",
            "hierarchy_level",
            "group_type",
            "hierarchy_path",
            "description",
            "is_active",
            "children_count",
            "direct_item_count",
            "item_count",
            "created_at",
            "updated_at",
            "created_by",
        )
        read_only_fields = (
            "id",
            "code",
            "parent_name",
            "hierarchy_level",
            "group_type",
            "hierarchy_path",
            "children_count",
            "direct_item_count",
            "item_count",
            "created_at",
            "updated_at",
            "created_by",
        )

    def _category_stats(self):
        if hasattr(self, "_cached_category_stats"):
            return self._cached_category_stats

        parent_by_id = dict(Category.objects.values_list("id", "parent_id"))
        children_by_id = {category_id: [] for category_id in parent_by_id}
        for category_id, parent_id in parent_by_id.items():
            if parent_id in children_by_id:
                children_by_id[parent_id].append(category_id)

        direct_counts = dict(
            Item.objects.values("category_id")
            .annotate(total=Count("id"))
            .values_list("category_id", "total")
        )
        totals = {}

        def total_for(category_id, path=None):
            if category_id in totals:
                return totals[category_id]
            path = set(path or ())
            if category_id in path:
                return direct_counts.get(category_id, 0)
            path.add(category_id)
            total = direct_counts.get(category_id, 0) + sum(
                total_for(child_id, path) for child_id in children_by_id[category_id]
            )
            totals[category_id] = total
            return total

        for category_id in parent_by_id:
            total_for(category_id)

        self._cached_category_stats = (children_by_id, direct_counts, totals)
        return self._cached_category_stats

    def get_children_count(self, category):
        children_by_id, _, _ = self._category_stats()
        return len(children_by_id.get(category.id, ()))

    def get_direct_item_count(self, category):
        _, direct_counts, _ = self._category_stats()
        return direct_counts.get(category.id, 0)

    def get_item_count(self, category):
        _, _, totals = self._category_stats()
        return totals.get(category.id, 0)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        parent = attrs.get("parent", getattr(self.instance, "parent", None))
        if parent and parent.parent_id:
            raise serializers.ValidationError(
                {
                    "parent": (
                        "Choose a major group as the parent. "
                        "The catalogue supports Major Group → Item Group → Items."
                    )
                }
            )
        if not self.instance or not parent:
            return attrs

        ancestor = parent
        visited = set()
        while ancestor and ancestor.pk not in visited:
            if ancestor.pk == self.instance.pk:
                raise serializers.ValidationError(
                    {"parent": "A category cannot be its own parent or descendant."}
                )
            visited.add(ancestor.pk)
            ancestor = ancestor.parent
        return attrs


class UnitOfMeasureSerializer(serializers.ModelSerializer):
    class Meta:
        model = UnitOfMeasure
        fields = "__all__"
        read_only_fields = ("id", "created_at", "updated_at", "created_by")


class ItemSerializer(serializers.ModelSerializer):
    base_unit_name = serializers.CharField(source="base_unit.name", read_only=True)
    base_unit_locked = serializers.SerializerMethodField()

    class Meta:
        model = Item
        fields = (
            "id",
            "category",
            "name",
            "sku",
            "brand",
            "description",
            "barcode",
            "unit",
            "base_unit",
            "base_unit_name",
            "base_unit_locked",
            "reorder_level",
            "maximum_level",
            "vat_applicable",
            "batch_tracking",
            "expiry_tracking",
            "requires_delivery_temperature",
            "business_type",
            "is_active",
            "created_at",
            "updated_at",
            "created_by",
        )
        read_only_fields = (
            "id",
            "base_unit_locked",
            "created_at",
            "updated_at",
            "created_by",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.context.get("allow_sku_input", False):
            self.fields["sku"].read_only = True
            self.fields["sku"].required = False

    def get_base_unit_locked(self, instance):
        return instance.has_base_unit_usage()

    def validate(self, attrs):
        attrs = super().validate(attrs)
        category = attrs.get("category", getattr(self.instance, "category", None))
        category_is_being_assigned = self.instance is None or "category" in attrs
        if category_is_being_assigned:
            if not category:
                raise serializers.ValidationError(
                    {"category": "Choose an Item Group before saving this item."}
                )
            if not category.parent_id:
                raise serializers.ValidationError(
                    {
                        "category": (
                            "Items cannot be attached directly to a Major Group. "
                            "Choose an Item Group under the required Major Group."
                        )
                    }
                )
        base_unit = attrs.get("base_unit", getattr(self.instance, "base_unit", None))
        if not base_unit:
            raise serializers.ValidationError(
                {"base_unit": "Base unit is required."}
            )
        if self.instance and self.instance.base_unit_id and base_unit.pk != self.instance.base_unit_id:
            if self.instance.has_base_unit_usage():
                raise serializers.ValidationError(
                    {
                        "base_unit": (
                            "The base stock unit cannot change after conversions, stock, or transactions exist. "
                            "Configure a purchase, issue, or alternate unit under Article Unit Conversions instead."
                        )
                    }
                )
        attrs["unit"] = base_unit.abbreviation or base_unit.name
        return attrs


class ItemUnitPriceSerializer(serializers.ModelSerializer):
    item_name = serializers.CharField(source="item.name", read_only=True)
    item_sku = serializers.CharField(source="item.sku", read_only=True)
    unit_name = serializers.CharField(source="unit.name", read_only=True)
    unit_abbreviation = serializers.CharField(source="unit.abbreviation", read_only=True)
    base_unit_name = serializers.CharField(source="item.base_unit.name", read_only=True)
    base_equivalent = serializers.SerializerMethodField()

    class Meta:
        model = ItemUnitPrice
        fields = (
            "id", "item", "item_name", "item_sku", "unit", "unit_name",
            "unit_abbreviation", "base_unit_name", "conversion_factor", "role",
            "selling_price", "is_active", "base_equivalent", "created_at",
            "updated_at", "created_by",
        )
        read_only_fields = (
            "id", "item_name", "item_sku", "unit_name", "unit_abbreviation",
            "base_unit_name", "base_equivalent", "created_at", "updated_at", "created_by",
        )

    def get_base_equivalent(self, instance):
        factor = format(instance.conversion_factor, "f").rstrip("0").rstrip(".")
        base_unit = instance.item.base_unit
        if not base_unit:
            return "Invalid configuration: no base stock unit"
        return (
            f"1 {instance.unit.abbreviation or instance.unit.name} = "
            f"{factor} "
            f"{base_unit.abbreviation or base_unit.name}"
        )

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if self.instance and self.instance.is_used_in_transactions():
            protected = ("item", "unit", "conversion_factor", "role", "is_active")
            changed = any(
                field in attrs and attrs[field] != getattr(self.instance, field)
                for field in protected
            )
            if changed:
                raise serializers.ValidationError(
                    "This conversion is already used by a transaction and cannot be changed or deactivated. Add a new unit definition instead."
                )
        values = {
            "item": attrs.get("item", getattr(self.instance, "item", None)),
            "unit": attrs.get("unit", getattr(self.instance, "unit", None)),
            "conversion_factor": attrs.get("conversion_factor", getattr(self.instance, "conversion_factor", Decimal("1.0000"))),
            "role": attrs.get("role", getattr(self.instance, "role", "alternate")),
            "selling_price": attrs.get("selling_price", getattr(self.instance, "selling_price", Decimal("0.00"))),
            "is_active": attrs.get("is_active", getattr(self.instance, "is_active", True)),
        }
        candidate = ItemUnitPrice(**values)
        try:
            candidate.clean()
        except DjangoValidationError as error:
            detail = getattr(error, "message_dict", None) or getattr(error, "messages", None) or str(error)
            raise serializers.ValidationError(detail)
        return attrs


class StoreLocationSerializer(serializers.ModelSerializer):
    class Meta:
        model = StoreLocation
        fields = "__all__"
        read_only_fields = ("id", "created_at", "updated_at", "created_by")

    def validate(self, attrs):
        branch = attrs.get("branch", getattr(self.instance, "branch", None))
        is_active = attrs.get("is_active", getattr(self.instance, "is_active", True))
        is_default = attrs.get("is_default", getattr(self.instance, "is_default", False))
        virtual = attrs.get("is_virtual_transit", getattr(self.instance, "is_virtual_transit", False))
        if virtual and (is_active or is_default):
            raise serializers.ValidationError("Virtual transit locations must remain inactive and non-default.")
        if is_default and not branch:
            raise serializers.ValidationError(
                {"is_default": "A default issuing store must belong to a branch."}
            )
        if is_default and not is_active:
            raise serializers.ValidationError(
                {"is_default": "The default issuing store must be active."}
            )
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        instance = super().create(validated_data)
        self._clear_other_defaults(instance)
        return instance

    @transaction.atomic
    def update(self, instance, validated_data):
        instance = super().update(instance, validated_data)
        self._clear_other_defaults(instance)
        return instance

    @staticmethod
    def _clear_other_defaults(instance):
        if not instance.is_default:
            return
        StoreLocation.objects.filter(
            branch=instance.branch,
            is_default=True,
        ).exclude(pk=instance.pk).update(is_default=False)


class StoreKeeperAssignmentSerializer(serializers.ModelSerializer):
    store_name = serializers.CharField(source="store.name", read_only=True)
    employee_name = serializers.SerializerMethodField()

    class Meta:
        model = StoreKeeperAssignment
        fields = (
            "id", "store", "store_name", "employee", "employee_name", "is_active",
            "created_at", "updated_at", "created_by",
        )
        read_only_fields = ("id", "store_name", "employee_name", "created_at", "updated_at", "created_by")

    def get_employee_name(self, assignment):
        return assignment.employee.user.get_full_name() or assignment.employee.user.username

    def validate(self, attrs):
        instance = self.instance or StoreKeeperAssignment(**attrs)
        for field, value in attrs.items():
            setattr(instance, field, value)
        try:
            instance.clean()
        except DjangoValidationError as error:
            detail = getattr(error, "message_dict", None) or getattr(error, "messages", None) or str(error)
            raise serializers.ValidationError(detail)
        return attrs


ISSUED_MOVEMENT_TYPES = (
    LedgerReferenceType.STOCK_ISSUE,
    LedgerReferenceType.STOCK_TRANSFER,
    LedgerReferenceType.TRANSIT_DISPATCH,
)
RESERVATION_STATUSES = (
    StoreRequisitionStatus.APPROVED,
    StoreRequisitionStatus.PARTIALLY_APPROVED,
    StoreRequisitionStatus.PARTIALLY_ISSUED,
)


def reservation_lines():
    return StoreRequisitionItem.objects.filter(
        requisition__status__in=RESERVATION_STATUSES,
        quantity_approved__gt=models.F("quantity_issued"),
    ).select_related(
        "requisition", "requisition__department", "requisition__requested_by__user"
    )


def allocation_record(line):
    return {
        "request_id": str(line.requisition_id),
        "request_number": line.requisition.requisition_no,
        "department": line.requisition.department.name,
        "requester": str(line.requisition.requested_by),
        "approved_quantity": line.quantity_approved,
        "issued_quantity": line.quantity_issued,
        "outstanding_quantity": line.outstanding_quantity,
        "status": line.requisition.status,
    }


class InventoryBalancePageSerializer(serializers.ListSerializer):
    """Batch only the already authorized, paginated item/store pairs."""

    def to_representation(self, data):
        view = self.context.get("view")
        if getattr(view, "action", None) != "list":
            return super().to_representation(data)
        rows = list(data)
        if not rows or len(rows) > 100:
            return super().to_representation(rows)
        pairs = {(row.item_id, row.store_id) for row in rows}
        items_by_store = {}
        for item_id, store_id in pairs:
            items_by_store.setdefault(store_id, set()).add(item_id)
        ledger_filter = models.Q()
        allocation_filter = models.Q()
        for store_id, item_ids in items_by_store.items():
            ledger_filter |= models.Q(store_id=store_id, item_id__in=item_ids)
            allocation_filter |= models.Q(requisition__store_id=store_id, item_id__in=item_ids)

        totals = {
            (row["item_id"], row["store_id"]): row["total"]
            for row in StockLedger.objects.filter(
                ledger_filter, reference_type__in=ISSUED_MOVEMENT_TYPES,
            ).order_by().values("item_id", "store_id").annotate(total=Sum("quantity_out"))
        }
        allocations = {}
        for line in reservation_lines().filter(allocation_filter):
            key = (line.item_id, line.requisition.store_id)
            allocations.setdefault(key, []).append(allocation_record(line))

        self.child._page_issued_totals = totals
        self.child._page_allocations = allocations
        try:
            return super().to_representation(rows)
        finally:
            del self.child._page_issued_totals
            del self.child._page_allocations


class InventoryBalanceSerializer(serializers.ModelSerializer):
    item_name = serializers.CharField(source="item.name", read_only=True)
    item_sku = serializers.CharField(source="item.sku", read_only=True)
    category_name = serializers.CharField(source="item.category.name", read_only=True)
    store_name = serializers.CharField(source="store.name", read_only=True)
    branch_name = serializers.CharField(source="store.branch.name", read_only=True, allow_null=True)
    base_unit_name = serializers.SerializerMethodField()
    unit_amount = serializers.DecimalField(source="weighted_average_cost", max_digits=15, decimal_places=4, read_only=True)
    total_value = serializers.SerializerMethodField()
    available_value = serializers.SerializerMethodField()

    def get_base_unit_name(self, balance):
        return (balance.item.base_unit.abbreviation or balance.item.base_unit.name) if balance.item.base_unit_id else balance.item.unit

    def get_total_value(self, balance):
        return str((balance.quantity_in_stock * balance.weighted_average_cost).quantize(Decimal("0.0001")))

    def get_available_value(self, balance):
        return str((balance.available_quantity * balance.weighted_average_cost).quantize(Decimal("0.0001")))

    weighted_average_cost = serializers.DecimalField(
        max_digits=15, decimal_places=4, read_only=True
    )
    is_below_reorder = serializers.BooleanField(read_only=True)
    available_quantity = serializers.DecimalField(max_digits=14, decimal_places=4, read_only=True)
    reserved_allocations = serializers.SerializerMethodField()
    calculated_reserved_quantity = serializers.SerializerMethodField()
    reservation_variance = serializers.SerializerMethodField()
    issued_transferred_quantity = serializers.SerializerMethodField()

    def get_issued_transferred_quantity(self, balance):
        # Posted outbound stock movements are the source of truth; pending
        # requisitions/reservations must not be counted as issued stock.
        # Exclude sales, waste, returns to vendors and adjustments.
        if hasattr(self, "_page_issued_totals"):
            return self._page_issued_totals.get(
                (balance.item_id, balance.store_id), Decimal("0.0000")
            )
        result = StockLedger.objects.filter(
            item_id=balance.item_id,
            store_id=balance.store_id,
            reference_type__in=ISSUED_MOVEMENT_TYPES,
        ).aggregate(total=Sum("quantity_out"))
        return result["total"] or Decimal("0.0000")

    def get_reserved_allocations(self, balance):
        if hasattr(self, "_page_allocations"):
            return self._page_allocations.get((balance.item_id, balance.store_id), [])
        cache = getattr(self, "_reserved_allocations_cache", {})
        if balance.pk in cache:
            return cache[balance.pk]
        lines = reservation_lines().filter(
            item_id=balance.item_id, requisition__store_id=balance.store_id
        )
        allocations = [allocation_record(line) for line in lines]
        cache[balance.pk] = allocations
        self._reserved_allocations_cache = cache
        return allocations

    def get_calculated_reserved_quantity(self, balance):
        return sum(
            (row["outstanding_quantity"] for row in self.get_reserved_allocations(balance)),
            Decimal("0.00"),
        )

    def get_reservation_variance(self, balance):
        return balance.quantity_reserved - self.get_calculated_reserved_quantity(balance)

    class Meta:
        model = InventoryBalance
        list_serializer_class = InventoryBalancePageSerializer
        fields = "__all__"
        read_only_fields = ("id", "is_below_reorder", "available_quantity", "quantity_quarantined", "reserved_allocations", "calculated_reserved_quantity", "reservation_variance", "created_at", "updated_at", "created_by")


class SupplierItemPriceSerializer(serializers.ModelSerializer):
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    item_name = serializers.CharField(source="item.name", read_only=True)
    item_sku = serializers.CharField(source="item.sku", read_only=True)
    unit_name = serializers.CharField(source="unit.name", read_only=True)
    category_id = serializers.UUIDField(source="item.category_id", read_only=True)
    category_name = serializers.CharField(source="item.category.name", read_only=True)
    base_unit_price = serializers.DecimalField(max_digits=15, decimal_places=2, read_only=True)
    is_lowest = serializers.SerializerMethodField()
    history_count = serializers.SerializerMethodField()

    def get_history_count(self, obj):
        if hasattr(obj, "_history_count"):
            return obj._history_count
        return obj.price_history.count()

    class Meta:
        model = SupplierItemPrice
        fields = (
            "id",
            "supplier",
            "supplier_name",
            "item",
            "item_name",
            "item_sku",
            "unit",
            "unit_name",
            "category_id",
            "category_name",
            "supplier_sku",
            "unit_price",
            "base_unit_price",
            "currency",
            "effective_from",
            "minimum_order_quantity",
            "lead_time_days",
            "is_preferred",
            "is_lowest",
            "history_count",
            "last_quoted_at",
            "quotation_reference",
            "quotation_valid_until",
            "is_active",
            "created_at",
            "updated_at",
            "created_by",
        )
        read_only_fields = (
            "id", "supplier_name", "item_name", "item_sku", "unit_name",
            "category_id", "category_name", "base_unit_price", "is_lowest", "history_count",
            "created_at", "updated_at", "created_by",
        )

    def validate(self, attrs):
        attrs = super().validate(attrs)
        supplier = attrs.get("supplier", getattr(self.instance, "supplier", None))
        item = attrs.get("item", getattr(self.instance, "item", None))
        if supplier and item:
            duplicate = SupplierItemPrice.objects.filter(supplier=supplier, item=item)
            if self.instance:
                duplicate = duplicate.exclude(pk=self.instance.pk)
            if duplicate.exists():
                raise serializers.ValidationError({
                    "item": "This supplier already has a quotation for this article. Edit the existing quotation instead."
                })
        self._validate_candidate(self.instance, attrs)
        return attrs

    @staticmethod
    def _validate_candidate(instance, attrs):
        # Validation must not mutate the persisted instance. Otherwise update()
        # sees the new price as the old price and loses the historical snapshot.
        candidate = copy(instance) if instance is not None else SupplierItemPrice()
        for field, value in attrs.items():
            setattr(candidate, field, value)
        try:
            candidate.clean()
        except DjangoValidationError as error:
            detail = getattr(error, "message_dict", None) or getattr(error, "messages", None) or str(error)
            raise serializers.ValidationError(detail) from error

    def get_is_lowest(self, obj):
        today = timezone.localdate()
        if (
            not obj.is_active
            or not obj.quotation_valid_until
            or obj.quotation_valid_until < today
            or obj.effective_from > today
        ):
            return False
        candidates = SupplierItemPrice.objects.filter(
            item=obj.item,
            is_active=True,
            currency=obj.currency,
            quotation_valid_until__gte=today,
            effective_from__lte=today,
        ).select_related("item", "unit")
        return obj.base_unit_price == min(
            (price.base_unit_price for price in candidates),
            default=None,
        )

    @transaction.atomic
    def update(self, instance, validated_data):
        # Lock the authoritative current quotation, then validate against it
        # and snapshot the previous commercial terms in the same transaction.
        instance = SupplierItemPrice.objects.select_for_update().get(pk=instance.pk)
        self._validate_candidate(instance, validated_data)
        old_price = instance.unit_price
        price_changed = any(
            field in validated_data and validated_data[field] != getattr(instance, field)
            for field in ("unit_price", "discount_percent", "unit", "currency")
        )
        if price_changed:
            request = self.context.get("request")
            SupplierItemPriceHistory.objects.create(
                supplier_item_price=instance,
                supplier=instance.supplier,
                item=instance.item,
                unit=instance.unit,
                unit_price=old_price,
                discount_percent=instance.discount_percent,
                currency=instance.currency,
                effective_from=instance.effective_from,
                effective_to=timezone.localdate(),
                changed_by=request.user if request and request.user.is_authenticated else None,
                source=self.context.get("quotation_history_source", "manual"),
            )
            validated_data.setdefault("effective_from", timezone.localdate())
        return super().update(instance, validated_data)


class SupplierItemPriceHistorySerializer(serializers.ModelSerializer):
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    item_name = serializers.CharField(source="item.name", read_only=True)
    unit_name = serializers.CharField(source="unit.name", read_only=True)
    changed_by_name = serializers.CharField(source="changed_by.get_full_name", read_only=True)

    class Meta:
        model = SupplierItemPriceHistory
        fields = "__all__"
        read_only_fields = tuple(field.name for field in SupplierItemPriceHistory._meta.fields)


class StockLedgerSerializer(serializers.ModelSerializer):
    item_name = serializers.CharField(source="item.name", read_only=True)
    item_sku = serializers.CharField(source="item.sku", read_only=True)
    store_name = serializers.CharField(source="store.name", read_only=True)
    accounting_date = serializers.SerializerMethodField()

    def get_accounting_date(self, instance):
        from django.utils import timezone
        return (instance.business_date or timezone.localtime(instance.created_at).date()).isoformat()

    net_quantity = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        read_only=True,
    )

    class Meta:
        model = StockLedger
        fields = (
            "id",
            "item",
            "item_name",
            "item_sku",
            "store",
            "store_name",
            "quantity_in",
            "quantity_out",
            "net_quantity",
            "reference_type",
            "reference_id",
            "note",
            "created_at",
            "accounting_date",
            "updated_at",
            "created_by",
        )
        read_only_fields = ("id", "net_quantity", "created_at", "updated_at", "created_by")

    def validate(self, attrs):
        quantity_in = attrs.get("quantity_in", getattr(self.instance, "quantity_in", Decimal("0")))
        quantity_out = attrs.get("quantity_out", getattr(self.instance, "quantity_out", Decimal("0")))
        if quantity_in > Decimal("0") and quantity_out > Decimal("0"):
            raise serializers.ValidationError(
                "A stock movement cannot be both inbound and outbound."
            )
        if quantity_in == Decimal("0") and quantity_out == Decimal("0"):
            raise serializers.ValidationError(
                "A stock movement must include quantity in or quantity out."
            )
        return attrs


class InventoryBatchSerializer(serializers.ModelSerializer):
    item_name = serializers.CharField(source="item.name", read_only=True)
    item_sku = serializers.CharField(source="item.sku", read_only=True)
    store_name = serializers.CharField(source="store.name", read_only=True)
    is_depleted = serializers.BooleanField(read_only=True)
    base_unit_name = serializers.SerializerMethodField()

    def get_base_unit_name(self, batch):
        return (batch.item.base_unit.abbreviation or batch.item.base_unit.name) if batch.item.base_unit_id else batch.item.unit

    class Meta:
        model = InventoryBatch
        fields = "__all__"
        read_only_fields = ("id", "is_depleted", "created_at", "updated_at", "created_by")


class StockTransferItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = StockTransferItem
        fields = "__all__"
        read_only_fields = ("id", "base_quantity", "created_at", "updated_at", "created_by")

    def validate(self, attrs):
        attrs = super().validate(attrs)
        validate_configured_item_unit(
            attrs.get("item", getattr(self.instance, "item", None)),
            attrs.get("unit", getattr(self.instance, "unit", None)),
        )
        return attrs


class StockTransferSerializer(serializers.ModelSerializer):
    total_quantity = serializers.DecimalField(
        max_digits=14,
        decimal_places=4,
        read_only=True,
    )

    class Meta:
        model = StockTransfer
        fields = "__all__"
        read_only_fields = (
            "id", "total_quantity", "inventory_changes_applied",
            "approved_by", "approved_at", "status",
            "dispatched_by", "dispatched_at", "received_by", "received_at",
            "requested_by", "created_at", "updated_at", "created_by",
        )

    def validate(self, attrs):
        attrs = super().validate(attrs)
        source = attrs.get("from_store", getattr(self.instance, "from_store", None))
        destination = attrs.get("to_store", getattr(self.instance, "to_store", None))
        if source and destination:
            if source.pk == destination.pk:
                raise serializers.ValidationError("Choose a different destination store.")
            if source.branch_id != destination.branch_id and (
                not source.branch.hotel_id or source.branch.hotel_id != destination.branch.hotel_id
            ):
                raise serializers.ValidationError(
                    "Transfers between different hotels require a separate approved accounting workflow."
                )
        if self.instance and (
            self.instance.status != "pending" or self.instance.approved_by_id
        ):
            raise serializers.ValidationError(
                "Approved or dispatched transfers cannot be changed."
            )
        return attrs


class StockAdjustmentItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = StockAdjustmentItem
        fields = "__all__"
        # A Store Keeper records a counted correction, never an invented valuation.
        # Finance must approve the impact; historical WAC is used for posting.
        read_only_fields = ("id", "unit_cost", "created_at", "updated_at", "created_by")

    def validate(self, attrs):
        attrs = super().validate(attrs)
        instance = self.instance or StockAdjustmentItem(**attrs)
        for field, value in attrs.items():
            setattr(instance, field, value)
        try:
            instance.clean()
        except DjangoValidationError as error:
            detail = getattr(error, "message_dict", None) or getattr(error, "messages", None) or str(error)
            raise serializers.ValidationError(detail)
        return attrs


class StockAdjustmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = StockAdjustment
        fields = "__all__"
        read_only_fields = (
            "id", "status", "approved_by", "approved_at", "rejection_reason",
            "created_at", "updated_at", "created_by",
        )

class ReorderRuleSerializer(serializers.ModelSerializer):
    current_stock = serializers.DecimalField(max_digits=14, decimal_places=4, read_only=True)
    needs_reorder = serializers.BooleanField(read_only=True)

    class Meta:
        model = ReorderRule
        fields = "__all__"
        read_only_fields = (
            "id",
            "current_stock",
            "needs_reorder",
            "created_at",
            "updated_at",
            "created_by",
        )


class StoreRequisitionItemSerializer(serializers.ModelSerializer):
    outstanding_quantity = serializers.DecimalField(max_digits=14, decimal_places=4, read_only=True)
    category_name = serializers.CharField(source="item.category.name", read_only=True)
    item_name = serializers.CharField(source="item.name", read_only=True)
    shortage_quantity = serializers.SerializerMethodField()
    line_status = serializers.SerializerMethodField()
    estimated_unit_cost = serializers.SerializerMethodField()
    estimated_total_cost = serializers.SerializerMethodField()

    def _valuation_cost(self, obj):
        if not obj.requisition.store_id:
            return None
        balance = InventoryBalance.objects.filter(
            item_id=obj.item_id, store_id=obj.requisition.store_id
        ).first()
        return balance.weighted_average_cost if balance else None

    def get_estimated_unit_cost(self, obj):
        return self._valuation_cost(obj)

    def get_estimated_total_cost(self, obj):
        cost = self._valuation_cost(obj)
        if cost is None:
            return None
        quantity = obj.hod_approved_quantity
        if quantity is None:
            quantity = obj.base_quantity_requested or obj.quantity_requested
        return cost * quantity

    def get_shortage_quantity(self, obj):
        approved = obj.quantity_approved or Decimal("0.00")
        issued = obj.quantity_issued or Decimal("0.00")
        remaining = max(Decimal("0.00"), approved - issued)
        if remaining <= 0:
            return Decimal("0.00")
        balance = InventoryBalance.objects.filter(
            item=obj.item,
            store=obj.requisition.store,
        ).first()
        available = balance.available_quantity if balance else Decimal("0.00")
        return max(Decimal("0.00"), remaining - available)

    def get_line_status(self, obj):
        requested = obj.department_approved_limit or Decimal("0.00")
        approved = obj.quantity_approved or Decimal("0.00")
        issued = obj.quantity_issued or Decimal("0.00")
        request_status = obj.requisition.status
        if obj.rejection_stage and approved == Decimal("0.00"):
            return "rejected"
        if issued >= approved > 0:
            return "issued"
        if issued > 0:
            return "partially_issued"
        if request_status in (StoreRequisitionStatus.DRAFT, StoreRequisitionStatus.REJECTED):
            return "draft"
        if request_status == StoreRequisitionStatus.PENDING_DEPARTMENT_APPROVAL:
            return "pending_department_approval"
        if approved == 0 and request_status == StoreRequisitionStatus.SUBMITTED:
            return "pending_stores_review"
        if approved < requested:
            return "partially_approved"
        if approved > 0:
            return "approved"
        return str(request_status)

    class Meta:
        model = StoreRequisitionItem
        fields = "__all__"
        read_only_fields = (
            "id",
            "base_quantity_requested",
            "hod_approved_quantity",
            "quantity_issued",
            "rejection_stage",
            "rejection_reason",
            "rejected_at",
            "rejected_by",
            "outstanding_quantity",
            "created_at",
            "updated_at",
            "created_by",
        )

    def validate(self, attrs):
        if self.instance and "requisition" in attrs and attrs["requisition"].pk != self.instance.requisition_id:
            raise serializers.ValidationError({"requisition": "A store request line cannot be reassigned to another document."})
        requisition = attrs.get("requisition") or getattr(self.instance, "requisition", None)
        item = attrs.get("item") or getattr(self.instance, "item", None)
        validate_configured_item_unit(
            item,
            attrs.get("unit", getattr(self.instance, "unit", None)),
        )
        if not requisition:
            return attrs
        if self.instance and requisition.status == StoreRequisitionStatus.SUBMITTED:
            disallowed = set(attrs) - {"quantity_approved", "storekeeper_comment"}
            if disallowed:
                raise serializers.ValidationError(
                    "Only the Store Keeper quantity and note can change at this stage."
                )
            if "quantity_approved" in attrs:
                hod_limit = self.instance.department_approved_limit
                if attrs["quantity_approved"] > hod_limit:
                    raise serializers.ValidationError({
                        "quantity_approved": f"Quantity cannot exceed the HOD-approved quantity ({hod_limit})."
                    })
                if (
                    self.instance.rejection_stage == "Store Keeper"
                    and attrs["quantity_approved"] > Decimal("0.00")
                ):
                    raise serializers.ValidationError({
                        "quantity_approved": "A Store Keeper-rejected item cannot be restored. Create a new request if the item is needed again."
                    })
                if (
                    self.instance.quantity_approved > Decimal("0.00")
                    and attrs["quantity_approved"] > self.instance.quantity_approved
                ):
                    raise serializers.ValidationError({
                        "quantity_approved": (
                            "Store Keeper can only retain or reduce the quantity already confirmed "
                            f"({self.instance.quantity_approved})."
                        )
                    })
        elif requisition.status not in (
            StoreRequisitionStatus.DRAFT,
            StoreRequisitionStatus.REJECTED,
        ):
            raise serializers.ValidationError(
                "Store request lines can only be changed while draft or during submitted line approval."
            )
        if requisition.status in (StoreRequisitionStatus.DRAFT, StoreRequisitionStatus.REJECTED):
            if attrs.get("quantity_approved", Decimal("0.00")) != Decimal("0.00") or attrs.get("storekeeper_comment"):
                raise serializers.ValidationError("Draft requester lines cannot set Stores approval quantities or comments.")
        duplicate = StoreRequisitionItem.objects.filter(
            requisition=requisition, item=item, unit=attrs.get("unit", getattr(self.instance, "unit", None))
        )
        if self.instance:
            duplicate = duplicate.exclude(pk=self.instance.pk)
        if item and duplicate.exists():
            raise serializers.ValidationError(
                {"item": "This Article is already on the store request. Edit the existing line instead."}
            )
        return attrs

class StoreRequisitionSerializer(serializers.ModelSerializer):
    store = serializers.PrimaryKeyRelatedField(
        queryset=StoreLocation.objects.filter(is_active=True), required=False, allow_null=True
    )
    store_name = serializers.SerializerMethodField()
    store_address = serializers.SerializerMethodField()

    def get_store_name(self, obj):
        return obj.store.name if obj.store_id else ""

    def get_store_address(self, obj):
        return obj.store.address if obj.store_id else ""

    class Meta:
        model = StoreRequisition
        fields = "__all__"
        extra_kwargs = {
            # Department requesters are always resolved from the authenticated
            # employee profile in validate(); clients must not have to submit
            # (or be able to impersonate) either relationship.
            "department": {"required": False},
            "requested_by": {"required": False},
        }
        read_only_fields = (
            "id",
            "requisition_no",
            "required_date",
            "status",
            "approved_by",
            "approved_at",
            "issued_at",
            "department_approved_at",
            "department_approved_by",
            "department_approval_comments",
            "approval_comments",
            "rejection_reason",
            "procurement_requisition",
            "created_at",
            "updated_at",
            "created_by",
        )

    def validate(self, attrs):
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return attrs

        user = request.user
        can_request_on_behalf = user.is_superuser or user.groups.filter(
            name="System Administrator"
        ).exists()
        if can_request_on_behalf:
            if not attrs.get("store", getattr(self.instance, "store", None)):
                raise serializers.ValidationError({"store": "Select the issuing store."})
            return attrs

        employee = getattr(user, "employee_profile", None)
        if not employee:
            raise serializers.ValidationError(
                "Your account is not connected to an employee profile."
            )
        if not employee.department_id:
            raise serializers.ValidationError(
                "Your employee profile is not assigned to a department."
            )
        if not employee.branch_id:
            raise serializers.ValidationError(
                "Your employee profile is not assigned to a branch."
            )

        store = attrs.get("store", getattr(self.instance, "store", None))
        if store and store.branch_id != employee.branch_id:
            raise serializers.ValidationError(
                {"store": "Choose an issuing store from your assigned branch."}
            )
        attrs["department"] = employee.department
        attrs["requested_by"] = employee
        return attrs


class StockIssueItemSerializer(serializers.ModelSerializer):
    def validate(self, attrs):
        if self.instance and self.instance.issue.inventory_changes_applied:
            raise serializers.ValidationError("Dispatched issue quantities cannot be modified.")
        return super().validate(attrs)

    class Meta:
        model = StockIssueItem
        fields = "__all__"
        read_only_fields = (
        "id", "item", "base_quantity", "dispatched_unit_cost",
        "created_at", "updated_at", "created_by",
    )

    def validate(self, attrs):
        attrs = super().validate(attrs)
        requisition_item = attrs.get(
            "requisition_item", getattr(self.instance, "requisition_item", None)
        )
        item = requisition_item.item if requisition_item else None
        validate_configured_item_unit(
            item,
            attrs.get("unit", getattr(self.instance, "unit", None)),
        )
        return attrs


class StockIssueSerializer(serializers.ModelSerializer):
    def validate(self, attrs):
        if self.instance and self.instance.inventory_changes_applied:
            raise serializers.ValidationError(
                "A dispatched issue cannot be edited. Use the signed pickup workflow."
            )
        return super().validate(attrs)

    class Meta:
        model = StockIssue
        fields = "__all__"
        read_only_fields = (
            "id",
            "issue_no",
            "issue_date",
            "inventory_changes_applied",
            "fulfillment_status",
            "transit_store",
            "dispatched_at",
            "signed_at",
            "received_by",
            "received_by_name",
            "created_at",
            "updated_at",
            "created_by",
        )


class StoreReturnItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = StoreReturnItem
        fields = "__all__"
        read_only_fields = ("id", "base_quantity", "created_at", "updated_at", "created_by")

    def validate(self, attrs):
        attrs = super().validate(attrs)
        validate_configured_item_unit(
            attrs.get("item", getattr(self.instance, "item", None)),
            attrs.get("unit", getattr(self.instance, "unit", None)),
        )
        return attrs


class DepartmentConsumptionSerializer(serializers.ModelSerializer):
    total_cost = serializers.DecimalField(max_digits=15, decimal_places=2, read_only=True)

    class Meta:
        model = DepartmentConsumption
        fields = "__all__"
        read_only_fields = (
            "id", "total_cost", "created_at", "updated_at", "created_by",
        )


class StoreReturnSerializer(serializers.ModelSerializer):
    class Meta:
        model = StoreReturn
        fields = "__all__"
        read_only_fields = (
            "id",
            "return_no",
            "return_date",
            "inventory_changes_applied",
            "received_by",
            "created_at",
            "updated_at",
            "created_by",
        )


class StockCountItemSerializer(serializers.ModelSerializer):
    # Expose article master details alongside the relational item UUID.
    # Blind counters can identify goods without viewing theoretical stock.
    item_name = serializers.CharField(source="item.name", read_only=True)
    item_sku = serializers.CharField(source="item.sku", read_only=True)
    unit_name = serializers.SerializerMethodField()
    item_group_name = serializers.SerializerMethodField()
    major_group_name = serializers.SerializerMethodField()
    variance = serializers.DecimalField(max_digits=14, decimal_places=4, read_only=True)
    unit_cost = serializers.DecimalField(
        source="unit_cost_snapshot", max_digits=15, decimal_places=4, read_only=True
    )
    theoretical_value = serializers.DecimalField(max_digits=29, decimal_places=4, read_only=True)
    actual_value = serializers.DecimalField(max_digits=29, decimal_places=4, read_only=True)
    variance_value = serializers.DecimalField(max_digits=29, decimal_places=4, read_only=True)
    valuation_status = serializers.SerializerMethodField()

    def get_unit_name(self, instance):
        unit = instance.item.base_unit
        return (unit.abbreviation or unit.name) if unit else instance.item.unit

    def get_item_group_name(self, instance):
        category = instance.item.category
        return category.name if category.parent_id else "Unassigned item group"

    def get_major_group_name(self, instance):
        category = instance.item.category
        return category.parent.name if category.parent_id else category.name

    def get_valuation_status(self, instance):
        return "valued" if instance.unit_cost_snapshot is not None else "cost_unavailable"

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if user and user.is_authenticated and (
            user.groups.filter(name__in=("Department Supervisor", "Outlet Supervisor", "Supervisor", "Store Keeper")).exists()
            or instance.stock_count.status in ("draft", "in_progress")
        ):
            for field in (
                "system_quantity", "variance", "variance_value",
                "unit_cost", "cost", "theoretical_value", "actual_value",
                "valuation_status", "unit_cost_snapshot",
            ):
                data.pop(field, None)
        return data

    class Meta:
        model = StockCountItem
        fields = "__all__"
        read_only_fields = (
            "id", "variance", "system_quantity", "unit_cost_snapshot",
            "created_at", "updated_at", "created_by",
        )


class StockCountSerializer(serializers.ModelSerializer):
    store_name = serializers.CharField(source="store.name", read_only=True)
    conducted_by_name = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()

    def get_conducted_by_name(self, obj):
        user = obj.conducted_by.user
        return user.get_full_name() or user.username

    def get_created_by_name(self, obj):
        user = obj.created_by
        return (user.get_full_name() or user.username) if user else None

    class Meta:
        model = StockCount
        fields = "__all__"
        read_only_fields = (
            "id",
            "count_no",
            "conducted_by",
            "approved_by",
            "status",
            "inventory_changes_applied",
            "correction_of",
            "correction_reason",
            "created_at",
            "updated_at",
            "created_by",
        )

    def validate_count_date(self, value):
        if value > timezone.localdate():
            raise serializers.ValidationError("A physical count date cannot be in the future.")
        return value


class SupplierPriceQuoteProposalSerializer(serializers.ModelSerializer):
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    item_name = serializers.CharField(source="item.name", read_only=True)
    item_sku = serializers.CharField(source="item.sku", read_only=True)

    class Meta:
        model = SupplierPriceQuoteProposal
        fields = "__all__"
        read_only_fields = (
            "id", "created_by", "branch", "status", "reviewed_at",
            "reviewed_by", "review_note", "created_at", "updated_at",
        )

    def validate(self, attrs):
        candidate = SupplierPriceQuoteProposal(**attrs)
        if self.instance:
            for field in ("item", "unit", "supplier", "discount_percent", "valid_from", "valid_to"):
                if field not in attrs:
                    setattr(candidate, field, getattr(self.instance, field))
        try:
            candidate.clean()
        except DjangoValidationError as error:
            raise serializers.ValidationError(getattr(error, "message_dict", None) or error.messages)
        return attrs
