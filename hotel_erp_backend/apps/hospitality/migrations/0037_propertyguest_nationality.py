from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("hospitality", "0036_customer_credit_receipt")]
    operations = [migrations.AddField(model_name="propertyguest", name="nationality",
                                      field=models.CharField(max_length=100, blank=True))]
