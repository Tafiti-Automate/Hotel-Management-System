import uuid
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models.functions import Coalesce, TruncDate
from django.utils import timezone

from core.constants.choices import (
    ArticleUnitRole,
    ItemBusinessType,
    LedgerReferenceType,
    StockAdjustmentStatus,
    StockCountStatus,
    StockTransferStatus,
    StoreRequisitionStatus,
)
from core.mixins.models import BaseModel
from core.validators.quantities import (
    validate_non_negative_decimal,
    validate_positive_decimal,
)


class Category(BaseModel):
    name = models.CharField(max_length=100, unique=True)
    code = models.CharField(max_length=30, unique=True, blank=True)
    parent = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        related_name="children",
        null=True,
        blank=True,
    )
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta(BaseModel.Meta):
        verbose_name_plural = "categories"
        ordering = ("name",)
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(id=models.F("parent_id")),
                name="category_cannot_parent_itself",
            )
        ]

    def clean(self):
        super().clean()
        ancestor = self.parent
        visited = {self.pk}
        while ancestor:
            if ancestor.pk in visited:
                raise ValidationError(
                    {"parent": "A category cannot be its own parent or descendant."}
                )
            visited.add(ancestor.pk)
            ancestor = ancestor.parent
        if self.parent_id and self.parent.parent_id:
            raise ValidationError(
                {
                    "parent": (
                        "An item group must belong directly to a major group. "
                        "Major groups cannot have a parent."
                    )
                }
            )

    @property
    def hierarchy_level(self):
        """Zero-based catalogue level used by the API and client tree."""
        return 1 if self.parent_id else 0

    @property
    def group_type(self):
        return "Item Group" if self.parent_id else "Major Group"

    @property
    def hierarchy_path(self):
        return f"{self.parent.name} › {self.name}" if self.parent_id else self.name

    @classmethod
    def next_code(cls, name, exclude_id=None):
        base = "".join(character for character in name.upper() if character.isalnum())[:3]
        base = base or "CAT"
        candidate = base
        suffix = 2
        existing = cls.objects.all()
        if exclude_id:
            existing = existing.exclude(pk=exclude_id)
        while existing.filter(code=candidate).exists():
            candidate = f"{base}-{suffix}"
            suffix += 1
        return candidate

    def save(self, *args, **kwargs):
        # Catalogue codes are system references, not user-entered values.
        # Existing codes remain untouched, while every new Major Group or Item
        # Group receives a unique code derived from its name.
        self.code = (
            self.next_code(self.name, exclude_id=self.pk)
            if self._state.adding or not self.code
            else self.code.strip().upper()
        )
        self.clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class UnitOfMeasure(BaseModel):
    name = models.CharField(max_length=50, unique=True)
    abbreviation = models.CharField(max_length=10)
    is_active = models.BooleanField(default=True)

    class Meta(BaseModel.Meta):
        ordering = ("name",)

    def __str__(self):
        return self.name


class Item(BaseModel):
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="items",
    )
    name = models.CharField(max_length=255)
    sku = models.CharField(max_length=50, unique=True, blank=True)
    brand = models.CharField(max_length=80, blank=True)
    description = models.TextField(blank=True)
    barcode = models.CharField(max_length=100, unique=True, blank=True, null=True)
    unit = models.CharField(max_length=50)
    base_unit = models.ForeignKey(
        UnitOfMeasure,
        on_delete=models.PROTECT,
        related_name="base_items",
        null=True,
        blank=True,
    )
    reorder_level = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        validators=[validate_non_negative_decimal],
    )
    maximum_level = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        null=True,
        blank=True,
        validators=[validate_non_negative_decimal],
        help_text="Optional maximum stock holding in base units.",
    )
    vat_applicable = models.BooleanField(
        default=False,
        help_text="Whether this Article is VAT-taxable for future LPO lines; choose explicitly in the Article master.",
    )
    batch_tracking = models.BooleanField(default=False)
    expiry_tracking = models.BooleanField(default=False)
    requires_delivery_temperature = models.BooleanField(
        default=False,
        help_text="Receiving must record the observed HACCP delivery temperature for this Article.",
    )
    business_type = models.CharField(
        max_length=30,
        choices=ItemBusinessType.choices,
        default=ItemBusinessType.CONSUMABLE_EXPENSE,
        help_text="Classifies whether the item is an operating expense, revenue/resale item, fixed asset, or service supply.",
    )
    is_active = models.BooleanField(default=True)

    class Meta(BaseModel.Meta):
        ordering = ("name",)

    def __str__(self):
        return f"{self.name} ({self.sku})"

    def save(self, *args, **kwargs):
        if not self.sku:
            prefix = "ITM"
            if self.category_id and self.category.name:
                prefix = self.category.name[:3].upper()
            last_item = (
                Item.objects.filter(sku__startswith=f"{prefix}-")
                .order_by("sku")
                .last()
            )
            next_number = 1
            if last_item and last_item.sku:
                try:
                    next_number = int(last_item.sku.split("-")[1]) + 1
                except (IndexError, ValueError):
                    next_number = 1
            self.sku = f"{prefix}-{next_number:04d}"
        super().save(*args, **kwargs)

    def clean(self):
        super().clean()
        if (
            self.maximum_level is not None
            and self.maximum_level < self.reorder_level
        ):
            raise ValidationError(
                {"maximum_level": "Maximum level cannot be lower than the reorder level."}
            )

    def has_base_unit_usage(self):
        """Return whether changing the counting unit would rewrite operational history."""
        if not self.pk:
            return False
        annotation_names = (
            "_has_unit_price_usage",
            "_has_inventory_balance_usage",
            "_has_purchase_requisition_usage",
            "_has_store_requisition_usage",
        )
        if all(hasattr(self, name) for name in annotation_names):
            return any(getattr(self, name) for name in annotation_names)
        return (
            self.unit_prices.exists()
            or self.inventory_balances.exists()
            or self.requisition_items.exists()
            or self.store_requisition_items.exists()
        )

    def conversion_factor_for_unit(self, unit):
        """Return an explicit, active conversion into this article's base stock unit."""
        if unit is None:
            return Decimal("1.0000")
        if not self.base_unit_id:
            raise ValidationError(
                {"unit": f"Configure a base stock unit for {self.name} before using another unit."}
            )
        if unit.pk == self.base_unit_id:
            return Decimal("1.0000")
        configured = self.unit_prices.filter(unit=unit, is_active=True).first()
        if not configured:
            raise ValidationError(
                {
                    "unit": (
                        f"{unit} is not an active configured unit for {self.name}. "
                        f"Add an Article unit conversion before using it."
                    )
                }
            )
        return configured.conversion_factor

    def quantity_in_base_units(self, quantity, unit=None):
        return ((quantity or Decimal("0.00")) * self.conversion_factor_for_unit(unit)).quantize(Decimal("0.0001"))


class ItemUnitPrice(BaseModel):
    item = models.ForeignKey(
        Item,
        on_delete=models.CASCADE,
        related_name="unit_prices",
    )
    unit = models.ForeignKey(
        UnitOfMeasure,
        on_delete=models.PROTECT,
        related_name="item_prices",
    )
    conversion_factor = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=Decimal("1.0000"),
        validators=[validate_positive_decimal],
        help_text="Number of base units represented by one selected unit.",
    )
    role = models.CharField(
        max_length=20,
        choices=ArticleUnitRole.choices,
        default=ArticleUnitRole.ALTERNATE,
    )
    selling_price = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        validators=[validate_non_negative_decimal],
        default=Decimal("0.00"),
    )
    is_active = models.BooleanField(default=True)

    class Meta(BaseModel.Meta):
        constraints = [
            models.UniqueConstraint(
                fields=("item", "unit"),
                name="unique_item_unit_price",
            )
            ,
            models.UniqueConstraint(
                fields=("item", "role"),
                condition=models.Q(role__in=(ArticleUnitRole.PURCHASE, ArticleUnitRole.ISSUE)),
                name="unique_primary_article_unit_role",
            ),
        ]
        ordering = ("item__name", "conversion_factor")

    def __str__(self):
        return f"{self.item} - {self.unit} x {self.conversion_factor}"

    def is_used_in_transactions(self):
        if not self.item_id or not self.unit_id:
            return False
        related_names = (
            "requisition_items",
            "quotation_items",
            "purchase_order_items",
            "supplier_return_items",
            "stock_transfer_items",
            "stock_adjustment_items",
            "store_requisition_items",
            "stock_issue_items",
            "store_return_items",
            "sale_items",
        )
        for related_name in related_names:
            manager = getattr(self.item, related_name, None)
            if manager is not None and manager.filter(unit_id=self.unit_id).exists():
                return True
        return False

    def clean(self):
        super().clean()
        if not self.item_id or not self.unit_id:
            return
        if not self.item.base_unit_id:
            raise ValidationError(
                {"item": "Set the article base stock unit before adding purchase or issue conversions."}
            )
        is_base_unit = self.unit_id == self.item.base_unit_id
        if is_base_unit and self.conversion_factor != Decimal("1.0000"):
            raise ValidationError(
                {"conversion_factor": "The base unit conversion factor must be 1."}
            )
        if is_base_unit and self.role != ArticleUnitRole.BASE:
            raise ValidationError(
                {"role": "The article base stock unit must use the Base unit role."}
            )
        if not is_base_unit and self.role == ArticleUnitRole.BASE:
            raise ValidationError(
                {"role": "Only the article's configured base stock unit can use the Base unit role."}
            )
        if not is_base_unit and self.conversion_factor <= Decimal("1.0000"):
            raise ValidationError(
                {
                    "conversion_factor": (
                        "A purchase, issue, or alternate unit must contain more than one base unit. "
                        "If it is smaller, choose a smaller base stock unit first."
                    )
                }
            )


class StoreLocation(BaseModel):
    branch = models.ForeignKey(
        "departments.Branch",
        on_delete=models.PROTECT,
        related_name="store_locations",
        null=True,
        blank=True,
    )
    name = models.CharField(max_length=100)
    address = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    is_default = models.BooleanField(default=False)
    is_virtual_transit = models.BooleanField(default=False)
    enable_menu_planning = models.BooleanField(default=False)
    permanent_inventory_pot_cos = models.BooleanField(default=False)
    is_to_budget = models.BooleanField(default=False)

    class Meta(BaseModel.Meta):
        constraints = [
            models.UniqueConstraint(
                fields=("branch", "name"),
                name="unique_branch_store_location",
            )
        ]
        ordering = ("branch__name", "name")

    def clean(self):
        super().clean()
        if self.is_virtual_transit and (self.is_active or self.is_default):
            raise ValidationError("A virtual transit store cannot be active or become a default issuing store.")

    def __str__(self):
        if self.branch:
            return f"{self.name} ({self.branch.name})"
        return self.name


class StoreKeeperAssignment(BaseModel):
    """Explicit operational ownership for a store.

    Store access is intentionally assigned per employee rather than inferred
    from the Store Keeper role.  A hotel can therefore operate several stores
    without exposing one store's requests or balances to another keeper.
    """

    store = models.ForeignKey(
        StoreLocation,
        on_delete=models.CASCADE,
        related_name="keeper_assignments",
    )
    employee = models.ForeignKey(
        "employees.Employee",
        on_delete=models.CASCADE,
        related_name="store_keeper_assignments",
    )
    is_active = models.BooleanField(default=True)

    class Meta(BaseModel.Meta):
        constraints = [
            models.UniqueConstraint(
                fields=("store", "employee"),
                name="unique_store_keeper_assignment",
            )
        ]
        ordering = ("store__name", "employee__user__username")

    def clean(self):
        super().clean()
        if self.store_id and self.employee_id:
            if self.store.branch_id and self.employee.branch_id and self.store.branch_id != self.employee.branch_id:
                raise ValidationError(
                    {"employee": "The Store Keeper must belong to the same branch as the store."}
                )

    def __str__(self):
        return f"{self.employee} → {self.store}"


