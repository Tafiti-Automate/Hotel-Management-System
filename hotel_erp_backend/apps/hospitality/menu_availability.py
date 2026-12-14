"""Read-only menu availability from the same outlet balances used by settlement.

Availability is a whole-serving estimate, not a reservation or a settlement
authorization. Draft orders never move stock. Settlement remains atomic.
"""
from decimal import Decimal, ROUND_DOWN
from django.core.exceptions import ValidationError
from apps.inventory.models import InventoryBalance, InventoryBatch
from apps.inventory.sale_batches import tracked_batch_filter
from apps.materials_control.recipe_costing import expand_recipe_demand


def menu_availability(recipes, outlet_id):
    demand_by_recipe = {}
    item_ids = set()
    for recipe in recipes:
        try:
            demand = expand_recipe_demand(recipe, Decimal('1'))
            if not demand or any(q <= 0 for q in demand.values()):
                raise ValidationError('Missing stock ingredients.')
            demand_by_recipe[recipe.pk] = demand
            item_ids.update(demand)
        except ValidationError:
            demand_by_recipe[recipe.pk] = None
    balances = {b.item_id:b for b in InventoryBalance.objects.filter(
        store_id=outlet_id, item_id__in=item_ids).select_related('item')}
    batch_items = set(InventoryBatch.objects.filter(store_id=outlet_id,
        item_id__in=item_ids, remaining_quantity__gt=0).filter(tracked_batch_filter()).values_list('item_id',flat=True))
    results = {}
    for recipe in recipes:
        demand = demand_by_recipe[recipe.pk]
        if demand is None:
            results[recipe.pk] = {'available_servings':None,'stock_status':'recipe_unavailable'}
            continue
        servings = min((balances[i].available_quantity if i in balances else Decimal('0')) / q
                       for i,q in demand.items()).to_integral_value(rounding=ROUND_DOWN)
        status = 'available' if servings > 0 else 'out_of_stock'
        if any(i in batch_items or (i in balances and (
            balances[i].item.batch_tracking or balances[i].item.expiry_tracking or
            not balances[i].item.is_active)) for i in demand):
            status = 'stock_review'
        elif any(i in balances and balances[i].available_quantity>0 and
                 balances[i].weighted_average_cost<=0 for i in demand):
            status = 'stock_review'
        results[recipe.pk] = {'available_servings':str(servings),'stock_status':status}
    return results
