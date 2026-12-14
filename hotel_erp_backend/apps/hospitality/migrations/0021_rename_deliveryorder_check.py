from django.db import migrations

class Migration(migrations.Migration):
    dependencies = [('hospitality','0020_membership_delivery')]
    operations = [migrations.RenameField(model_name='deliveryorder',old_name='check',new_name='pos_check')]