class InventoryBalance(BaseModel):
    item = models.ForeignKey(
        Item,
        on_delete=models.CASCADE,
        related_name="inventory_balances",
    )
    store = models.ForeignKey(
        StoreLocation,
        on_delete=models.CASCADE,
        related_name="inventory_balances",
    )
    quantity_in_stock = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.00"),
        validators=[validate_non_negative_decimal],
    )
    quantity_reserved = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.00"),
        validators=[validate_non_negative_decimal],
    )
    quantity_quarantined = models.DecimalField(
        max_digits=14, decimal_places=4, default=Decimal("0.0000"),
        validators=[validate_non_negative_decimal],
        help_text="Reported supplier-return stock withheld from usable inventory.",
    )
    weighted_average_cost = models.DecimalField(
        max_digits=15, decimal_places=4, default=Decimal("0.0000"),
        validators=[validate_non_negative_decimal],
    )
    bin_location = models.CharField(
        max_length=80, blank=True, default="",
        help_text="Warehouse aisle / shelf / bin for picking order.",
    )
    reorder_level = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.00"),
        validators=[validate_non_negative_decimal],
    )
    last_updated = models.DateTimeField(auto_now=True)

    class Meta(BaseModel.Meta):
        constraints = [
            models.UniqueConstraint(
                fields=("item", "store"),
                name="unique_item_store_inventory_balance",
            )
        ]
        ordering = ("store__name", "item__name")

    @property
    def is_below_reorder(self):
        return self.quantity_in_stock <= self.reorder_level

    @property
    def available_quantity(self):
        return max(self.quantity_in_stock - self.quantity_reserved - self.quantity_quarantined, Decimal("0.00"))

    def save(self, *args, **kwargs):
        if (self.quantity_quarantined > 0 and
                self.quantity_in_stock < self.quantity_reserved + self.quantity_quarantined):
            raise ValidationError("Stock cannot be issued below reserved and quarantined quantities.")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.item} @ {self.store}: {self.quantity_in_stock}"


class SupplierItemPrice(BaseModel):
    supplier = models.ForeignKey(
        "vendors.Supplier",
        on_delete=models.CASCADE,
        related_name="item_prices",
    )
    item = models.ForeignKey(
        Item,
        on_delete=models.CASCADE,
        related_name="supplier_prices",
    )
    unit = models.ForeignKey(
        UnitOfMeasure,
        on_delete=models.PROTECT,
        related_name="supplier_item_prices",
        null=True,
        blank=True,
    )
    supplier_sku = models.CharField(
        max_length=80,
        blank=True,
        help_text="Supplier's own catalogue or product reference.",
    )
    unit_price = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        validators=[validate_positive_decimal],
    )
    discount_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal("0.00"),
        validators=[validate_non_negative_decimal],
    )
    minimum_order_quantity = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("1.00"),
        validators=[validate_positive_decimal],
    )
    lead_time_days = models.PositiveIntegerField(default=0)
    is_preferred = models.BooleanField(default=False)
    last_quoted_at = models.DateField(null=True, blank=True)
    quotation_reference = models.CharField(
        max_length=100,
        blank=True,
        help_text="Supplier quotation number or reference for this quoted price.",
    )
    quotation_valid_until = models.DateField(
        null=True,
        blank=True,
        help_text="Expiry date stated on the supplier quotation.",
    )
    effective_from = models.DateField(default=timezone.localdate)
    currency = models.CharField(max_length=10, default="UGX")
    is_active = models.BooleanField(default=True)

    class Meta(BaseModel.Meta):
        constraints = [
            models.UniqueConstraint(
                fields=("supplier", "item"),
                name="unique_supplier_item_price",
            ),
        ]
        ordering = ("item__name", "supplier__name")

    def __str__(self):
        return f"{self.supplier} - {self.item}: {self.unit_price}"

    def clean(self):
        super().clean()
        if self.unit_id and self.item_id:
            valid_unit = (
                self.item.base_unit_id == self.unit_id
                or ItemUnitPrice.objects.filter(
                    item_id=self.item_id,
                    unit_id=self.unit_id,
                    is_active=True,
                ).exists()
            )
            if not valid_unit:
                raise ValidationError(
                    {"unit": "Choose the article base unit or an active configured purchase unit."}
                )
        if self.discount_percent >= Decimal("100.00"):
            raise ValidationError({"discount_percent": "Discount must be below 100%."})
        if (
            self.quotation_valid_until
            and self.effective_from
            and self.quotation_valid_until < self.effective_from
        ):
            raise ValidationError(
                {"quotation_valid_until": "The quotation expiry cannot be before its effective date."}
            )

    @property
    def base_unit_price(self):
        """Comparable price expressed in the article's base stock unit."""
        factor = self.item.conversion_factor_for_unit(self.unit)
        discounted = self.unit_price * (Decimal("1.00") - self.discount_percent / Decimal("100.00"))
        return (discounted / factor).quantize(Decimal("0.01"))



class SupplierPriceQuoteProposal(BaseModel):
    """Purchasing Officer's vendor quote; only Cost Control may publish rates."""

    STATUS_DRAFT = "draft"
    STATUS_SUBMITTED = "submitted"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"
    STATUSES = (
        (STATUS_DRAFT, "Draft"),
        (STATUS_SUBMITTED, "Submitted for Cost Control"),
        (STATUS_APPROVED, "Approved"),
        (STATUS_REJECTED, "Rejected"),
    )

    branch = models.ForeignKey("departments.Branch", on_delete=models.PROTECT)
    supplier = models.ForeignKey("vendors.Supplier", on_delete=models.PROTECT)
    item = models.ForeignKey(Item, on_delete=models.PROTECT)
    unit = models.ForeignKey(UnitOfMeasure, on_delete=models.PROTECT, null=True, blank=True)
    quotation_reference = models.CharField(max_length=100, blank=True)
    currency = models.CharField(max_length=10, default="UGX")
    unit_price = models.DecimalField(max_digits=15, decimal_places=2, validators=[validate_positive_decimal])
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"), validators=[validate_non_negative_decimal])
    fixed_order_quantity = models.DecimalField(max_digits=14, decimal_places=4, default=Decimal("1.00"), validators=[validate_positive_decimal])
    valid_from = models.DateField(default=timezone.localdate)
    valid_to = models.DateField(null=True, blank=True)
    is_preferred = models.BooleanField(default=False)
    status = models.CharField(max_length=20, choices=STATUSES, default=STATUS_DRAFT)
    review_note = models.TextField(blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="reviewed_supplier_quotes")

    class Meta(BaseModel.Meta):
        ordering = ("-created_at",)

    def clean(self):
        super().clean()
        if self.discount_percent >= Decimal("100.00"):
            raise ValidationError({"discount_percent": "Discount must be below 100 percent."})
        if self.valid_to and self.valid_to < self.valid_from:
            raise ValidationError({"valid_to": "The quote expiration cannot precede its start date."})
        if self.item_id and self.unit_id:
            permitted = self.item.base_unit_id == self.unit_id or ItemUnitPrice.objects.filter(
                item_id=self.item_id, unit_id=self.unit_id, is_active=True
            ).exists()
            if not permitted:
                raise ValidationError({"unit": "Select the base unit or an active purchasing unit."})

    def __str__(self):
        return f"{self.item} · {self.supplier} · {self.quotation_reference or self.pk}"


class SupplierItemPriceHistory(BaseModel):
    """Immutable snapshot retained whenever a supplier catalogue price changes."""

    supplier_item_price = models.ForeignKey(
        SupplierItemPrice,
        on_delete=models.PROTECT,
        related_name="price_history",
    )
    supplier = models.ForeignKey("vendors.Supplier", on_delete=models.PROTECT)
    item = models.ForeignKey(Item, on_delete=models.PROTECT)
    unit = models.ForeignKey(UnitOfMeasure, on_delete=models.PROTECT, null=True, blank=True)
    unit_price = models.DecimalField(max_digits=15, decimal_places=2)
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    currency = models.CharField(max_length=10, default="UGX")
    effective_from = models.DateField()
    effective_to = models.DateField()
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="supplier_price_changes",
    )
    source = models.CharField(max_length=30, default="manual")

    class Meta(BaseModel.Meta):
        ordering = ("-effective_to", "-created_at")

    def __str__(self):
        return f"{self.supplier} - {self.item}: {self.unit_price} until {self.effective_to}"


class StockLedgerQuerySet(models.QuerySet):
    def with_accounting_date(self):
        return self.annotate(accounting_date=Coalesce("business_date", TruncDate("created_at")))


class StockLedger(BaseModel):
    objects = StockLedgerQuerySet.as_manager()
    business_date = models.DateField(null=True, blank=True, editable=False, db_index=True,
                                    help_text="Explicit cutoff date for controlled month-end variance posting.")
    item = models.ForeignKey(
        Item,
        on_delete=models.PROTECT,
        related_name="stock_movements",
    )
    store = models.ForeignKey(
        StoreLocation,
        on_delete=models.PROTECT,
        related_name="stock_movements",
        null=True,
        blank=True,
    )
    quantity_in = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.00"),
        validators=[validate_non_negative_decimal],
    )
    quantity_out = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.00"),
        validators=[validate_non_negative_decimal],
    )
    reference_type = models.CharField(
        max_length=50,
        choices=LedgerReferenceType.choices,
    )
    reference_id = models.UUIDField()
    # Immutable transaction-time valuation. NULL means historical cost evidence
    # was not recorded; old entries must not be backfilled using today's WAC.
    unit_cost_snapshot = models.DecimalField(
        max_digits=15, decimal_places=4, null=True, blank=True,
        validators=[validate_non_negative_decimal],
    )
    total_cost_snapshot = models.DecimalField(
        max_digits=20, decimal_places=4, null=True, blank=True,
        validators=[validate_non_negative_decimal],
    )
    wac_before = models.DecimalField(
        max_digits=15, decimal_places=4, null=True, blank=True,
        validators=[validate_non_negative_decimal],
    )
    wac_after = models.DecimalField(
        max_digits=15, decimal_places=4, null=True, blank=True,
        validators=[validate_non_negative_decimal],
    )
    note = models.TextField(blank=True)

    class Meta(BaseModel.Meta):
        ordering = ("-created_at",)

    @property
    def net_quantity(self):
        return self.quantity_in - self.quantity_out

    def clean(self):
        super().clean()
        snapshot_fields = (
            self.unit_cost_snapshot, self.total_cost_snapshot,
            self.wac_before, self.wac_after,
        )
        if any(value is not None for value in snapshot_fields) and not all(
            value is not None for value in snapshot_fields
        ):
            raise ValidationError(
                "A valued stock movement requires unit, total, before and after cost snapshots."
            )
        if all(value is not None for value in snapshot_fields):
            qty = self.quantity_in or self.quantity_out
            expected = (qty * self.unit_cost_snapshot).quantize(Decimal("0.0001"))
            if abs(expected - self.total_cost_snapshot) > Decimal("0.0001"):
                raise ValidationError("Historical stock ledger quantity and total valuation disagree.")
        if self.quantity_in > Decimal("0") and self.quantity_out > Decimal("0"):
            raise ValidationError("A stock movement cannot be both inbound and outbound.")
        if self.quantity_in == Decimal("0") and self.quantity_out == Decimal("0"):
            raise ValidationError("A stock movement must include quantity in or quantity out.")

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError(
                "Posted stock ledger entries are immutable. Create a reversing movement instead."
            )
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError(
            "Posted stock ledger entries cannot be deleted. Create a reversing movement instead."
        )

    def __str__(self):
        direction = "IN" if self.quantity_in else "OUT"
        quantity = self.quantity_in or self.quantity_out
        return f"{self.item} {direction} {quantity}"


class InventoryBatch(BaseModel):
    item = models.ForeignKey(
        Item,
        on_delete=models.CASCADE,
        related_name="inventory_batches",
    )
    store = models.ForeignKey(
        StoreLocation,
        on_delete=models.CASCADE,
        related_name="inventory_batches",
    )
    quantity = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        validators=[validate_positive_decimal],
    )
    remaining_quantity = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        validators=[validate_non_negative_decimal],
    )
    unit_cost = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        validators=[validate_non_negative_decimal],
    )
    received_date = models.DateField(auto_now_add=True)
    batch_number = models.CharField(max_length=100, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    delivery_temperature = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Temperature in degrees Celsius recorded when the batch was received.",
    )
    purchase_order_item = models.ForeignKey(
        "procurement.PurchaseOrderItem",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="inventory_batches",
    )

    class Meta(BaseModel.Meta):
        ordering = ("expiry_date", "received_date")

    @property
    def is_depleted(self):
        return self.remaining_quantity <= Decimal("0")

    def __str__(self):
        return f"{self.item} batch @ {self.store}: {self.remaining_quantity}/{self.quantity}"


