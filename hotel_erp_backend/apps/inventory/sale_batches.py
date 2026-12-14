"""Ordinary unlabelled receipt layers for WAC sales.

GRNs create InventoryBatch rows even for untracked articles. Those anonymous
layers can be reduced FIFO without pretending that tracked-lot traceability
or expiry-aware selling has been implemented. The caller holds the stock
balance locks and posts the quantity and WAC movement in the same transaction.
"""
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db.models import Q
from apps.inventory.models import InventoryBatch

REVIEW = "Batch-managed goods require the controlled FEFO retail workflow."

def tracked_batch_filter():
    return Q(expiry_date__isnull=False) | ~Q(batch_number="")

def lock_ordinary_sale_batches(store_id, demand, balances):
    for item_id in demand:
        item = balances[item_id].item
        if not item.is_active:
            raise ValidationError("Inactive articles cannot be sold.")
        if item.batch_tracking or item.expiry_tracking:
            raise ValidationError(REVIEW)
    grouped = {item_id: [] for item_id in demand}
    batches = InventoryBatch.objects.select_for_update().filter(
        store_id=store_id, item_id__in=demand, remaining_quantity__gt=0
    ).order_by("item_id", "received_date", "created_at", "pk")
    for batch in batches:
        if batch.expiry_date is not None or batch.batch_number:
            raise ValidationError(REVIEW)
        grouped[batch.item_id].append(batch)
    return grouped

def consume_ordinary_sale_batches(batches, quantity):
    # Opening balances, transfers and other non-lot stock can lack receipt
    # layers. Reduce the available anonymous layers up to the sale quantity;
    # the balance row is the authoritative cumulative quantity.
    remaining = quantity
    for batch in batches:
        if remaining <= 0:
            break
        consumed = min(batch.remaining_quantity, remaining)
        batch.remaining_quantity -= consumed
        batch.save(update_fields=("remaining_quantity", "updated_at"))
        remaining -= consumed
