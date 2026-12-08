from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone

from core.validators.quantities import validate_non_negative_decimal


def backfill_stocktake_costs(apps, schema_editor):
    InventoryBalance = apps.get_model("inventory", "InventoryBalance")
    StockCountItem = apps.get_model("inventory", "StockCountItem")
    balances = {
        (str(store_id), str(item_id)): cost
        for store_id, item_id, cost in InventoryBalance.objects.filter(
            weighted_average_cost__gt=0
        ).values_list("store_id", "item_id", "weighted_average_cost")
    }
    pending = []
    for line in StockCountItem.objects.select_related("stock_count").iterator(chunk_size=500):
        cost = balances.get((str(line.stock_count.store_id), str(line.item_id)))
        if cost is not None:
            line.unit_cost_snapshot = cost
            pending.append(line)
        if len(pending) >= 500:
            StockCountItem.objects.bulk_update(pending, ("unit_cost_snapshot",))
            pending = []
    if pending:
        StockCountItem.objects.bulk_update(pending, ("unit_cost_snapshot",))


class Migration(migrations.Migration):
    dependencies = [("inventory", "0041_month_end_department_cost")]

    operations = [
        migrations.AlterField(
            model_name="stockcount",
            name="count_date",
            field=models.DateField(default=django.utils.timezone.localdate),
        ),
        migrations.AddField(
            model_name="stockcount",
            name="correction_of",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="correction_counts",
                to="inventory.stockcount",
            ),
        ),
        migrations.AddField(
            model_name="stockcount",
            name="correction_reason",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="stockcountitem",
            name="unit_cost_snapshot",
            field=models.DecimalField(
                blank=True,
                decimal_places=4,
                max_digits=15,
                null=True,
                validators=[validate_non_negative_decimal],
            ),
        ),
        migrations.RunPython(backfill_stocktake_costs, migrations.RunPython.noop),
    ]