class StockTransfer(BaseModel):
    from_store = models.ForeignKey(
        StoreLocation,
        on_delete=models.PROTECT,
        related_name="transfers_out",
    )
    to_store = models.ForeignKey(
        StoreLocation,
        on_delete=models.PROTECT,
        related_name="transfers_in",
    )
    requested_by = models.ForeignKey(
        "employees.Employee",
        on_delete=models.PROTECT,
        related_name="stock_transfer_requests",
        null=True,
        blank=True,
    )
    approved_by = models.ForeignKey(
        "employees.Employee",
        on_delete=models.SET_NULL,
        related_name="approved_stock_transfers",
        null=True,
        blank=True,
    )
    status = models.CharField(
        max_length=20,
        choices=StockTransferStatus.choices,
        default=StockTransferStatus.PENDING,
    )
    required_date = models.DateField(null=True, blank=True)
    note = models.TextField(blank=True)
    inventory_changes_applied = models.BooleanField(default=False)
    approved_at = models.DateTimeField(null=True, blank=True)
    dispatched_by = models.ForeignKey(
        "employees.Employee", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="dispatched_stock_transfers",
    )
    dispatched_at = models.DateTimeField(null=True, blank=True)
    received_by = models.ForeignKey(
        "employees.Employee", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="received_stock_transfers",
    )
    received_at = models.DateTimeField(null=True, blank=True)

    class Meta(BaseModel.Meta):
        ordering = ("-created_at",)

    @property
    def total_quantity(self):
        return sum(item.base_quantity for item in self.items.all())

    def clean(self):
        super().clean()
        if self.from_store_id and self.to_store_id:
            if self.from_store_id == self.to_store_id:
                raise ValidationError("Source and destination stores must be different.")
            # Branch transfers inside one hotel are operationally supported.
            # Different hotels require an explicit inter-hotel accounting policy.
            source_hotel = self.from_store.branch.hotel_id
            destination_hotel = self.to_store.branch.hotel_id
            if self.from_store.branch_id != self.to_store.branch_id and (
                not source_hotel or source_hotel != destination_hotel
            ):
                raise ValidationError(
                    "Transfers between different hotels require a separate approved accounting workflow."
                )

    def apply_inventory_changes(self):
        """Compatibility helper that can only complete an approved, dispatched transfer.

        It must never create its own approval or dispatch stock implicitly.
        """
        if self.status != StockTransferStatus.IN_TRANSIT or not self.approved_by_id:
            raise ValidationError("Approve and dispatch the transfer before booking its receipt.")
        self.receive()

    def approve(self, approved_by=None):
        if self.status != StockTransferStatus.PENDING or self.approved_by_id:
            raise ValidationError("Only a pending, unapproved transfer can be approved.")
        self.clean()
        if not self.items.exists():
            raise ValidationError("Add at least one item before approving the transfer.")
        self.approved_by = approved_by or self.approved_by
        if not self.approved_by_id:
            raise ValidationError("An approving employee is required.")
        self.approved_at = timezone.now()
        self.save(update_fields=["approved_by", "approved_at", "updated_at"])

    def dispatch(self, dispatched_by=None, require_approval=True):
        # The legacy require_approval=False flag is retained for call-site
        # compatibility, but never bypasses the approval requirement.
        if self.inventory_changes_applied:
            raise ValidationError("Inventory changes have already been applied.")
        if self.status != StockTransferStatus.PENDING:
            raise ValidationError("Only a pending transfer can be dispatched.")
        if not self.approved_by_id:
            raise ValidationError("The transfer must be approved before dispatch.")
        self.clean()

        with transaction.atomic():
            transfer = StockTransfer.objects.select_for_update().get(pk=self.pk)
            if transfer.status != StockTransferStatus.PENDING or transfer.inventory_changes_applied:
                raise ValidationError("Only a pending, unposted transfer may be dispatched.")
            if not transfer.approved_by_id:
                raise ValidationError("The transfer must be approved before dispatch.")
            transfer.clean()
            items = list(transfer.items.select_related("item").all())
            if not items:
                raise ValidationError("Add at least one item before dispatching the transfer.")
            for item in items:
                source_balance, _ = InventoryBalance.objects.select_for_update().get_or_create(
                    item=item.item,
                    store=transfer.from_store,
                    defaults={"quantity_in_stock": Decimal("0.00")},
                )
                if source_balance.available_quantity < item.base_quantity:
                    raise ValidationError(
                        f"Insufficient stock for {item.item} in {transfer.from_store}."
                    )
                departure_wac = source_balance.weighted_average_cost
                # Reject unvalued dispatch before any source quantity moves.
                # Otherwise Finance would discover the missing valuation only
                # at receipt, leaving stock stranded in virtual transit.
                if departure_wac <= Decimal("0"):
                    raise ValidationError(
                        f"Missing verified historical cost for {item.item} in "
                        f"{transfer.from_store}. Cost Control must resolve its "
                        "valuation before dispatching this transfer."
                    )
                known_cost = True
                source_balance.quantity_in_stock -= item.base_quantity
                source_balance.save(update_fields=["quantity_in_stock", "updated_at"])

                StockLedger.objects.create(
                    item=item.item,
                    store=transfer.from_store,
                    quantity_out=item.base_quantity,
                    reference_type=LedgerReferenceType.STOCK_TRANSFER,
                    reference_id=transfer.id,
                    unit_cost_snapshot=departure_wac if known_cost else None,
                    total_cost_snapshot=(item.base_quantity * departure_wac).quantize(Decimal("0.0001")) if known_cost else None,
                    wac_before=departure_wac if known_cost else None,
                    wac_after=departure_wac if known_cost else None,
                    note=f"Transfer to {transfer.to_store}",
                    created_by=transfer.created_by,
                )

            transfer.status = StockTransferStatus.IN_TRANSIT
            transfer.dispatched_by = dispatched_by or transfer.dispatched_by
            transfer.dispatched_at = timezone.now()
            transfer.save(update_fields=["status", "dispatched_by", "dispatched_at", "updated_at"])
            self.status = StockTransferStatus.IN_TRANSIT

    def receive(self, received_by=None):
        if self.inventory_changes_applied:
            raise ValidationError("Inventory changes have already been applied.")
        if self.status != StockTransferStatus.IN_TRANSIT or not self.approved_by_id:
            raise ValidationError("Only an approved, in-transit transfer can be received.")
        self.clean()

        with transaction.atomic():
            transfer = StockTransfer.objects.select_for_update().get(pk=self.pk)
            if transfer.status != StockTransferStatus.IN_TRANSIT:
                raise ValidationError("Only an in-transit transfer can be received.")
            # The dispatch ledger stores source valuation as immutable
            # evidence. Use it at receipt even if source WAC changed in transit.
            dispatch_rows = list(StockLedger.objects.filter(
                reference_type=LedgerReferenceType.STOCK_TRANSFER,
                reference_id=transfer.id, store=transfer.from_store,
                quantity_out__gt=Decimal("0"),
            ))
            transfer_lines = list(transfer.items.select_related("item").all())
            expected_by_item = {}
            for line in transfer_lines:
                expected_by_item[line.item_id] = (
                    expected_by_item.get(line.item_id, Decimal("0")) + line.base_quantity
                )
            # Check dispatch evidence BEFORE crediting any destination balance.
            # The same article can appear in several purchase/issue units, so
            # verify aggregate BASE units per article rather than per line.
            for item_id, expected in expected_by_item.items():
                source_lines = [row for row in dispatch_rows if row.item_id == item_id]
                source_quantity = sum((row.quantity_out for row in source_lines), Decimal("0"))
                if expected <= 0 or source_quantity != expected:
                    raise ValidationError(
                        "Transfer dispatch ledger does not reconcile to approved "
                        "base quantities. Receipt is blocked; investigate source stock."
                    )
                if not all(
                    row.unit_cost_snapshot is not None
                    and row.total_cost_snapshot is not None
                    for row in source_lines
                ):
                    raise ValidationError(
                        "Transfer source valuation is missing. Finance must resolve "
                        "the historical cost before receiving this transfer."
                    )
            for item in transfer_lines:
                item_dispatch = [row for row in dispatch_rows if row.item_id == item.item_id]
                priced = bool(item_dispatch) and all(
                    row.unit_cost_snapshot is not None for row in item_dispatch
                )
                source_qty = sum((row.quantity_out for row in item_dispatch), Decimal("0"))
                source_value = sum(
                    (row.total_cost_snapshot or Decimal("0") for row in item_dispatch),
                    Decimal("0"),
                )
                if priced and source_qty > 0:
                    incoming_wac = (source_value / source_qty).quantize(Decimal("0.0001"))
                else:
                    incoming_wac = None
                destination_balance, _ = InventoryBalance.objects.select_for_update().get_or_create(
                    item=item.item,
                    store=transfer.to_store,
                    defaults={"quantity_in_stock": Decimal("0.00")},
                )
                old_qty = destination_balance.quantity_in_stock
                old_wac = destination_balance.weighted_average_cost
                if incoming_wac is not None:
                    new_qty = old_qty + item.base_quantity
                    destination_balance.weighted_average_cost = (
                        (old_qty * old_wac + item.base_quantity * incoming_wac) / new_qty
                    ).quantize(Decimal("0.0001"))
                destination_balance.quantity_in_stock += item.base_quantity
                destination_balance.save(update_fields=[
                    "quantity_in_stock", "weighted_average_cost", "updated_at"
                ])
                StockLedger.objects.create(
                    item=item.item,
                    store=transfer.to_store,
                    quantity_in=item.base_quantity,
                    reference_type=LedgerReferenceType.STOCK_TRANSFER,
                    reference_id=transfer.id,
                    unit_cost_snapshot=incoming_wac,
                    total_cost_snapshot=(item.base_quantity * incoming_wac).quantize(Decimal("0.0001")) if incoming_wac is not None else None,
                    wac_before=old_wac if incoming_wac is not None else None,
                    wac_after=destination_balance.weighted_average_cost if incoming_wac is not None else None,
                    note=f"Transfer from {transfer.from_store}",
                    created_by=transfer.created_by,
                )

            transfer.inventory_changes_applied = True
            transfer.status = StockTransferStatus.COMPLETED
            transfer.received_by = received_by or transfer.received_by
            transfer.received_at = timezone.now()
            transfer.save(update_fields=["inventory_changes_applied", "status", "received_by", "received_at", "updated_at"])
            self.inventory_changes_applied = True
            self.status = StockTransferStatus.COMPLETED

    def __str__(self):
        return f"{self.from_store} to {self.to_store} ({self.status})"


class StockTransferItem(BaseModel):
    stock_transfer = models.ForeignKey(
        StockTransfer,
        on_delete=models.CASCADE,
        related_name="items",
    )
    item = models.ForeignKey(
        Item,
        on_delete=models.PROTECT,
        related_name="stock_transfer_items",
    )
    unit = models.ForeignKey(
        UnitOfMeasure,
        on_delete=models.PROTECT,
        related_name="stock_transfer_items",
        null=True,
        blank=True,
    )
    quantity = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        validators=[validate_positive_decimal],
    )
    base_quantity = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.00"),
        validators=[validate_positive_decimal],
    )

    class Meta(BaseModel.Meta):
        constraints = [
            models.UniqueConstraint(
                fields=("stock_transfer", "item", "unit"),
                name="unique_stock_transfer_item_unit",
            )
        ]
        ordering = ("item__name",)

    def save(self, *args, **kwargs):
        self.base_quantity = self.item.quantity_in_base_units(self.quantity, self.unit)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.item} x {self.base_quantity}"


