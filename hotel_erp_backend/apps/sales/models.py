import uuid
from collections import defaultdict
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models.functions import Round
from django.utils import timezone

from core.constants.choices import (
    CashFlowType,
    CustomerLedgerType,
    LedgerReferenceType,
    SaleStatus,
)
from core.mixins.models import BaseModel
from core.validators.quantities import validate_non_negative_decimal, validate_positive_decimal


class Sale(BaseModel):
    receipt_no = models.CharField(max_length=50, unique=True, blank=True)
    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sales",
    )
    store = models.ForeignKey(
        "inventory.StoreLocation",
        on_delete=models.PROTECT,
        related_name="sales",
        null=True,
        blank=True,
    )
    sale_date = models.DateField(default=timezone.localdate)
    status = models.CharField(
        max_length=20,
        choices=SaleStatus.choices,
        default=SaleStatus.DRAFT,
    )
    recorded_by = models.ForeignKey(
        "employees.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sales",
    )
    payment_method = models.ForeignKey(
        "finance.PaymentMethod",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sales",
    )
    total_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[validate_non_negative_decimal],
    )
    amount_paid = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[validate_non_negative_decimal],
    )
    balance = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[validate_non_negative_decimal],
    )
    note = models.TextField(blank=True)
    inventory_changes_applied = models.BooleanField(default=False)
    is_cancelled = models.BooleanField(default=False)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(
        "employees.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cancelled_sales",
    )
    cancellation_reason = models.TextField(blank=True)

    class Meta(BaseModel.Meta):
        ordering = ("-sale_date", "-created_at")

    def save(self, *args, **kwargs):
        if not self.receipt_no:
            prefix = f"SALE-{timezone.localdate().year}"
            last_sale = (
                Sale.objects.filter(receipt_no__startswith=prefix)
                .order_by("receipt_no")
                .last()
            )
            next_number = 1
            if last_sale and last_sale.receipt_no:
                try:
                    next_number = int(last_sale.receipt_no.split("-")[-1]) + 1
                except (IndexError, ValueError):
                    next_number = 1
            self.receipt_no = f"{prefix}-{next_number:05d}"
        self.balance = max(Decimal("0.00"), self.total_amount - self.amount_paid)
        if self.is_cancelled:
            self.status = SaleStatus.CANCELLED
            if not self.cancelled_at:
                self.cancelled_at = timezone.now()
        elif self.total_amount > Decimal("0.00") and self.balance == Decimal("0.00"):
            self.status = SaleStatus.PAID
        elif self.amount_paid > Decimal("0.00"):
            self.status = SaleStatus.PARTIALLY_PAID
        super().save(*args, **kwargs)

    def update_total_amount(self):
        self.total_amount = sum(item.line_total for item in self.items.all())
        self.save(update_fields=["total_amount", "balance", "status", "updated_at"])

    def complete_sale(self):
        if self.inventory_changes_applied:
            raise ValidationError("Sale has already been completed.")

        from apps.customers.models import Customer, CustomerLedger
        from apps.finance.models import CashFlow
        from apps.inventory.models import InventoryBalance, StockLedger
        from apps.inventory.sale_batches import lock_ordinary_sale_batches, consume_ordinary_sale_batches
        from apps.departments.models import Branch
        from apps.materials_control.models import FiscalPeriod

        with transaction.atomic():
            # Match property-first lock ordering used by controlled hotel postings.
            if self.store_id and self.store.branch_id:
                Branch.objects.select_for_update().get(pk=self.store.branch_id)
            sale = Sale.objects.select_for_update().get(pk=self.pk)
            if sale.inventory_changes_applied:
                raise ValidationError("Sale has already been completed.")
            if sale.is_cancelled:
                raise ValidationError("Cancelled sales cannot be completed.")
            if not sale.store_id or not sale.store.is_active or sale.store.is_virtual_transit:
                raise ValidationError("Sale requires an active physical store.")
            if sale.sale_date > timezone.localdate():
                raise ValidationError("Sale cannot be posted in the future.")
            if sale.store.branch_id:
                periods = list(FiscalPeriod.objects.select_for_update().filter(branch_id=sale.store.branch_id,
                    start_date__lte=sale.sale_date, end_date__gte=sale.sale_date))
                if len(periods)>1 or (periods and periods[0].status != FiscalPeriod.STATUS_OPEN):
                    raise ValidationError("Sale date is outside an unambiguous open fiscal period.")
                if not periods and FiscalPeriod.objects.filter(branch_id=sale.store.branch_id).exists():
                    raise ValidationError("No open fiscal period covers the sale date.")

            sale_items = list(sale.items.select_for_update(of=("self",)).select_related("item", "unit").order_by("item_id", "pk"))
            if not sale_items:
                raise ValidationError("Sale must include at least one item.")

            sale.total_amount = sum(
                (item.line_total for item in sale_items),
                Decimal("0.00"),
            )
            sale.balance = max(Decimal("0.00"), sale.total_amount - sale.amount_paid)

            if sale.amount_paid < 0 or sale.amount_paid > sale.total_amount:
                raise ValidationError("Payment cannot exceed the sale total or be negative.")
            if sale.amount_paid > 0 and not sale.payment_method_id:
                raise ValidationError("A payment method is required for paid amounts.")
            if sale.balance > 0 and not sale.customer_id:
                raise ValidationError("An identified customer is required for unpaid sales.")
            demand = defaultdict(lambda: Decimal("0.0000"))
            for line in sale_items:
                if line.base_quantity <= 0 or line.quantity <= 0 or line.unit_price <= 0:
                    raise ValidationError("All sale lines require positive quantities and prices.")
                demand[line.item_id] += line.base_quantity
            balances = {b.item_id: b for b in InventoryBalance.objects.select_for_update()
                        .filter(store=sale.store, item_id__in=demand).order_by("item_id")}
            # Validate cumulative demand and exclude reserved or quarantined goods.
            for item_id, quantity in demand.items():
                balance = balances.get(item_id)
                if not balance or quantity > balance.available_quantity:
                    raise ValidationError("Insufficient available stock for the combined sale quantity.")
            batches = lock_ordinary_sale_batches(sale.store_id, demand, balances)
            # Use immutable transaction-time WAC when present. Historical missing
            # cost is not fabricated, and legacy completion is not a GL journal.
            for item_id, quantity in demand.items():
                balance = balances[item_id]
                cost = balance.weighted_average_cost
                snapshots = (dict(unit_cost_snapshot=cost,
                    total_cost_snapshot=(quantity * cost).quantize(Decimal("0.0001")),
                    wac_before=cost, wac_after=cost) if cost > 0 else {})
                consume_ordinary_sale_batches(batches[item_id], quantity)
                balance.quantity_in_stock -= quantity
                balance.save(update_fields=["quantity_in_stock", "updated_at"])
                StockLedger.objects.create(item_id=item_id, store=sale.store,
                    business_date=sale.sale_date, quantity_out=quantity,
                    reference_type=LedgerReferenceType.SALE, reference_id=sale.id,
                    note=f"Sale {sale.receipt_no}", created_by=sale.created_by, **snapshots)

            if sale.amount_paid > Decimal("0.00"):
                CashFlow.objects.create(
                    store=sale.store,
                    amount=sale.amount_paid,
                    transaction_type=CashFlowType.INFLOW,
                    reference=sale.receipt_no,
                    payment_method=sale.payment_method,
                    note=f"Sale {sale.receipt_no}",
                    created_by=sale.created_by,
                )

            if sale.customer_id:
                customer = Customer.objects.select_for_update().get(pk=sale.customer_id)
                balance_after_debit = customer.balance + sale.total_amount
                if sale.total_amount > Decimal("0.00"):
                    CustomerLedger.objects.create(
                        customer=customer,
                        transaction_type=CustomerLedgerType.INVOICE,
                        reference=sale.receipt_no,
                        debit=sale.total_amount,
                        balance_after=balance_after_debit,
                        note=f"Sale {sale.receipt_no}",
                        created_by=sale.created_by,
                    )
                balance_after_credit = max(
                    Decimal("0.00"),
                    balance_after_debit - sale.amount_paid,
                )
                if sale.amount_paid > Decimal("0.00"):
                    CustomerLedger.objects.create(
                        customer=customer,
                        transaction_type=CustomerLedgerType.PAYMENT,
                        reference=sale.receipt_no,
                        credit=sale.amount_paid,
                        balance_after=balance_after_credit,
                        note=f"Payment for sale {sale.receipt_no}",
                        created_by=sale.created_by,
                    )
                customer.balance = balance_after_credit
                customer.save(update_fields=["balance", "updated_at"])

            sale.inventory_changes_applied = True
            if sale.total_amount > Decimal("0.00") and sale.balance == Decimal("0.00"):
                sale.status = SaleStatus.PAID
            elif sale.amount_paid > Decimal("0.00"):
                sale.status = SaleStatus.PARTIALLY_PAID
            else:
                sale.status = SaleStatus.PENDING
            sale.save(
                update_fields=[
                    "total_amount",
                    "balance",
                    "status",
                    "inventory_changes_applied",
                    "updated_at",
                ]
            )

            self.total_amount = sale.total_amount
            self.balance = sale.balance
            self.status = sale.status
            self.inventory_changes_applied = True

    def __str__(self):
        return self.receipt_no


