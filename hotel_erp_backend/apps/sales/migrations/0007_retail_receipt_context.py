from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('sales', '0006_retail_return_inspection')]
    operations = [
        migrations.AddField(
            model_name='retailcashsale',
            name='receipt_context',
            field=models.JSONField(default=dict, blank=True),
        ),
    ]