class StockAdjustment(BaseModel):
    store = models.ForeignKey(
        StoreLocation,
        on_delete=models.PROTECT,
        related_name="stock_adjustments",
    )
    reference = models.CharField(max_length=100, blank=True, db_index=True)
    status = models.CharField(
        max_length=20,
        choices=StockAdjustmentStatus.choices,
        default=StockAdjustmentStatus.DRAFT,
    )
    reason = models.TextField(blank=True)
    note = models.TextField(blank=True)
    approved_by = models.ForeignKey(
        "employees.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_stock_adjustments",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True)

    class Meta(BaseModel.Meta):
        ordering = ("-created_at",)

    def submit(self):
        if self.status != StockAdjustmentStatus.DRAFT:
            raise ValidationError("Only a draft adjustment can be submitted.")
        if not self.items.exists():
            raise ValidationError("Add at least one adjustment line before submission.")
        self.status = StockAdjustmentStatus.PENDING
        self.save(update_fields=["status", "updated_at"])

    def approve(self, approved_by=None):
        if self.status != StockAdjustmentStatus.PENDING:
            raise ValidationError("Only a pending adjustment can be approved.")
        self.approved_by = approved_by or self.approved_by
        if not self.approved_by_id:
            raise ValidationError("An approving employee is required.")
        self.approved_at = timezone.now()
        self.status = StockAdjustmentStatus.APPROVED
        self.save(update_fields=["approved_by", "approved_at", "status", "updated_at"])

    def reject(self, reason=""):
        if self.status != StockAdjustmentStatus.PENDING:
            raise ValidationError("Only a pending adjustment can be rejected.")
        self.rejection_reason = reason
        self.status = StockAdjustmentStatus.CANCELLED
        self.save(update_fields=["rejection_reason", "status", "updated_at"])

    def apply(self):
        if self.status == StockAdjustmentStatus.APPLIED:
            raise ValidationError("Stock adjustment has already been applied.")
        if self.status != StockAdjustmentStatus.APPROVED:
            raise ValidationError("Only an approved stock adjustment can be applied.")

        with transaction.atomic():
            adjustment = StockAdjustment.objects.select_for_update().get(pk=self.pk)
            if adjustment.status != StockAdjustmentStatus.APPROVED:
                raise ValidationError("Only an approved, unapplied stock adjustment may be posted.")
            for item in adjustment.items.select_related("item").all():
                balance, _ = InventoryBalance.objects.select_for_update().get_or_create(
                    item=item.item,
                    store=adjustment.store,
                    defaults={"quantity_in_stock": Decimal("0.00")},
                )
                new_quantity = balance.quantity_in_stock + item.quantity_change
                if new_quantity < Decimal("0"):
                    raise ValidationError(f"Adjustment would make {item.item} stock negative.")
                if new_quantity < balance.quantity_reserved:
                    raise ValidationError(
                        f"Adjustment would reduce {item.item} to {new_quantity}, below "
                        f"{balance.quantity_reserved} reserved for approved department requests. "
                        "Cancel or fulfil those requests before reducing stock."
                    )
                # On a positive correction, a supplied verified unit cost is
                # preferred. Otherwise retain the pre-adjustment WAC. Missing
                # historical costs remain NULL rather than an invented zero.
                previous_wac = balance.weighted_average_cost
                unit_cost = item.unit_cost if item.unit_cost is not None else (
                    previous_wac if previous_wac > Decimal("0") else None
                )
                if item.quantity_change > 0 and unit_cost is not None:
                    balance.weighted_average_cost = (
                        (
                            balance.quantity_in_stock * previous_wac
                            + item.quantity_change * unit_cost
                        ) / new_quantity
                    ).quantize(Decimal("0.0001"))
                balance.quantity_in_stock = new_quantity
                balance.save(update_fields=[
                    "quantity_in_stock", "weighted_average_cost", "updated_at"
                ])

                StockLedger.objects.create(
                    item=item.item,
                    store=adjustment.store,
                    quantity_in=item.quantity_change if item.quantity_change > 0 else Decimal("0.00"),
                    quantity_out=abs(item.quantity_change) if item.quantity_change < 0 else Decimal("0.00"),
                    reference_type=LedgerReferenceType.STOCK_ADJUSTMENT,
                    reference_id=adjustment.id,
                    unit_cost_snapshot=unit_cost.quantize(Decimal("0.0001")) if unit_cost is not None else None,
                    total_cost_snapshot=(abs(item.quantity_change) * unit_cost.quantize(Decimal("0.0001"))).quantize(Decimal("0.0001")) if unit_cost is not None else None,
                    wac_before=previous_wac if unit_cost is not None else None,
                    wac_after=balance.weighted_average_cost if unit_cost is not None else None,
                    note=item.reason or adjustment.reason,
                    created_by=adjustment.created_by,
                )

            adjustment.status = StockAdjustmentStatus.APPLIED
            adjustment.save(update_fields=["status", "updated_at"])
            self.status = StockAdjustmentStatus.APPLIED

    def __str__(self):
        return self.reference or f"Adjustment {self.id}"


class StockAdjustmentItem(BaseModel):
    stock_adjustment = models.ForeignKey(
        StockAdjustment,
        on_delete=models.CASCADE,
        related_name="items",
    )
    item = models.ForeignKey(
        Item,
        on_delete=models.PROTECT,
        related_name="stock_adjustment_items",
    )
    unit = models.ForeignKey(
        UnitOfMeasure,
        on_delete=models.PROTECT,
        related_name="stock_adjustment_items",
        null=True,
        blank=True,
    )
    quantity_change = models.DecimalField(max_digits=14, decimal_places=4)
    unit_cost = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[validate_non_negative_decimal],
    )
    reason = models.TextField(blank=True)

    class Meta(BaseModel.Meta):
        constraints = [
            models.UniqueConstraint(
                fields=("stock_adjustment", "item", "unit"),
                name="unique_stock_adjustment_item_unit",
            )
        ]
        ordering = ("item__name",)

    def clean(self):
        super().clean()
        if self.unit_id and self.item_id and self.unit_id != self.item.base_unit_id:
            raise ValidationError(
                {"unit": "Stock adjustments must be entered in the article's base stock unit."}
            )

    def __str__(self):
        return f"{self.item} {self.quantity_change}"

class ReorderRule(BaseModel):
    item = models.ForeignKey(
        Item,
        on_delete=models.CASCADE,
        related_name="reorder_rules",
    )
    store = models.ForeignKey(
        StoreLocation,
        on_delete=models.CASCADE,
        related_name="reorder_rules",
        null=True,
        blank=True,
        help_text="Leave blank to use this rule as the default for all stores.",
    )
    minimum_level = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        validators=[validate_non_negative_decimal],
    )
    reorder_quantity = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        validators=[validate_positive_decimal],
    )
    preferred_supplier = models.ForeignKey(
        "vendors.Supplier",
        on_delete=models.PROTECT,
        related_name="preferred_reorder_rules",
        null=True,
        blank=True,
    )
    is_active = models.BooleanField(default=True)

    class Meta(BaseModel.Meta):
        constraints = [
            models.UniqueConstraint(
                fields=("item", "store"),
                name="unique_item_store_reorder_rule",
            )
        ]
        ordering = ("item__name", "store__name")

    def __str__(self):
        scope = self.store or "All stores"
        return f"{self.item} reorder rule - {scope}"

    @property
    def current_stock(self):
        balances = InventoryBalance.objects.filter(item=self.item)
        if self.store_id:
            balances = balances.filter(store=self.store)
        return sum(
            (balance.quantity_in_stock for balance in balances),
            Decimal("0.00"),
        )

    @property
    def needs_reorder(self):
        return self.is_active and self.current_stock <= self.minimum_level

    def create_purchase_requisition(
        self,
        *,
        requester=None,
        department=None,
        reason="",
        created_by=None,
    ):
        if not self.is_active:
            raise ValidationError("Inactive reorder rules cannot create purchase requisitions.")
        if not self.needs_reorder:
            raise ValidationError("Current stock is above the reorder minimum.")

        from apps.procurement.models import PurchaseRequisition, RequisitionItem
        from core.constants.choices import PRStatus, RequisitionType

        if RequisitionItem.objects.filter(
            item=self.item,
            requisition__status__in=(
                PRStatus.DRAFT,
                PRStatus.SUBMITTED,
                PRStatus.HOD_APPROVED,
                PRStatus.PROCUREMENT_APPROVED,
                PRStatus.FINANCE_APPROVED,
                PRStatus.DIRECTOR_APPROVED,
                PRStatus.APPROVED,
            ),
        ).exists():
            raise ValidationError(
                f"An open purchase requisition already exists for {self.item}."
            )

        supplier_price = SupplierItemPrice.objects.filter(
            item=self.item,
            supplier=self.preferred_supplier,
            is_active=True,
            effective_from__lte=timezone.localdate(),
        ).first()

        scope = self.store.name if self.store_id else "all stores"
        purchase_requisition = PurchaseRequisition.objects.create(
            request_type=RequisitionType.HOTEL_PURCHASE,
            requester=requester,
            department=department,
            preferred_supplier=self.preferred_supplier,
            reason=reason or f"Low stock reorder for {self.item} at {scope}.",
            created_by=created_by,
        )
        RequisitionItem.objects.create(
            requisition=purchase_requisition,
            item=self.item,
            quantity=self.reorder_quantity,
            estimated_unit_cost=(
                supplier_price.unit_price if supplier_price else Decimal("0.00")
            ),
            destination_type=RequisitionItem.DESTINATION_STORE,
            destination_store=self.store,
            created_by=created_by,
        )
        return purchase_requisition


