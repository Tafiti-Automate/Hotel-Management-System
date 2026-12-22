from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('inventory', '0045_retail_offer_photo')]

    operations = [
        migrations.AddField(model_name='retailbarcode', name='kind',
            field=models.CharField(max_length=12, choices=[('registered', 'Registered'), ('internal', 'Internal')], default='registered')),
        migrations.AddConstraint(model_name='retailbarcode',
            constraint=models.UniqueConstraint(fields=('code',), condition=models.Q(kind='internal'), name='retail_internal_code_unique')),
        migrations.AddConstraint(model_name='retailbarcode',
            constraint=models.UniqueConstraint(fields=('offer',), condition=models.Q(kind='internal'), name='retail_internal_offer_unique')),
    ]
