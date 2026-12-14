from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('hospitality', '0034_facility_billing_links')]
    operations = [
        migrations.AddField(model_name='lostproperty', name='retain_until',
            field=models.DateField(null=True, blank=True)),
        migrations.AddField(model_name='lostproperty', name='retention_policy',
            field=models.CharField(max_length=150, blank=True)),
        migrations.AddField(model_name='lostproperty', name='disposal_requested_by',
            field=models.ForeignKey('accounts.User', on_delete=models.PROTECT, null=True, blank=True, related_name='+')),
        migrations.AddField(model_name='lostproperty', name='disposal_approved_by',
            field=models.ForeignKey('accounts.User', on_delete=models.PROTECT, null=True, blank=True, related_name='+')),
        migrations.AddField(model_name='lostproperty', name='disposal_method',
            field=models.CharField(max_length=30, blank=True)),
        migrations.AddField(model_name='lostproperty', name='disposal_reference',
            field=models.CharField(max_length=150, blank=True)),
    ]