class StoreRequisition(BaseModel):
    requisition_no = models.CharField(max_length=50, unique=True, blank=True)
    department = models.ForeignKey(
        "departments.Department",
        on_delete=models.PROTECT,
        related_name="store_requisitions",
    )
    store = models.ForeignKey(
        StoreLocation,
        on_delete=models.PROTECT,
        related_name="store_requisitions",
        null=True,
        blank=True,
        help_text="Destination store selected by the Store Keeper after Department Head approval.",
    )
    requested_by = models.ForeignKey(
        "employees.Employee",
        on_delete=models.PROTECT,
        related_name="store_requisitions",
    )
    approved_by = models.ForeignKey(
        "employees.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_store_requisitions",
    )
    department_approved_by = models.ForeignKey(
        "employees.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="department_approved_store_requisitions",
    )
    department_approved_at = models.DateTimeField(null=True, blank=True)
    department_approval_comments = models.TextField(blank=True)
    procurement_requisition = models.OneToOneField(
        "procurement.PurchaseRequisition",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="linked_store_requisition",
    )
    status = models.CharField(
        max_length=30,
        choices=StoreRequisitionStatus.choices,
        default=StoreRequisitionStatus.DRAFT,
    )
    required_date = models.DateField(null=True, blank=True)
    purpose = models.TextField(blank=True)
    rejection_reason = models.TextField(blank=True)
    approval_comments = models.TextField(blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    issued_at = models.DateTimeField(null=True, blank=True)

    class Meta(BaseModel.Meta):
        ordering = ("-created_at",)

    def __str__(self):
        return self.requisition_no or f"Store requisition {self.id}"

    def save(self, *args, **kwargs):
        # Document dates are system timestamps. Keep existing historical dates
        # intact, but do not accept a manually chosen date for a new request.
        if self._state.adding:
            self.required_date = timezone.localdate()
        if not self.requisition_no:
            from apps.procurement.models import ProcurementDocumentSequence

            sequence_value = ProcurementDocumentSequence.next_number("store_requisition")
            self.requisition_no = f"R-{int(sequence_value):05d}"
        super().save(*args, **kwargs)

    def submit(self, actor=None):
        if self.status not in (StoreRequisitionStatus.DRAFT, StoreRequisitionStatus.REJECTED):
            raise ValidationError("Only draft or rejected store requisitions can be submitted.")
        if not self.store_id:
            raise ValidationError("Select the issuing store before submitting this requisition.")
        if not self.store.is_active:
            raise ValidationError("The selected issuing store is not active.")
        requester_branch_id = getattr(self.requested_by, "branch_id", None)
        if requester_branch_id and self.store.branch_id != requester_branch_id:
            raise ValidationError("The issuing store must belong to the requester's branch.")
        if not self.items.exists():
            raise ValidationError("Store requisition must include at least one item.")
        self.status = StoreRequisitionStatus.PENDING_DEPARTMENT_APPROVAL
        self.department_approved_by = None
        self.department_approved_at = None
        self.department_approval_comments = ""
        self.rejection_reason = ""
        self.approved_by = None
        self.approved_at = None
        self.approval_comments = ""
        self.save(update_fields=[
            "status",
            "department_approved_by",
            "department_approved_at",
            "department_approval_comments",
            "rejection_reason",
            "approved_by",
            "approved_at",
            "approval_comments",
            "updated_at",
        ])
        self.items.update(
            hod_approved_quantity=None,
            quantity_approved=Decimal("0.00"),
            storekeeper_comment="",
            rejection_stage="",
            rejection_reason="",
            rejected_at=None,
            rejected_by=None,
        )
        from apps.notifications.services import notify_roles

        notify_roles(
            ("Department Head",),
            title=f"{self.requisition_no} needs department approval",
            message=(
                f"{self.requested_by} submitted a store request for {self.department}. "
                "Review the requested articles, quantities, and notes."
            ),
            branch=getattr(self.requested_by, "branch", None),
            department=self.department,
            created_by=actor,
            exclude_employee=self.requested_by,
        )

    def approve_department(self, approved_by, comments="", item_quantities=None):
        if self.status != StoreRequisitionStatus.PENDING_DEPARTMENT_APPROVAL:
            raise ValidationError(
                "Only requests awaiting Department Head approval can be approved here."
            )
        if not approved_by or approved_by.department_id != self.department_id:
            raise ValidationError(
                "The approver must be a Department Head in the requesting department."
            )
        requester_branch_id = getattr(self.requested_by, "branch_id", None)
        if requester_branch_id and approved_by.branch_id != requester_branch_id:
            raise ValidationError(
                "The approver must belong to the same branch as the requester."
            )
        if approved_by.pk == self.requested_by_id:
            raise ValidationError("A requester cannot approve their own store request.")

        with transaction.atomic():
            lines = list(self.items.select_for_update().order_by("pk"))
            if not lines:
                raise ValidationError("The requisition has no items to approve.")

            supplied = item_quantities is not None
            decision_map = {}
            if supplied:
                if not isinstance(item_quantities, (list, tuple)):
                    raise ValidationError("Item quantities must be supplied as a list.")
                for decision in item_quantities:
                    if not isinstance(decision, dict) or not decision.get("id"):
                        raise ValidationError("Each item decision must include the requisition item id.")
                    try:
                        quantity = Decimal(str(decision.get("approved_quantity", "0")))
                    except Exception as exc:
                        raise ValidationError("Department Head quantities must be valid numbers.") from exc
                    decision_map[str(decision["id"])] = {
                        "quantity": quantity,
                        "rejected": bool(decision.get("rejected")) or quantity == Decimal("0.00"),
                        "reason": str(decision.get("rejection_reason") or decision.get("reason") or "").strip(),
                    }

            positive = False
            for line in lines:
                if supplied:
                    if str(line.pk) not in decision_map:
                        raise ValidationError(f"Confirm the approved quantity for {line.item}.")
                    decision = decision_map[str(line.pk)]
                    quantity = decision["quantity"]
                    rejected = decision["rejected"]
                    rejection_reason = decision["reason"]
                else:
                    # Backward-compatible default for older clients/tests.
                    quantity = line.base_quantity_requested
                    rejected = False
                    rejection_reason = ""
                if quantity < 0 or quantity > line.base_quantity_requested:
                    raise ValidationError(
                        f"Department Head quantity for {line.item} must be between 0 and {line.base_quantity_requested}."
                    )
                if rejected and quantity != Decimal("0.00"):
                    raise ValidationError(f"A rejected item must have an approved quantity of zero: {line.item}.")
                if quantity == Decimal("0.00") and not rejection_reason:
                    raise ValidationError(f"Enter a reason for rejecting {line.item}.")
                now = timezone.now()
                line.hod_approved_quantity = quantity
                line.quantity_approved = Decimal("0.00")
                line.storekeeper_comment = ""
                type(line).objects.filter(pk=line.pk).update(
                    hod_approved_quantity=quantity,
                    quantity_approved=Decimal("0.00"),
                    storekeeper_comment="",
                    rejection_stage="Department Head" if quantity == Decimal("0.00") else "",
                    rejection_reason=rejection_reason if quantity == Decimal("0.00") else "",
                    rejected_at=now if quantity == Decimal("0.00") else None,
                    rejected_by_id=approved_by.user_id if quantity == Decimal("0.00") else None,
                    updated_at=now,
                )
                positive = positive or quantity > 0

            if not positive:
                raise ValidationError("Approve at least one item quantity, or reject the requisition instead.")

            approved_at = timezone.now()
            # Use a direct UPDATE for the requisition decision as well.  The normal
            # model save path emits document-wide post_save audit signals.  Those
            # signals are useful, but they are secondary to the HOD decision and
            # must never be able to roll back a valid approval in production.
            updated = type(self).objects.filter(
                pk=self.pk,
                status=StoreRequisitionStatus.PENDING_DEPARTMENT_APPROVAL,
            ).update(
                status=StoreRequisitionStatus.SUBMITTED,
                department_approved_by_id=approved_by.pk,
                department_approved_at=approved_at,
                department_approval_comments=comments or "",
                updated_at=approved_at,
            )
            if updated != 1:
                raise ValidationError(
                    "This requisition is no longer awaiting Department Head approval. Refresh and try again."
                )

            self.status = StoreRequisitionStatus.SUBMITTED
            self.department_approved_by = approved_by
            self.department_approved_at = approved_at
            self.department_approval_comments = comments or ""
            self.updated_at = approved_at

        # Audit and notifications are deliberately best-effort side effects.
        # They execute only after the approval transaction has committed and can
        # never change the success/failure of the business decision.
        try:
            from apps.audit_logs.models import AuditLog

            AuditLog.objects.create(
                actor=approved_by.user,
                action="department_requisition_hod_approved",
                entity_type="inventory.StoreRequisition",
                entity_id=self.pk,
                metadata={
                    "requisition_no": self.requisition_no,
                    "approved_by": str(approved_by.pk),
                    "item_quantities": {
                        str(line.pk): str(line.hod_approved_quantity) for line in lines
                    },
                    "comments": comments or "",
                },
                created_by=approved_by.user,
            )
        except Exception:
            import logging
            logging.getLogger(__name__).exception(
                "Audit logging failed after HOD approval for requisition %s",
                self.pk,
            )

        try:
            self._notify_stores(
                title=f"{self.requisition_no} needs Store Keeper action",
                message=(
                    f"The Department Head approved {self.department}'s request. "
                    "Confirm the destination store and the quantities to forward to Procurement."
                ),
                created_by=approved_by.user,
            )
        except Exception:
            import logging
            logging.getLogger(__name__).exception(
                "Store Keeper notification failed after approving requisition %s",
                self.pk,
            )

    def create_procurement_requisition(self, created_by=None, reason=""):
        """Create the Store Keeper predecessor document sent to Procurement.

        Procure only the remaining shortage after considering currently
        available store stock. The original requested, HOD-approved and
        Storekeeper-confirmed quantities remain unchanged for audit.
        """
        if self.status != StoreRequisitionStatus.SUBMITTED:
            raise ValidationError("Only an HOD-approved Department request can be sent to Procurement.")
        if self.procurement_requisition_id:
            raise ValidationError("A Store Keeper requisition already exists for this Department request.")
        if not self.items.exists():
            raise ValidationError("The Department request has no items.")
        if not self.store_id:
            raise ValidationError("Select the destination store before sending the requisition to Procurement.")

        from apps.procurement.models import PurchaseRequisition, RequisitionItem
        from core.constants.choices import ProcurementSource, RequisitionType

        decided_lines = []
        for line in self.items.select_related("item", "unit"):
            quantity = line.quantity_approved or Decimal("0.00")
            hod_limit = line.department_approved_limit
            if quantity < 0 or quantity > hod_limit:
                raise ValidationError(
                    f"Store Keeper quantity for {line.item} must be between 0 and the HOD-approved quantity {hod_limit}."
                )
            if hod_limit > 0 and quantity == 0 and not (line.storekeeper_comment or "").strip():
                raise ValidationError(
                    f"Enter a note if none of the HOD-approved quantity for {line.item} will be forwarded."
                )
            if quantity > 0:
                available_balance = InventoryBalance.objects.filter(
                    item=line.item, store=self.store,
                ).first()
                available = (
                    available_balance.available_quantity if available_balance
                    else Decimal("0.0000")
                )
                outstanding = max(Decimal("0.0000"), quantity - line.quantity_issued)
                shortfall = max(Decimal("0.0000"), outstanding - available)
                if shortfall > 0:
                    decided_lines.append((line, shortfall, available))
        if not decided_lines:
            raise ValidationError(
                "No purchase shortage remains after available store stock. "
                "Use the internal requisition approval and issue process."
            )

        purchase = PurchaseRequisition.objects.create(
            request_type=RequisitionType.DEPARTMENT,
            procurement_source=ProcurementSource.STORE_REQUISITION,
            source_store_requisition=self,
            requester=self.requested_by,
            department=self.department,
            branch=self.store.branch,
            expected_date=self.required_date,
            reason=reason or f"Store Keeper requisition from Department request {self.requisition_no}.",
            control_notes=(
                f"Predecessor Department request: {self.requisition_no}. "
                f"Destination store: {self.store}. Department quantities remain unchanged."
            ),
            created_by=created_by,
        )
        for line, quantity, available in decided_lines:
            RequisitionItem.objects.create(
                requisition=purchase,
                item=line.item,
                unit=line.item.base_unit,
                quantity=quantity,
                approved_quantity=quantity,
                estimated_unit_cost=Decimal("0.00"),
                description=(
                    f"Department requested {line.base_quantity_requested}; "
                    f"HOD approved {line.department_approved_limit}; "
                    f"Store Keeper confirmed {line.quantity_approved}; "
                    f"Available at handoff {available}; shortage ordered {quantity}. "
                    f"{line.storekeeper_comment or ''}"
                ).strip(),
                destination_type=RequisitionItem.DESTINATION_STORE,
                destination_store=self.store,
                created_by=created_by,
            )
        purchase.status = "approved"
        purchase.approved_at = timezone.now()
        purchase.save(update_fields=["status", "approved_at", "updated_at"])
        purchase.record_history(
            action="store_keeper_sent_to_procurement",
            previous_status="draft",
            actor=created_by,
            comments="Store Keeper confirmed destination and quantities and sent the linked requisition to Procurement.",
            metadata={"department_request": self.requisition_no, "destination_store": str(self.store_id)},
        )
        self.procurement_requisition = purchase
        self.status = StoreRequisitionStatus.AWAITING_PROCUREMENT
        self.approved_by = getattr(created_by, "employee_profile", None) if created_by else self.approved_by
        self.approved_at = timezone.now()
        self.approval_comments = reason or self.approval_comments
        self.save(update_fields=["procurement_requisition", "status", "approved_by", "approved_at", "approval_comments", "updated_at"])

        from apps.notifications.services import notify_roles
        notify_roles(
            ("Procurement Manager", "Procurement Officer"),
            title=f"{purchase.requisition_number} is ready for Procurement",
            message=(
                f"Store Keeper forwarded {self.requisition_no} for {self.department}. "
                "Select the vetted supplier, confirm current price, and prepare the LPO."
            ),
            branch=self.store.branch,
            created_by=created_by,
        )
        return purchase

    def create_shortage_purchase_requisition(self, created_by=None, reason=""):
        """Backward-compatible alias for older API/tests."""
        return self.create_procurement_requisition(created_by=created_by, reason=reason)

    def complete_after_procurement_receipt(self, actor=None):
        """Make delivered stock available for departmental issue, never close on GRN.

        The original request is fulfilled only by an acknowledged issue. A
        partial supplier delivery may release an approved request for partial
        issue; the issuing service still checks actual stock for every line.
        """
        if self.status != StoreRequisitionStatus.AWAITING_PROCUREMENT:
            return
        if not self.procurement_requisition_id or not self.store_id:
            raise ValidationError("The originating request needs a linked procurement requisition and store.")

        from apps.procurement.models import GoodsReceiptItem
        # A PO status alone cannot prove stock arrived at the destination.
        delivered = GoodsReceiptItem.objects.filter(
            goods_receipt__purchase_order__requisition_id=self.procurement_requisition_id,
            goods_receipt__status="posted",
            inventory_changes_applied=True,
            store_id=self.store_id,
        ).exists()
        if not delivered:
            return

        with transaction.atomic():
            source = type(self).objects.select_for_update().get(pk=self.pk)
            if source.status != StoreRequisitionStatus.AWAITING_PROCUREMENT:
                return
            source.status = StoreRequisitionStatus.APPROVED
            source.save(update_fields=["status", "updated_at"])
            self.status = source.status
        self._notify_stores(
            title=f"{self.requisition_no} received stock for departmental issue",
            message=(
                "Supplier goods have been posted to the store. Check available "
                "quantities, dispatch an issue voucher, and obtain the "
                "requesting Supervisor's signed pickup before completion."
            ),
            created_by=actor,
        )

    def resume_after_procurement(self, actor=None):
        """Compatibility endpoint for checking the GRN-to-issue handoff."""
        return self.complete_after_procurement_receipt(actor=actor)

    def approve(self, approved_by=None, comments=""):
        if self.status not in (StoreRequisitionStatus.SUBMITTED, StoreRequisitionStatus.PARTIALLY_APPROVED):
            raise ValidationError("Only submitted requisitions can be approved.")
        items = list(self.items.select_related("item", "unit").all())
        if not items:
            raise ValidationError("Store requisition must include at least one item.")
        with transaction.atomic():
            explicit_decisions = any(
                line.quantity_approved > Decimal("0.00") for line in items
            )
            for line in items:
                if not explicit_decisions:
                    line.quantity_approved = line.base_quantity_requested
                    line.save(update_fields=["quantity_approved", "updated_at"])
                if line.quantity_approved <= Decimal("0.00"):
                    continue
                balance, _ = InventoryBalance.objects.select_for_update().get_or_create(
                    item=line.item,
                    store=self.store,
                    defaults={"quantity_in_stock": Decimal("0.00")},
                )
                if balance.available_quantity < line.quantity_approved:
                    raise ValidationError(
                        f"Insufficient available stock to reserve {line.item}: "
                        f"{balance.available_quantity} available, {line.quantity_approved} requested."
                    )
                balance.quantity_reserved += line.quantity_approved
                balance.save(update_fields=["quantity_reserved", "updated_at"])
            from django.utils import timezone
            self.approved_by = approved_by or self.approved_by
            self.approved_at = timezone.now()
            self.approval_comments = comments
            fully_approved = all(
                line.quantity_approved == line.department_approved_limit for line in items
            )
            self.status = (
                StoreRequisitionStatus.APPROVED
                if fully_approved
                else StoreRequisitionStatus.PARTIALLY_APPROVED
            )
            self.save(update_fields=["approved_by", "approved_at", "approval_comments", "status", "updated_at"])

        from apps.notifications.services import notify_employee, notify_roles

        actor = approved_by.user if approved_by else None
        notify_employee(
            self.requested_by,
            title=f"{self.requisition_no} was approved by Stores",
            message="Stock has been reserved and the request is waiting to be picked and issued.",
            created_by=actor,
        )
        notify_roles(
            ("Store Keeper",),
            title=f"{self.requisition_no} is ready to pick and issue",
            message=f"Reserved stock for {self.department} is ready for picking and handover.",
            branch=self.store.branch,
            created_by=actor,
            exclude_employee=approved_by,
        )

    def reject(self, reason="", actor=None):
        if self.status not in (
            StoreRequisitionStatus.PENDING_DEPARTMENT_APPROVAL,
            StoreRequisitionStatus.SUBMITTED,
            StoreRequisitionStatus.PARTIALLY_APPROVED,
        ):
            raise ValidationError("Only submitted requisitions can be rejected.")
        self.status = StoreRequisitionStatus.REJECTED
        self.rejection_reason = reason
        self.save(update_fields=["status", "rejection_reason", "updated_at"])
        from apps.notifications.services import notify_employee

        notify_employee(
            self.requested_by,
            title=f"{self.requisition_no} was rejected",
            message=reason or "Open the request to review the decision and make corrections.",
            created_by=actor,
        )

    def cancel(self, actor=None):
        if self.status in (StoreRequisitionStatus.ISSUED, StoreRequisitionStatus.CANCELLED):
            raise ValidationError("Issued or already-cancelled requisitions cannot be cancelled.")
        with transaction.atomic():
            if self.status in (
                StoreRequisitionStatus.APPROVED,
                StoreRequisitionStatus.PARTIALLY_APPROVED,
                StoreRequisitionStatus.PARTIALLY_ISSUED,
            ):
                for line in self.items.select_related("item"):
                    outstanding = line.outstanding_quantity
                    if outstanding <= 0:
                        continue
                    balance = InventoryBalance.objects.select_for_update().filter(
                        item=line.item, store=self.store
                    ).first()
                    if balance:
                        balance.quantity_reserved = max(
                            Decimal("0.00"), balance.quantity_reserved - outstanding
                        )
                        balance.save(update_fields=["quantity_reserved", "updated_at"])
            self.status = StoreRequisitionStatus.CANCELLED
            self.save(update_fields=["status", "updated_at"])

    def _notify_stores(self, *, title, message, created_by=None):
        from apps.notifications.services import notify_employee, notify_roles

        branch = self.store.branch if self.store_id else getattr(self.requested_by, "branch", None)
        assignments = StoreKeeperAssignment.objects.select_related(
            "employee", "employee__user", "store"
        ).filter(
            is_active=True,
            store__is_active=True,
            employee__is_active=True,
            employee__user__is_active=True,
        )
        if branch is not None:
            assignments = assignments.filter(store__branch=branch)
        notifications = [
            notification
            for notification in (
                notify_employee(
                    assignment.employee,
                    title=title,
                    message=message,
                    created_by=created_by,
                )
                for assignment in assignments
            )
            if notification
        ]
        if notifications:
            return notifications
        return notify_roles(
            ("Store Keeper",),
            title=title,
            message=message,
            branch=branch,
            created_by=created_by,
        )

    def mark_issued_if_complete(self):
        items = list(self.items.all())
        if items and all(item.quantity_issued >= item.quantity_approved for item in items):
            from django.utils import timezone
            self.status = StoreRequisitionStatus.ISSUED
            self.issued_at = timezone.now()
            self.save(update_fields=["status", "issued_at", "updated_at"])
        elif any(item.quantity_issued > Decimal("0.00") for item in items):
            self.status = StoreRequisitionStatus.PARTIALLY_ISSUED
            self.save(update_fields=["status", "updated_at"])


class StoreRequisitionItem(BaseModel):
    requisition = models.ForeignKey(
        StoreRequisition,
        on_delete=models.CASCADE,
        related_name="items",
    )
    item = models.ForeignKey(
        Item,
        on_delete=models.PROTECT,
        related_name="store_requisition_items",
    )
    unit = models.ForeignKey(
        UnitOfMeasure,
        on_delete=models.PROTECT,
        related_name="store_requisition_items",
        null=True,
        blank=True,
    )
    quantity_requested = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        validators=[validate_positive_decimal],
    )
    base_quantity_requested = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.00"),
    )
    hod_approved_quantity = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        null=True,
        blank=True,
        validators=[validate_non_negative_decimal],
        help_text="Quantity approved by the Department Head; requester quantity remains unchanged.",
    )
    quantity_approved = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.00"),
        validators=[validate_non_negative_decimal],
    )
    quantity_issued = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.00"),
        validators=[validate_non_negative_decimal],
    )
    remarks = models.TextField(blank=True)
    storekeeper_comment = models.TextField(blank=True)
    rejection_stage = models.CharField(max_length=40, blank=True)
    rejection_reason = models.TextField(blank=True)
    rejected_at = models.DateTimeField(null=True, blank=True)
    rejected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="rejected_store_requisition_items",
    )

    class Meta(BaseModel.Meta):
        constraints = [
            models.UniqueConstraint(
                fields=("requisition", "item", "unit"),
                name="unique_store_requisition_item_unit",
            )
        ]
        ordering = ("item__name",)

    @property
    def outstanding_quantity(self):
        return max(Decimal("0.00"), self.quantity_approved - self.quantity_issued)

    @property
    def department_approved_limit(self):
        """Maximum quantity Stores may carry forward after the HOD decision."""
        if self.hod_approved_quantity is None:
            return self.base_quantity_requested
        return self.hod_approved_quantity

    def save(self, *args, **kwargs):
        self.base_quantity_requested = self.item.quantity_in_base_units(
            self.quantity_requested,
            self.unit,
        )
        if (
            self.hod_approved_quantity is not None
            and self.hod_approved_quantity > self.base_quantity_requested
        ):
            raise ValidationError("Department Head quantity cannot exceed the requester quantity.")
        if self.quantity_approved > self.department_approved_limit:
            raise ValidationError("Store Keeper quantity cannot exceed the Department Head approved quantity.")
        if self.quantity_issued > self.quantity_approved:
            raise ValidationError("Issued quantity cannot exceed approved quantity.")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.requisition} - {self.item} x {self.base_quantity_requested}"