class SaleItem(BaseModel):
    sale = models.ForeignKey(
        Sale,
        on_delete=models.CASCADE,
        related_name="items",
    )
    item = models.ForeignKey(
        "inventory.Item",
        on_delete=models.PROTECT,
        related_name="sale_items",
    )
    unit = models.ForeignKey(
        "inventory.UnitOfMeasure",
        on_delete=models.PROTECT,
        related_name="sale_items",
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
    unit_price = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        validators=[validate_positive_decimal],
    )

    class Meta(BaseModel.Meta):
        constraints = [
            models.UniqueConstraint(
                fields=("sale", "item", "unit"),
                name="unique_sale_item_unit",
            )
        ]
        ordering = ("item__name",)

    @property
    def line_total(self):
        return (self.quantity or Decimal("0.00")) * (self.unit_price or Decimal("0.00"))

    def save(self, *args, **kwargs):
        self.base_quantity = self.item.quantity_in_base_units(self.quantity, self.unit)
        super().save(*args, **kwargs)
        self.sale.update_total_amount()

    def clean(self):
        super().clean()
        if self.sale_id and self.sale.store_id:
            from apps.inventory.models import InventoryBalance

            balance = InventoryBalance.objects.filter(
                item=self.item,
                store=self.sale.store,
            ).first()
            available = balance.quantity_in_stock if balance else Decimal("0.00")
            if available < self.base_quantity:
                raise ValidationError(f"Insufficient stock for {self.item}.")

    def __str__(self):
        return f"{self.sale} - {self.item} x {self.quantity}"


