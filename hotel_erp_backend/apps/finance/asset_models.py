import uuid
from django.conf import settings
from django.db import models

CATEGORY_CHOICES = [("land", "Land & Lease"), ("building", "Buildings"), ("computers", "Computers"), ("furniture", "Furniture"), ("gym", "Gym Equipment"), ("vehicles", "Vehicles"), ("others", "Others"), ("generators", "Generators"), ("laundry", "Laundry Equipment"), ("kitchen", "Kitchen Appliances"), ("refrigeration", "Refrigeration & ACs"), ("machinery", "Machinery"), ("telephone", "Telephones & Mobile Sets"), ("playground", "Playground Equipment"), ("office", "Office Equipment")]


class FixedAsset(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey('departments.Branch', on_delete=models.PROTECT)
    tag = models.CharField(max_length=80)
    name = models.CharField(max_length=150)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES)
    opening_date = models.DateField()
    cost = models.DecimalField(max_digits=18, decimal_places=2)
    opening_depreciation = models.DecimalField(max_digits=18, decimal_places=2)
    residual_value = models.DecimalField(max_digits=18, decimal_places=2)
    annual_rate = models.DecimalField(max_digits=5, decimal_places=2)
    cost_account = models.ForeignKey('finance.LedgerAccount', on_delete=models.PROTECT, related_name='+')
    accumulated_account = models.ForeignKey('finance.LedgerAccount', on_delete=models.PROTECT, related_name='+')
    expense_account = models.ForeignKey('finance.LedgerAccount', on_delete=models.PROTECT, related_name='+')
    evidence = models.TextField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    receipt_item = models.ForeignKey('procurement.GoodsReceiptItem', on_delete=models.PROTECT, null=True, blank=True, related_name='fixed_assets')
    receipt_unit = models.PositiveIntegerField(null=True, blank=True)
    acquisition_journal = models.OneToOneField('finance.LedgerJournal', on_delete=models.PROTECT, null=True, blank=True, related_name='acquired_asset')
    location = models.CharField(max_length=150, blank=True)
    serial_number = models.CharField(max_length=100, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('branch', 'tag'), name='fin_asset_unique_tag'),
            models.UniqueConstraint(fields=('receipt_item','receipt_unit'), name='fin_asset_receipt_unit_unique'),
            models.CheckConstraint(condition=(models.Q(receipt_item__isnull=True,receipt_unit__isnull=True,acquisition_journal__isnull=True)|models.Q(receipt_item__isnull=False,receipt_unit__isnull=False,receipt_unit__gt=0,acquisition_journal__isnull=False)), name='fin_asset_acquisition_link'),
            models.CheckConstraint(condition=models.Q(cost__gt=0, opening_depreciation__gte=0, residual_value__gte=0, annual_rate__gte=0, annual_rate__lte=100), name='fin_asset_valid_values')]


class AssetDepreciation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    asset = models.ForeignKey(FixedAsset, on_delete=models.PROTECT, related_name='depreciations')
    period_end = models.DateField()
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    journal = models.OneToOneField('finance.LedgerJournal', on_delete=models.PROTECT)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('asset', 'period_end'), name='fin_asset_month_unique'),
            models.CheckConstraint(condition=models.Q(amount__gt=0), name='fin_asset_dep_positive')]


class AssetDisposal(models.Model):
    """One controlled derecognition; original acquisition and depreciation remain."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    asset = models.OneToOneField(FixedAsset, on_delete=models.PROTECT, related_name='disposal')
    journal = models.OneToOneField('finance.LedgerJournal', on_delete=models.PROTECT)
    method = models.CharField(max_length=12, choices=[('write_off','Write off'),('sale','Sale')])
    disposal_date = models.DateField()
    cost = models.DecimalField(max_digits=18, decimal_places=2)
    accumulated = models.DecimalField(max_digits=18, decimal_places=2)
    proceeds = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    receipt_journal = models.OneToOneField('finance.LedgerJournal', on_delete=models.PROTECT, null=True, blank=True, related_name='asset_sale_receipt')
    clearing_account = models.ForeignKey('finance.LedgerAccount', on_delete=models.PROTECT, null=True, blank=True, related_name='+')
    result_account = models.ForeignKey('finance.LedgerAccount', on_delete=models.PROTECT, null=True, blank=True, related_name='+')
    evidence = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(cost__gt=0, accumulated__gte=0, accumulated__lte=models.F('cost'), proceeds__gte=0), name='fin_disposal_amounts'),
            models.CheckConstraint(condition=(models.Q(method='write_off',proceeds=0,receipt_journal__isnull=True,clearing_account__isnull=True)|models.Q(method='sale',proceeds__gt=0,receipt_journal__isnull=False,clearing_account__isnull=False)), name='fin_disposal_source'),
        ]

    def save(self,*args,**kwargs):
        if not self._state.adding:
            from django.core.exceptions import ValidationError
            raise ValidationError('Disposal source is immutable.')
        return super().save(*args,**kwargs)

    def delete(self,*args,**kwargs):
        from django.core.exceptions import ValidationError
        raise ValidationError('Use a controlled correction workflow.')