class StockIssue(BaseModel):
    issue_no = models.CharField(max_length=50, unique=True, blank=True)
    requisition = models.ForeignKey(
        StoreRequisition,
        on_delete=models.PROTECT,
        related_name="stock_issues",
    )
    store = models.ForeignKey(
        StoreLocation,
        on_delete=models.PROTECT,
        related_name="stock_issues",
    )
    issued_by = models.ForeignKey(
        "employees.Employee",
        on_delete=models.PROTECT,
        related_name="stock_issues",
    )
    received_by = models.ForeignKey(
        "employees.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="received_stock_issues",
    )
    received_by_name = models.CharField(max_length=150, blank=True)
    STATUS_PACKED = "packed"
    STATUS_TRANSIT = "in_transit"
    STATUS_COMPLETED = "completed"
    FULFILLMENT_CHOICES = (
        (STATUS_PACKED, "Packed"),
        (STATUS_TRANSIT, "In transit"),
        (STATUS_COMPLETED, "Completed"),
    )
    fulfillment_status = models.CharField(
        max_length=20, choices=FULFILLMENT_CHOICES, blank=True, default="",
        help_text="Separate physical transit state for a Stores issue voucher.",
    )
    dispatched_at = models.DateTimeField(null=True, blank=True)
    signed_at = models.DateTimeField(null=True, blank=True)
    transit_store = models.ForeignKey(
        StoreLocation, on_delete=models.PROTECT, null=True, blank=True,
        related_name="outstanding_transit_issues",
    )
    issue_date = models.DateField(auto_now_add=True)
    note = models.TextField(blank=True)
    inventory_changes_applied = models.BooleanField(default=False)

    class Meta(BaseModel.Meta):
        ordering = ("-issue_date", "-created_at")

    def __str__(self):
        return self.issue_no or f"Stock issue {self.id}"

    def delete(self, *args, **kwargs):
        if self.inventory_changes_applied:
            raise ValidationError("A dispatched stock issue cannot be deleted.")
        return super().delete(*args, **kwargs)

    def save(self, *args, **kwargs):
        if not self.issue_no:
            from django.utils import timezone
            prefix = f"SI-{timezone.localdate().year}"
            last_issue = StockIssue.objects.filter(issue_no__startswith=prefix).order_by("issue_no").last()
            next_number = 1
            if last_issue and last_issue.issue_no:
                try:
                    next_number = int(last_issue.issue_no.split("-")[-1]) + 1
                except (IndexError, ValueError):
                    next_number = 1
            self.issue_no = f"{prefix}-{next_number:05d}"
        super().save(*args, **kwargs)

    def clean(self):
        super().clean()
        if self.requisition_id and self.requisition.status not in (
            StoreRequisitionStatus.APPROVED,
            StoreRequisitionStatus.PARTIALLY_APPROVED,
            StoreRequisitionStatus.PARTIALLY_ISSUED,
        ):
            raise ValidationError("Stock can only be issued against an approved requisition.")
        if self.requisition_id and self.store_id and self.requisition.store_id != self.store_id:
            raise ValidationError("Issue store must match the requisition issuing store.")

    def apply_inventory_changes(self):
        if self.inventory_changes_applied:
            raise ValidationError("Stock issue has already been applied.")
        with transaction.atomic():
            issue = StockIssue.objects.select_for_update().select_related("requisition", "store").get(pk=self.pk)
            if issue.inventory_changes_applied:
                raise ValidationError("Stock issue has already been applied.")
            issue.full_clean()
            issue_items = list(issue.items.select_related("item", "requisition_item").all())
            if not issue_items:
                raise ValidationError("Stock issue must include at least one item.")

            for line in issue_items:
                available = InventoryBalance.objects.select_for_update().filter(item=line.item, store=issue.store).first()
                stock_on_hand = available.quantity_in_stock if available else Decimal("0.00")
                if stock_on_hand < line.base_quantity:
                    raise ValidationError(f"Insufficient stock for {line.item} in {issue.store}.")
                if line.base_quantity > line.requisition_item.outstanding_quantity:
                    raise ValidationError(f"Issue quantity for {line.item} exceeds outstanding approved quantity.")

            for line in issue_items:
                balance = InventoryBalance.objects.select_for_update().get(item=line.item, store=issue.store)
                issue_cost = self._consume_batches(
                    item=line.item,
                    store=issue.store,
                    quantity=line.base_quantity,
                )
                balance.quantity_in_stock -= line.base_quantity
                balance.quantity_reserved = max(
                    Decimal("0.00"),
                    balance.quantity_reserved - line.base_quantity,
                )
                balance.save(update_fields=["quantity_in_stock", "quantity_reserved", "updated_at"])
                line.requisition_item.quantity_issued += line.base_quantity
                line.requisition_item.save(update_fields=["quantity_issued", "updated_at"])
                # Batch-consumption cost is the recorded historical issue
                # value; never reprice the posting using a future catalogue cost.
                unit_snapshot = (
                    issue_cost / line.base_quantity
                ).quantize(Decimal("0.0001"))
                StockLedger.objects.create(
                    item=line.item,
                    store=issue.store,
                    quantity_out=line.base_quantity,
                    reference_type=LedgerReferenceType.STOCK_ISSUE,
                    reference_id=issue.id,
                    unit_cost_snapshot=unit_snapshot,
                    total_cost_snapshot=(line.base_quantity * unit_snapshot).quantize(
                        Decimal("0.0001")
                    ),
                    wac_before=balance.weighted_average_cost,
                    wac_after=balance.weighted_average_cost,
                    note=f"Stock issue {issue.issue_no} for {issue.requisition.requisition_no}",
                    created_by=issue.created_by,
                )
                DepartmentConsumption.objects.create(
                    department=issue.requisition.department,
                    stock_issue_item=line,
                    item=line.item,
                    quantity=line.base_quantity,
                    unit_cost=(
                        issue_cost / line.base_quantity
                        if line.base_quantity
                        else Decimal("0.00")
                    ),
                    purpose=issue.requisition.purpose,
                    consumed_on=issue.issue_date,
                    created_by=issue.created_by,
                )
            issue.inventory_changes_applied = True
            issue.save(update_fields=["inventory_changes_applied", "updated_at"])
            issue.requisition.mark_issued_if_complete()
            from apps.notifications.services import notify_employee

            notify_employee(
                issue.requisition.requested_by,
                title=f"{issue.requisition.requisition_no} stock was issued",
                message=(
                    f"{issue.issue_no} was posted for {issue.requisition.department}. "
                    "The requested articles are ready for department handover."
                ),
                created_by=issue.created_by,
            )
            self.inventory_changes_applied = True

    def posting_readiness(self):
        blockers = []
        warnings = []
        if self.inventory_changes_applied:
            blockers.append("This stock issue has already been posted.")
        if self.requisition.status not in (
            StoreRequisitionStatus.APPROVED,
            StoreRequisitionStatus.PARTIALLY_APPROVED,
            StoreRequisitionStatus.PARTIALLY_ISSUED,
        ):
            blockers.append("The department requisition must be approved before stock is issued.")
        lines = list(self.items.select_related("item", "requisition_item"))
        if not lines:
            blockers.append("Add at least one Article to the issue voucher.")
        for line in lines:
            balance = InventoryBalance.objects.filter(item=line.item, store=self.store).first()
            available = balance.quantity_in_stock if balance else Decimal("0.00")
            if available < line.base_quantity:
                blockers.append(
                    f"Insufficient {line.item} in {self.store}: {available} available, {line.base_quantity} required."
                )
            if line.base_quantity > line.requisition_item.outstanding_quantity:
                blockers.append(f"{line.item} exceeds the outstanding approved quantity.")
        if not self.received_by_id and not self.received_by_name:
            warnings.append("The department receiver has not been recorded.")
        return {"can_proceed": not blockers, "blockers": blockers, "warnings": warnings}

    @staticmethod
    def _consume_batches(*, item, store, quantity):
        remaining = quantity
        total_cost = Decimal("0.00")
        batches = (
            InventoryBatch.objects.select_for_update()
            .filter(item=item, store=store, remaining_quantity__gt=0)
            .order_by(models.F("expiry_date").asc(nulls_last=True), "received_date", "created_at")
        )
        for batch in batches:
            if remaining <= 0:
                break
            consumed = min(batch.remaining_quantity, remaining)
            batch.remaining_quantity -= consumed
            batch.save(update_fields=("remaining_quantity", "updated_at"))
            total_cost += consumed * batch.unit_cost
            remaining -= consumed
        return total_cost


