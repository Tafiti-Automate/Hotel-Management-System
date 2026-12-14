from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('hospitality', '0031_supporting_departments')]

    operations = [
        migrations.AddField(
            model_name='maintenanceworkorder', name='recurrence_days',
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name='maintenanceworkorder', name='previous_order',
            field=models.OneToOneField('hospitality.maintenanceworkorder', on_delete=models.PROTECT,
                                       null=True, blank=True, related_name='next_order'),
        ),
        migrations.AddConstraint(
            model_name='maintenanceworkorder',
            constraint=models.CheckConstraint(
                condition=models.Q(recurrence_days=0) | models.Q(preventive=True, priority__in=('normal','urgent'),
                                                               recurrence_days__gte=1, recurrence_days__lte=365),
                name='hotel_maintenance_recurrence_valid',
            ),
        ),
    ]