class RetailTradingHours(models.Model):
    """Optional daily trading window; existing tills retain their original cutoff."""
    store = models.OneToOneField('inventory.StoreLocation', on_delete=models.PROTECT, related_name='retail_trading_hours')
    enabled = models.BooleanField(default=False)
    opens_at = models.TimeField()
    closes_at = models.TimeField()
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(opens_at__lt=models.F('closes_at')), name='retail_hours_same_day'),
        ]


class RetailTill(models.Model):
    """Retail cash custody, independent of hospitality tills."""
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    store = models.ForeignKey('inventory.StoreLocation',on_delete=models.PROTECT)
    cashier = models.ForeignKey('employees.Employee',on_delete=models.PROTECT)
    business_date = models.DateField()
    opening_float = models.DecimalField(max_digits=15,decimal_places=2)
    opened_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=10,default='open',choices=[('open','Open'),('closed','Closed')])
    closing_count = models.DecimalField(max_digits=15,decimal_places=2,null=True,blank=True)
    closed_at = models.DateTimeField(null=True,blank=True)
    cutoff_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    close_note = models.CharField(max_length=500, blank=True)
    closing_variance = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    variance_reviewed_at = models.DateTimeField(null=True, blank=True)
    variance_reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    variance_review_note = models.CharField(max_length=500, blank=True)

    class Meta:
        constraints=[models.UniqueConstraint(fields=('cashier',),condition=models.Q(status='open'),name='retail_one_open_till'),
                     models.CheckConstraint(condition=models.Q(opening_float__gte=0),name='retail_till_float_positive')]