class StockIssueItem(BaseModel):
    issue = models.ForeignKey(
        StockIssue,
        on_delete=models.CASCADE,
        related_name="items",
    )
    requisition_item = models.ForeignKey(
        StoreRequisitionItem,
        on_delete=models.PROTECT,
        related_name="stock_issue_items",
    )
    item = models.ForeignKey(
        Item,
        on_delete=models.PROTECT,
        related_name="stock_issue_items",
    )
    unit = models.ForeignKey(
        UnitOfMeasure,
        on_delete=models.PROTECT,
        related_name="stock_issue_items",
        null=True,
        blank=True,
    )
    quantity = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        validators=[validate_positive_decimal],
    )
    base_quantity = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.00"),
    )
    dispatched_unit_cost = models.DecimalField(
        max_digits=15, decimal_places=4, default=Decimal("0.0000"),
        validators=[validate_non_negative_decimal],
    )

    class Meta(BaseModel.Meta):
        constraints = [
            models.UniqueConstraint(
                fields=("issue", "requisition_item", "unit"),
                name="unique_stock_issue_requisition_item_unit",
            )
        ]
        ordering = ("item__name",)

    def save(self, *args, **kwargs):
        if not self._state.adding and self.issue.inventory_changes_applied:
            raise ValidationError("Dispatched Stock Issue items are immutable.")
        self.item = self.requisition_item.item
        self.base_quantity = self.item.quantity_in_base_units(self.quantity, self.unit)
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.issue.inventory_changes_applied:
            raise ValidationError("Dispatched Stock Issue items cannot be deleted.")
        return super().delete(*args, **kwargs)

    def __str__(self):
        return f"{self.issue} - {self.item} x {self.base_quantity}"


class DepartmentConsumption(BaseModel):
    department = models.ForeignKey(
        "departments.Department",
        on_delete=models.PROTECT,
        related_name="inventory_consumption",
    )
    stock_issue_item = models.OneToOneField(
        StockIssueItem,
        on_delete=models.PROTECT,
        related_name="consumption_posting",
        null=True,
        blank=True,
    )
    goods_receipt_item = models.OneToOneField(
        "procurement.GoodsReceiptItem",
        on_delete=models.PROTECT,
        related_name="direct_consumption_posting",
        null=True,
        blank=True,
    )
    item = models.ForeignKey(
        Item,
        on_delete=models.PROTECT,
        related_name="department_consumption",
    )
    quantity = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        validators=[validate_positive_decimal],
    )
    unit_cost = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        validators=[validate_non_negative_decimal],
    )
    consumed_on = models.DateField()
    purpose = models.TextField(blank=True)

    class Meta(BaseModel.Meta):
        ordering = ("-consumed_on", "-created_at")
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(stock_issue_item__isnull=False, goods_receipt_item__isnull=True)
                    | models.Q(stock_issue_item__isnull=True, goods_receipt_item__isnull=False)
                ),
                name="consumption_has_one_source",
            )
        ]

    @property
    def total_cost(self):
        return self.quantity * self.unit_cost

    def __str__(self):
        return f"{self.department}: {self.item} x {self.quantity}"


class StoreReturn(BaseModel):
    return_no = models.CharField(max_length=50, unique=True, blank=True)
    department = models.ForeignKey(
        "departments.Department",
        on_delete=models.PROTECT,
        related_name="store_returns",
    )
    store = models.ForeignKey(
        StoreLocation,
        on_delete=models.PROTECT,
        related_name="department_returns",
    )
    received_by = models.ForeignKey(
        "employees.Employee",
        on_delete=models.PROTECT,
        related_name="received_store_returns",
    )
    return_date = models.DateField(auto_now_add=True)
    reason = models.TextField(blank=True)
    inventory_changes_applied = models.BooleanField(default=False)

    class Meta(BaseModel.Meta):
        ordering = ("-return_date", "-created_at")

    def save(self, *args, **kwargs):
        if not self.return_no:
            from django.utils import timezone
            prefix = f"DR-{timezone.localdate().year}"
            last_return = StoreReturn.objects.filter(return_no__startswith=prefix).order_by("return_no").last()
            next_number = 1
            if last_return and last_return.return_no:
                try:
                    next_number = int(last_return.return_no.split("-")[-1]) + 1
                except (IndexError, ValueError):
                    next_number = 1
            self.return_no = f"{prefix}-{next_number:05d}"
        super().save(*args, **kwargs)

    def apply_inventory_changes(self):
        """Post an authenticated, traceable departmental return exactly once.

        Unsigned dispatches are not returnable. Aggregate previously posted
        returns by original department/store/article to prevent phantom stock.
        Valuation is allocated oldest-signed-issue first from the actual issue
        cost, not today's catalogue price. Finance reviews the balancing
        reversal in the inventory GL preview before period export.
        """
        from django.db.models import Sum

        if self.inventory_changes_applied:
            raise ValidationError("Store return has already been applied.")
        with transaction.atomic():
            store_return = StoreReturn.objects.select_for_update().select_related(
                "store", "department",
            ).get(pk=self.pk)
            if store_return.inventory_changes_applied:
                raise ValidationError("Store return has already been applied.")
            if not store_return.reason.strip():
                raise ValidationError("A documented reason is required for a department return.")
            if not store_return.store.is_active:
                raise ValidationError("Department returns require an active destination store.")
            # Serialize returns for the same store, even when different drafts
            # would otherwise race to claim the same signed issue quantities.
            StoreLocation.objects.select_for_update().get(pk=store_return.store_id)
            items = list(store_return.items.select_related("item", "unit"))
            if not items:
                raise ValidationError("Store return must include at least one item.")
            item_ids = [item.item_id for item in items]
            if len(item_ids) != len(set(item_ids)):
                raise ValidationError("Combine duplicate return Articles into a single line.")
            for line in items:
                if line.base_quantity <= 0:
                    raise ValidationError("Department return quantities must be positive.")
                signed_issues = list(StockIssueItem.objects.filter(
                    issue__store_id=store_return.store_id,
                    issue__requisition__department_id=store_return.department_id,
                    issue__fulfillment_status=StockIssue.STATUS_COMPLETED,
                    issue__signed_at__isnull=False,
                    item_id=line.item_id,
                ).order_by("issue__signed_at", "issue_id", "pk"))
                signed = sum((issued.base_quantity for issued in signed_issues), Decimal("0"))
                already_returned = StoreReturnItem.objects.filter(
                    store_return__store_id=store_return.store_id,
                    store_return__department_id=store_return.department_id,
                    store_return__inventory_changes_applied=True,
                    item_id=line.item_id,
                ).aggregate(q=Sum("base_quantity"))["q"] or Decimal("0")
                if line.base_quantity > signed - already_returned:
                    raise ValidationError(
                        f"{line.item}: cannot return {line.base_quantity}; "
                        f"only {max(Decimal('0'), signed - already_returned)} "
                        "of signed, unreturned departmental issues remain."
                    )
                # Replay prior returns against signed issues in deterministic
                # chronological order. This prevents revaluing the same
                # returned quantity using today's stock average.
                skip = already_returned
                required = line.base_quantity
                historical_value = Decimal("0")
                for issued in signed_issues:
                    if skip >= issued.base_quantity:
                        skip -= issued.base_quantity
                        continue
                    available = issued.base_quantity - skip
                    skip = Decimal("0")
                    used = min(available, required)
                    if used <= 0:
                        continue
                    recorded_cost = issued.dispatched_unit_cost
                    if recorded_cost <= 0:
                        recorded_cost = DepartmentConsumption.objects.filter(
                            stock_issue_item_id=issued.pk,
                        ).values_list("unit_cost", flat=True).first() or Decimal("0")
                    if recorded_cost <= 0:
                        raise ValidationError(
                            f"{line.item}: the signed issue has no historical unit cost. "
                            "Finance must resolve valuation before stock can be returned."
                        )
                    historical_value += used * recorded_cost
                    required -= used
                    if required == 0:
                        break
                if required != 0:
                    raise ValidationError("Returned quantities cannot exceed signed issue evidence.")
                unit_return_cost = (historical_value / line.base_quantity).quantize(Decimal("0.0001"))
                if unit_return_cost <= 0:
                    raise ValidationError(f"{line.item}: historical return cost must be positive.")
                line._return_cost = unit_return_cost
            for line in items:
                balance, _ = InventoryBalance.objects.select_for_update().get_or_create(
                    item=line.item,
                    store=store_return.store,
                    defaults={"quantity_in_stock": Decimal("0.00")},
                )
                previous_qty = balance.quantity_in_stock
                previous_wac = balance.weighted_average_cost
                balance.quantity_in_stock += line.base_quantity
                # Reintroduce the original signed issue valuation into the
                # moving average instead of applying the current WAC to a
                # historical expense reversal.
                balance.weighted_average_cost = (
                    (
                        previous_qty * previous_wac
                        + line.base_quantity * line._return_cost
                    ) / balance.quantity_in_stock
                ).quantize(Decimal("0.0001"))
                balance.save(update_fields=[
                    "quantity_in_stock", "weighted_average_cost", "updated_at"
                ])
                StockLedger.objects.create(
                    item=line.item,
                    store=store_return.store,
                    quantity_in=line.base_quantity,
                    reference_type=LedgerReferenceType.STORE_RETURN,
                    reference_id=store_return.id,
                    unit_cost_snapshot=line._return_cost,
                    total_cost_snapshot=(line.base_quantity * line._return_cost).quantize(Decimal("0.0001")),
                    wac_before=previous_wac,
                    wac_after=balance.weighted_average_cost,
                    note=f"Signed departmental issue return {store_return.return_no}: {store_return.reason}",
                    created_by=store_return.created_by,
                )
            store_return.inventory_changes_applied = True
            store_return.save(update_fields=["inventory_changes_applied", "updated_at"])
            self.inventory_changes_applied = True

    def __str__(self):
        return self.return_no or f"Store return {self.id}"


class StoreReturnItem(BaseModel):
    store_return = models.ForeignKey(
        StoreReturn,
        on_delete=models.CASCADE,
        related_name="items",
    )
    item = models.ForeignKey(
        Item,
        on_delete=models.PROTECT,
        related_name="store_return_items",
    )
    unit = models.ForeignKey(
        UnitOfMeasure,
        on_delete=models.PROTECT,
        related_name="store_return_items",
        null=True,
        blank=True,
    )
    quantity = models.DecimalField(max_digits=14, decimal_places=4, validators=[validate_positive_decimal])
    base_quantity = models.DecimalField(max_digits=14, decimal_places=4, default=Decimal("0.00"))
    condition_note = models.TextField(blank=True)

    def save(self, *args, **kwargs):
        self.base_quantity = self.item.quantity_in_base_units(self.quantity, self.unit)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.store_return} - {self.item} x {self.base_quantity}"


