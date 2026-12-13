"""Receipt-backed fixed assets: stage a balanced draft, then use independent GL approval."""
from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.departments.models import Branch
from apps.procurement.models import GoodsReceiptItem, SupplierReturnItem, SupplierReturnRequest
from core.constants.choices import ItemBusinessType, GoodsReceiptStatus
from .asset_models import FixedAsset
from .asset_calculation import ZERO, monthly_charge
from .ledger_models import LedgerAccount, LedgerJournal
from .ledger_service import _scope, prepare_journal

def asset_receipt_filter():
    groups = Q(item__business_type=ItemBusinessType.FIXED_ASSET)
    for name in ('asset','assets','fixed asset','fixed assets','asset major group','fixed asset major group'):
        groups |= Q(item__category__name__iexact=name) | Q(item__category__parent__name__iexact=name)
    return groups

def receipt_units(receipt):
    quantity = receipt.inventory_post_quantity(require_accepted=True)
    if quantity <= 0 or quantity != quantity.to_integral_value():
        raise ValidationError('Only positive whole base-unit asset receipts can be capitalised here.')
    if quantity > 100000:
        raise ValidationError('Unusually large asset quantity; verify the article unit of measure.')
    return int(quantity)

def unit_cost(receipt, ordinal):
    # Allocate rounding differences across units without exceeding receipt value.
    cost = receipt.base_unit_cost
    amount = (cost*ordinal).quantize(Decimal('.01'),rounding=ROUND_HALF_UP) - (cost*(ordinal-1)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
    if amount <= 0:
        raise ValidationError('Receipt has no positive capitalisable unit cost.')
    return amount

def require_no_returns(receipt):
    if SupplierReturnItem.objects.filter(supplier_return__goods_receipt=receipt.goods_receipt,
            supplier_return__inventory_changes_applied=True,item_id=receipt.item_id).exists() or SupplierReturnRequest.objects.filter(
            goods_receipt_item=receipt,source=SupplierReturnRequest.SOURCE_STOCK,
            status__in=('pending','approved','dispatched')).exists():
        raise ValidationError('Receipt has supplier return activity. Reconcile retained equipment and credits before capitalisation.')

def validate_receipt_for_post(asset):
    receipt = GoodsReceiptItem.objects.select_for_update().get(pk=asset.receipt_item_id)
    if (receipt.goods_receipt.status != GoodsReceiptStatus.POSTED or not receipt.inventory_changes_applied
            or receipt.goods_receipt.purchase_order.requisition.branch_id != asset.branch_id):
        raise ValidationError('Asset receipt is not posted in the assigned property.')
    require_no_returns(receipt)
    if asset.receipt_unit > receipt_units(receipt) or asset.cost != unit_cost(receipt,asset.receipt_unit):
        raise ValidationError('Receipt quantity or value no longer matches this acquisition.')

@transaction.atomic
def prepare_acquisition(*,actor,branch_id,receipt_id,tag,category,in_service_date,location,serial_number,
                        residual_value,annual_rate,cost_account,accumulated_account,expense_account,offset_account,evidence,confirm_unposted):
    _scope(actor,branch_id,('Financial Manager',))
    Branch.objects.select_for_update().get(pk=branch_id)
    if not confirm_unposted:
        raise ValidationError('Confirm the asset cost has not already been capitalised in the GL.')
    receipt = GoodsReceiptItem.objects.select_for_update(of=('self',)).filter(asset_receipt_filter(),pk=receipt_id,
        goods_receipt__purchase_order__requisition__branch_id=branch_id,
        goods_receipt__status=GoodsReceiptStatus.POSTED,inventory_changes_applied=True).first()
    if not receipt:
        raise ValidationError('Select an accepted, posted asset receipt in your property.')
    require_no_returns(receipt)
    if not receipt.goods_receipt.received_date <= in_service_date <= timezone.localdate():
        raise ValidationError('In-service date must be on or after receipt and no later than today.')
    opening = LedgerJournal.objects.filter(branch_id=branch_id,is_opening=True,status='posted').first()
    if not opening or in_service_date <= opening.business_date:
        raise ValidationError('Post a verified opening balance before the acquisition date.')
    count = receipt_units(receipt)
    allocated = set(FixedAsset.objects.filter(receipt_item=receipt).values_list('receipt_unit',flat=True))
    ordinal = next((i for i in range(1,count+1) if i not in allocated),None)
    if ordinal is None:
        raise ValidationError('All accepted units on this receipt already have asset records.')
    cost = unit_cost(receipt,ordinal)
    tag, location, serial_number, evidence = tag.strip(),location.strip(),serial_number.strip(),evidence.strip()
    if not tag or not location or len(evidence)<12:
        raise ValidationError('Asset tag, physical location and documented accounting evidence are required.')
    if FixedAsset.objects.filter(branch_id=branch_id,tag__iexact=tag).exists():
        raise ValidationError('Asset tag already exists.')
    if serial_number and FixedAsset.objects.filter(branch_id=branch_id,serial_number__iexact=serial_number).exists():
        raise ValidationError('Serial number already belongs to an asset in this property.')
    accounts = []
    for code, kinds in ((cost_account,('asset',)),(accumulated_account,('asset',)),(expense_account,('expense',)),(offset_account,('asset','liability','expense'))):
        account = LedgerAccount.objects.filter(branch_id=branch_id,code=code,kind__in=kinds,is_active=True,is_cash=False).first()
        if not account:
            raise ValidationError('Select valid active noncash property ledger accounts.')
        accounts.append(account)
    if len({a.pk for a in accounts})!=4:
        raise ValidationError('Select four distinct ledger accounts.')
    existing = FixedAsset.objects.filter(branch_id=branch_id)
    if existing.filter(accumulated_account=accounts[0]).exists() or existing.filter(cost_account=accounts[1]).exists():
        raise ValidationError('Cost and accumulated depreciation accounts cannot be interchanged.')
    if existing.filter(Q(cost_account=accounts[3])|Q(accumulated_account=accounts[3])).exists():
        raise ValidationError('Do not use another fixed asset or depreciation account as the offset.')
    try:
        monthly_charge(cost,ZERO,residual_value,annual_rate)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    journal = prepare_journal(actor=actor,branch_id=branch_id,
        source_key=f'asset-acq:{receipt.pk}:{ordinal}',business_date=in_service_date,
        evidence=f'GRN {receipt.goods_receipt.grn_number}, unit {ordinal}, tag {tag}. {evidence}',
        lines=[(accounts[0].code,cost,ZERO),(accounts[3].code,ZERO,cost)])
    asset=FixedAsset(branch_id=branch_id,tag=tag,name=receipt.item.name[:150],category=category,
        opening_date=in_service_date,cost=cost,opening_depreciation=ZERO,residual_value=residual_value,annual_rate=annual_rate,
        cost_account=accounts[0],accumulated_account=accounts[1],expense_account=accounts[2],evidence=evidence,
        created_by=actor,receipt_item=receipt,receipt_unit=ordinal,acquisition_journal=journal,
        location=location,serial_number=serial_number)
    asset.full_clean()
    asset.save(force_insert=True)
    return asset