class RetailCashSale(models.Model):
    """Immutable cash evidence; separate from the legacy direct sale API."""
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    till = models.ForeignKey(RetailTill,on_delete=models.PROTECT,related_name='receipts')
    request_key = models.UUIDField()
    fingerprint = models.CharField(max_length=64)
    request_digest = models.CharField(max_length=64)
    receipt_number = models.CharField(max_length=50,unique=True)
    business_date = models.DateField()
    gross = models.DecimalField(max_digits=15,decimal_places=2)
    net = models.DecimalField(max_digits=15,decimal_places=2)
    tax = models.DecimalField(max_digits=15,decimal_places=2)
    cogs = models.DecimalField(max_digits=18,decimal_places=2)
    tendered = models.DecimalField(max_digits=15,decimal_places=2)
    change = models.DecimalField(max_digits=15,decimal_places=2)
    lines = models.JSONField(default=list)
    movements = models.JSONField(default=list)
    account_codes = models.JSONField(default=dict)
    receipt_context = models.JSONField(default=dict, blank=True)
    journal = models.OneToOneField('finance.LedgerJournal',on_delete=models.PROTECT)
    cashflow = models.OneToOneField('finance.CashFlow',on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[models.UniqueConstraint(fields=('till','request_key'),name='retail_cash_request_unique'),
                     # PostgreSQL NUMERIC is exact; SQLite performs decimal-field arithmetic
                     # using binary floats. Compare at the declared two-cent scale and
                     # explicitly reject sub-cent values rather than allowing a tolerance.
                     models.CheckConstraint(
                         condition=models.Q(gross__gt=0,net__gte=0,tax__gte=0,cogs__gt=0,change__gte=0,
                             gross=Round(models.F('net')+models.F('tax'), precision=2),
                             change=Round(models.F('tendered')-models.F('gross'), precision=2))
                         & models.Q(gross=Round(models.F('gross'), precision=2),
                             net=Round(models.F('net'), precision=2),tax=Round(models.F('tax'), precision=2),
                             change=Round(models.F('change'), precision=2),tendered=Round(models.F('tendered'), precision=2)),
                         name='retail_cash_balanced')]

    def save(self,*args,**kwargs):
        if not self._state.adding:raise ValidationError('Retail receipt is immutable.')
        return super().save(*args,**kwargs)

    def delete(self,*args,**kwargs):
        raise ValidationError('Retail receipt requires a controlled reversal.')


class RetailCashReturn(models.Model):
    """One receipt-line quantity refund; no sellable stock recovery."""
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    sale = models.ForeignKey(RetailCashSale,on_delete=models.PROTECT,related_name='returns')
    offer_id = models.UUIDField()
    request_key = models.UUIDField()
    quantity = models.DecimalField(max_digits=10,decimal_places=4)
    gross = models.DecimalField(max_digits=15,decimal_places=2)
    tax = models.DecimalField(max_digits=15,decimal_places=2)
    disposition = models.CharField(max_length=20,choices=[('damaged','Damaged'),('not_recovered','Not recovered'),('received','Received for inspection')])
    reason = models.CharField(max_length=500)
    status = models.CharField(max_length=12,default='pending',choices=[(v,v.title()) for v in ('pending','approved','rejected','paid')])
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+',null=True,blank=True)
    review_note = models.CharField(max_length=500,blank=True)
    reviewed_at = models.DateTimeField(null=True,blank=True)
    paid_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+',null=True,blank=True)
    paid_at = models.DateTimeField(null=True,blank=True)
    payout_note = models.CharField(max_length=500,blank=True)
    journal = models.OneToOneField('finance.LedgerJournal',on_delete=models.PROTECT,null=True,blank=True)
    cashflow = models.OneToOneField('finance.CashFlow',on_delete=models.PROTECT,null=True,blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[
            models.UniqueConstraint(fields=('sale','request_key'),name='retail_return_request_unique'),
            models.UniqueConstraint(fields=('sale','offer_id'),condition=models.Q(status__in=('pending','approved')),name='retail_one_pending_return_line'),
            models.CheckConstraint(condition=models.Q(quantity__gt=0,gross__gt=0,tax__gte=0,tax__lte=models.F('gross')),name='retail_return_positive'),
        ]


class RetailReturnInspection(models.Model):
    """Separate custody and valuation evidence for a paid receipt-line return."""
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    refund = models.OneToOneField(RetailCashReturn,on_delete=models.PROTECT,related_name='inspection')
    condition = models.CharField(max_length=20,choices=[(v,v.title()) for v in ('resellable','damaged','expired','defective')])
    evidence = models.CharField(max_length=500)
    status = models.CharField(max_length=12,default='pending',choices=[(v,v.title()) for v in ('pending','approved','rejected','restored')])
    inspected_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+',null=True,blank=True)
    review_note = models.CharField(max_length=500,blank=True)
    reviewed_at = models.DateTimeField(null=True,blank=True)
    restored_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+',null=True,blank=True)
    restored_at = models.DateTimeField(null=True,blank=True)
    base_quantity = models.DecimalField(max_digits=14,decimal_places=4,default=0)
    original_unit_cost = models.DecimalField(max_digits=15,decimal_places=4,default=0)
    recovered_cost = models.DecimalField(max_digits=18,decimal_places=2,default=0)
    movement = models.OneToOneField('inventory.StockLedger',on_delete=models.PROTECT,null=True,blank=True)
    journal = models.OneToOneField('finance.LedgerJournal',on_delete=models.PROTECT,null=True,blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