class StockCount(BaseModel):
    count_no = models.CharField(max_length=50, unique=True, blank=True)
    store = models.ForeignKey(StoreLocation, on_delete=models.PROTECT, related_name="stock_counts")
    conducted_by = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="stock_counts")
    approved_by = models.ForeignKey("employees.Employee", on_delete=models.SET_NULL, null=True, blank=True, related_name="approved_stock_counts")
    count_date = models.DateField(default=timezone.localdate)
    status = models.CharField(max_length=20, choices=StockCountStatus.choices, default=StockCountStatus.DRAFT)
    note = models.TextField(blank=True)
    inventory_changes_applied = models.BooleanField(default=False)
    correction_of = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        related_name="correction_counts",
        null=True,
        blank=True,
    )
    correction_reason = models.TextField(blank=True)

    class Meta(BaseModel.Meta):
        ordering = ("-count_date", "-created_at")

    def save(self, *args, **kwargs):
        if not self.count_no:
            from django.utils import timezone
            prefix = f"SC-{timezone.localdate().year}"
            last_count = StockCount.objects.filter(count_no__startswith=prefix).order_by("count_no").last()
            next_number = 1
            if last_count and last_count.count_no:
                try:
                    next_number = int(last_count.count_no.split("-")[-1]) + 1
                except (IndexError, ValueError):
                    next_number = 1
            self.count_no = f"{prefix}-{next_number:05d}"
        super().save(*args, **kwargs)

    def populate_from_system_balances(self):
        for balance in InventoryBalance.objects.filter(store=self.store).select_related("item"):
            StockCountItem.objects.get_or_create(
                stock_count=self,
                item=balance.item,
                defaults={
                    "system_quantity": balance.quantity_in_stock,
                    "physical_quantity": None,
                    "unit_cost_snapshot": (
                        balance.weighted_average_cost
                        if balance.weighted_average_cost > Decimal("0")
                        else None
                    ),
                },
            )

    def submit(self):
        if self.status not in (StockCountStatus.DRAFT, StockCountStatus.IN_PROGRESS):
            raise ValidationError("Only draft or in-progress stock counts can be submitted.")
        if not self.items.exists():
            raise ValidationError("Stock count must include at least one item.")
        if self.items.filter(physical_quantity__isnull=True).exists():
            raise ValidationError("Record a physical count for every article before submitting. Enter 0 when physically absent.")
        self.status = StockCountStatus.SUBMITTED
        self.save(update_fields=["status", "updated_at"])

    def approve(self, approved_by=None):
        if self.status != StockCountStatus.SUBMITTED:
            raise ValidationError("Only submitted stock counts can be approved.")
        self.approved_by = approved_by or self.approved_by
        self.status = StockCountStatus.APPROVED
        self.save(update_fields=["approved_by", "status", "updated_at"])

    def cancel(self):
        if self.inventory_changes_applied:
            raise ValidationError("Applied stock counts cannot be cancelled.")
        self.status = StockCountStatus.CANCELLED
        self.save(update_fields=["status", "updated_at"])

    def apply_variances(self, *, month_end_cutoff=None):
        if self.inventory_changes_applied:
            raise ValidationError("Stock count variances have already been applied.")
        with transaction.atomic():
            stock_count = StockCount.objects.select_for_update().get(pk=self.pk)
            if month_end_cutoff is not None and stock_count.count_date != month_end_cutoff:
                raise ValidationError("Stock count date must match the month-end cutoff.")
            if stock_count.status != StockCountStatus.APPROVED:
                raise ValidationError("Only approved stock counts can be applied.")
            if stock_count.items.filter(physical_quantity__isnull=True).exists():
                raise ValidationError("Physical quantities must be completed before stock can be adjusted.")
            items = list(stock_count.items.select_related("item").all())
            if not items:
                raise ValidationError("Stock count must include at least one item.")
            for line in items:
                balance, _ = InventoryBalance.objects.select_for_update().get_or_create(
                    item=line.item,
                    store=stock_count.store,
                    defaults={"quantity_in_stock": Decimal("0.00")},
                )
                # The count's theoretical balance is a frozen snapshot, not a
                # licence to overwrite stock movements posted after counting.
                # Fail closed before writing *any* variance. transaction.atomic
                # rolls back prior lines if another item moved in the meantime.
                if balance.quantity_in_stock != line.system_quantity:
                    raise ValidationError(
                        f"Stock on Hand for {line.item} changed since the physical "
                        f"count snapshot ({line.system_quantity} to "
                        f"{balance.quantity_in_stock}). Start a new stocktake "
                        "against the updated stock ledger before posting variances."
                    )
                variance = line.physical_quantity - line.system_quantity
                if variance == Decimal("0.00"):
                    continue
                if line.physical_quantity < balance.quantity_reserved:
                    raise ValidationError(
                        f"Counted quantity for {line.item} is {line.physical_quantity}, below "
                        f"{balance.quantity_reserved} reserved for approved department requests. "
                        "Investigate the variance and release or fulfil the reservations first."
                    )
                # A physical variance has no new supplier price. Preserve
                # the store's transaction-time WAC when known.
                count_wac = balance.weighted_average_cost
                known_wac = count_wac > Decimal("0")
                balance.quantity_in_stock = line.physical_quantity
                balance.save(update_fields=["quantity_in_stock", "updated_at"])
                StockLedger.objects.create(
                    item=line.item,
                    store=stock_count.store,
                    quantity_in=variance if variance > 0 else Decimal("0.00"),
                    quantity_out=abs(variance) if variance < 0 else Decimal("0.00"),
                    reference_type=LedgerReferenceType.STOCK_COUNT,
                    reference_id=stock_count.id,
                    business_date=month_end_cutoff,
                    unit_cost_snapshot=count_wac if known_wac else None,
                    total_cost_snapshot=(abs(variance) * count_wac).quantize(Decimal("0.0001")) if known_wac else None,
                    wac_before=count_wac if known_wac else None,
                    wac_after=count_wac if known_wac else None,
                    note=f"Stock count adjustment {stock_count.count_no}",
                    created_by=stock_count.created_by,
                )
            stock_count.inventory_changes_applied = True
            stock_count.status = StockCountStatus.APPLIED
            stock_count.save(update_fields=["inventory_changes_applied", "status", "updated_at"])
            self.inventory_changes_applied = True
            self.status = StockCountStatus.APPLIED

    def __str__(self):
        return self.count_no or f"Stock count {self.id}"


class StockCountItem(BaseModel):
    stock_count = models.ForeignKey(StockCount, on_delete=models.CASCADE, related_name="items")
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="stock_count_items")
    system_quantity = models.DecimalField(max_digits=14, decimal_places=4, default=Decimal("0.00"), validators=[validate_non_negative_decimal])
    physical_quantity = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True, default=None, validators=[validate_non_negative_decimal])
    unit_cost_snapshot = models.DecimalField(
        max_digits=15,
        decimal_places=4,
        null=True,
        blank=True,
        validators=[validate_non_negative_decimal],
    )
    note = models.TextField(blank=True)

    class Meta(BaseModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=("stock_count", "item"), name="unique_stock_count_item")
        ]
        ordering = ("item__name",)

    @property
    def variance(self):
        return None if self.physical_quantity is None else self.physical_quantity - self.system_quantity

    @property
    def theoretical_value(self):
        if self.unit_cost_snapshot is None:
            return None
        return (self.system_quantity * self.unit_cost_snapshot).quantize(Decimal("0.0001"))

    @property
    def actual_value(self):
        if self.unit_cost_snapshot is None or self.physical_quantity is None:
            return None
        return (self.physical_quantity * self.unit_cost_snapshot).quantize(Decimal("0.0001"))

    @property
    def variance_value(self):
        if self.unit_cost_snapshot is None or self.variance is None:
            return None
        return (self.variance * self.unit_cost_snapshot).quantize(Decimal("0.0001"))

    def __str__(self):
        return f"{self.stock_count} - {self.item}"


class MonthEndCycle(models.Model):
    """Approved location roster and schedule; does not itself post inventory."""

    branch = models.ForeignKey("departments.Branch", on_delete=models.PROTECT)
    cutoff = models.DateField()
    memo_reference = models.CharField(max_length=100)
    memo = models.TextField()
    status = models.CharField(max_length=20, default="planned")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="approved_month_end_cycles")
    approved_at = models.DateTimeField(null=True, blank=True)
    approval_note = models.TextField(blank=True)
    booked_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="booked_month_end_cycles")
    booked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("branch", "cutoff"), name="unique_month_end_branch_cutoff"),
        ]
        ordering = ("-cutoff",)


class MonthEndInventory(models.Model):
    """One location per month. Department rows represent already-consumed stock."""

    cycle = models.ForeignKey(MonthEndCycle, on_delete=models.PROTECT, related_name="inventories")
    store = models.ForeignKey(StoreLocation, on_delete=models.PROTECT, null=True, blank=True)
    department = models.ForeignKey("departments.Department", on_delete=models.PROTECT, null=True, blank=True)
    location_name = models.CharField(max_length=100)
    prepared_at = models.DateTimeField(null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    count_snapshot = models.JSONField(default=list, blank=True)
    department_cost_snapshot = models.JSONField(default=dict, blank=True)
    stock_count = models.OneToOneField(StockCount, on_delete=models.PROTECT, null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(store__isnull=False, department__isnull=True)
                           | models.Q(store__isnull=True, department__isnull=False)),
                name="month_end_exactly_one_location",
            ),
            models.UniqueConstraint(fields=("cycle", "store"), name="unique_month_end_cycle_store"),
            models.UniqueConstraint(fields=("cycle", "department"), name="unique_month_end_cycle_department"),
        ]
        ordering = ("location_name", "pk")


# Retail-specific configuration. Existing inventory balances remain authoritative.
class RetailOffer(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    store = models.ForeignKey(StoreLocation,on_delete=models.PROTECT)
    item = models.ForeignKey(Item,on_delete=models.PROTECT)
    unit = models.ForeignKey(UnitOfMeasure,on_delete=models.PROTECT)
    conversion_factor = models.DecimalField(max_digits=12,decimal_places=4)
    weighted = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('store','item','unit'),name='retail_offer_store_item_unit'),
                       models.CheckConstraint(condition=models.Q(conversion_factor__gt=0),name='retail_offer_positive_factor')]


class RetailOfferPhoto(models.Model):
    """Small re-encoded product thumbnail scoped to one retail selling offer."""
    offer = models.OneToOneField(RetailOffer, on_delete=models.CASCADE, primary_key=True, related_name='photo')
    thumbnail = models.TextField()
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    updated_at = models.DateTimeField(auto_now=True)


class RetailBarcode(models.Model):
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    store = models.ForeignKey(StoreLocation,on_delete=models.PROTECT)
    offer = models.ForeignKey(RetailOffer,on_delete=models.PROTECT,related_name='barcodes')
    code = models.CharField(max_length=100)
    kind = models.CharField(max_length=12, choices=[('registered','Registered'),('internal','Internal')], default='registered')

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=('store','code'),name='retail_barcode_store_code'),
            models.UniqueConstraint(fields=('code',),condition=models.Q(kind='internal'),name='retail_internal_code_unique'),
            models.UniqueConstraint(fields=('offer',),condition=models.Q(kind='internal'),name='retail_internal_offer_unique'),
        ]


class RetailPrice(models.Model):
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    offer = models.ForeignKey(RetailOffer,on_delete=models.PROTECT,related_name='prices')
    effective_date = models.DateField()
    retail_price = models.DecimalField(max_digits=15,decimal_places=2)
    wholesale_price = models.DecimalField(max_digits=15,decimal_places=2,null=True,blank=True)
    wholesale_minimum = models.DecimalField(max_digits=12,decimal_places=4,null=True,blank=True)
    tax_category = models.CharField(max_length=16,choices=[('standard','Standard'),('zero','Zero-rated'),('exempt','Exempt')])
    tax_rate = models.DecimalField(max_digits=7,decimal_places=4)
    evidence = models.CharField(max_length=500)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(retail_price__gt=0,tax_rate__gte=0,tax_rate__lte=100),name='retail_price_valid'),
            models.CheckConstraint(condition=models.Q(wholesale_price__isnull=True,wholesale_minimum__isnull=True)|models.Q(wholesale_price__gt=0,wholesale_minimum__gt=0,wholesale_price__lte=models.F('retail_price')),name='retail_wholesale_valid'),
        ]
        indexes = [models.Index(fields=('offer','effective_date','created_at'),name='retail_price_effective_idx')]
