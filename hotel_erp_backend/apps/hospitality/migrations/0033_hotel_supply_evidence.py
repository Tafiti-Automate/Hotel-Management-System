import uuid
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('hospitality', '0032_maintenance_recurrence'),
        ('inventory', '0042_stocktake_dates_corrections_and_values'),
    ]
    operations = [
        migrations.CreateModel(
            name='HotelSupplyEvidence',
            fields=[
                ('id', models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
                ('branch', models.ForeignKey('departments.Branch', on_delete=models.PROTECT)),
                ('created_by', models.ForeignKey('accounts.User', on_delete=models.PROTECT, related_name='+')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('consumption', models.OneToOneField('inventory.DepartmentConsumption', on_delete=models.PROTECT, null=True, blank=True)),
                ('transfer_line', models.OneToOneField('inventory.StockTransferItem', on_delete=models.PROTECT, null=True, blank=True)),
                ('recipe', models.ForeignKey('materials_control.Recipe', on_delete=models.PROTECT, null=True, blank=True)),
                ('note', models.CharField(max_length=250)),
            ],
            options={'constraints': [models.CheckConstraint(
                condition=(models.Q(consumption__isnull=False, transfer_line__isnull=True, recipe__isnull=True)
                           | models.Q(consumption__isnull=True, transfer_line__isnull=False, recipe__isnull=False)),
                name='hotel_supply_evidence_one_source',
            )]},
        ),
    ]
