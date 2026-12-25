"""Compare retail receipt arithmetic at the declared currency precision on both databases."""
from django.db import migrations, models
from django.db.models.functions import Round


class Migration(migrations.Migration):
    dependencies = [('sales', '0007_retail_receipt_context')]
    operations = [
        migrations.RemoveConstraint(model_name='retailcashsale', name='retail_cash_balanced'),
        migrations.AddConstraint(
            model_name='retailcashsale',
            constraint=models.CheckConstraint(
                condition=models.Q(gross__gt=0,net__gte=0,tax__gte=0,cogs__gt=0,change__gte=0,
                gross=Round(models.F('net')+models.F('tax'), precision=2),
                change=Round(models.F('tendered')-models.F('gross'), precision=2))
                & models.Q(gross=Round(models.F('gross'), precision=2),
                net=Round(models.F('net'), precision=2),tax=Round(models.F('tax'), precision=2),
                change=Round(models.F('change'), precision=2),tendered=Round(models.F('tendered'), precision=2)),
                name='retail_cash_balanced'),
        ),
    ]
