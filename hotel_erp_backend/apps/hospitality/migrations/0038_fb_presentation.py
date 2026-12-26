from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("hospitality", "0037_propertyguest_nationality")]
    operations = [
        migrations.AddField(model_name="posmenuprofile", name="subcategory", field=models.CharField(blank=True, max_length=80)),
        migrations.AddField(model_name="posmenuprofile", name="photo_thumbnail", field=models.TextField(blank=True, editable=False)),
        migrations.AddField(model_name="posmenuprofile", name="photo_revision", field=models.CharField(blank=True, editable=False, max_length=64)),
        migrations.AddField(model_name="poscheck", name="bill_requested_at", field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="poscheck", name="table_cleared_at", field=models.DateTimeField(blank=True, null=True)),
    ]
