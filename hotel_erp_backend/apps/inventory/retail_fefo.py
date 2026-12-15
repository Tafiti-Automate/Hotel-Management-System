"""Conservative retail lot allocation; caller owns property/balance locks for writes.

Lot-specific reservations do not exist yet. A tracked item with any reserved
or quarantined quantity is blocked rather than guessing which lot is available.
Expiry dates are treated as unavailable on the printed date itself.
"""
from collections import defaultdict
from decimal import Decimal
from django.conf import settings
from django.db.models import F
from django.utils import timezone
from django.core.exceptions import ValidationError
from .models import InventoryBatch
from .sale_batches import tracked_batch_filter

ZERO=Decimal('0.0000')
QTY=Decimal('.0001')


def enabled():
    return bool(getattr(settings,'AXIS_RETAIL_FEFO_PILOT',False))


def tracked(item,batches):
    return item.batch_tracking or item.expiry_tracking or any(b.batch_number or b.expiry_date for b in batches)


def eligible(item,batch,day,dated=False):
    # No anonymous stock for a lot-managed article. For expiry-tracked items,
    # absence of a date is a blocking condition, not an unlimited shelf life.
    return (bool(batch.batch_number.strip()) and
            (not (item.expiry_tracking or dated) or batch.expiry_date is not None) and
            (batch.expiry_date is None or batch.expiry_date>day))


def batch_groups(store_id,ids,lock=False):
    qs=InventoryBatch.objects.filter(store_id=store_id,item_id__in=ids,remaining_quantity__gt=0)
    if lock:qs=qs.select_for_update()
    result=defaultdict(list)
    for b in qs.order_by('item_id',F('expiry_date').asc(nulls_last=True),'received_date','created_at','pk'):
        result[b.item_id].append(b)
    return result


def available_for(item,balance,batches,day):
    if not balance:return ZERO
    if not tracked(item,batches):return balance.available_quantity
    if balance.quantity_reserved or balance.quantity_quarantined:return ZERO
    if sum((b.remaining_quantity for b in batches),ZERO)!=balance.quantity_in_stock:return ZERO
    return min(balance.available_quantity,sum((b.remaining_quantity for b in batches if eligible(item,b,day,any(x.expiry_date for x in batches))),ZERO))


def allocate(store_id,demand,balances,lock=False,day=None):
    day=day or timezone.localdate()
    groups=batch_groups(store_id,demand.keys(),lock)
    plans={}
    for key,qty in demand.items():
        balance=balances[key];item=balance.item;batches=groups[key]
        if not item.is_active:raise ValidationError('Inactive product cannot be sold.')
        is_tracked=tracked(item,batches)
        if is_tracked:
            if not enabled():raise ValidationError('Retail FEFO pilot is disabled.')
            if qty>available_for(item,balance,batches,day):
                raise ValidationError('Insufficient verified, unexpired lot stock. Resolve reservations, quarantine or batch reconciliation first.')
        remaining=qty;pieces=[]
        for b in batches:
            if remaining<=0:break
            if is_tracked and not eligible(item,b,day,any(x.expiry_date for x in batches)):continue
            take=min(remaining,b.remaining_quantity).quantize(QTY)
            if take>0:
                pieces.append((b,take));remaining-=take
        if is_tracked and remaining!=0:raise ValidationError('Insufficient verified FEFO stock.')
        plans[key]=(is_tracked,pieces)
    return plans


def lot_evidence(item_id,pieces):
    return [dict(item=str(item_id),batch_id=str(b.pk),batch_number=b.batch_number,
        expiry_date=b.expiry_date.isoformat() if b.expiry_date else None,quantity=format(q,'.4f')) for b,q in pieces]


def consume(pieces):
    for b,q in pieces:
        if q<=0 or q>b.remaining_quantity:raise ValidationError('Batch availability changed.')
        b.remaining_quantity-=q
        b.save(update_fields=['remaining_quantity','updated_at'])
