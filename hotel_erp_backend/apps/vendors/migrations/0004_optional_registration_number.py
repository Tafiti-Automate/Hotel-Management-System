from django.db import migrations, models

def normalize_blank(apps, schema_editor):
    apps.get_model("vendors", "Supplier").objects.filter(registration_number="").update(registration_number=None)

class Migration(migrations.Migration):
    dependencies = [("vendors", "0003_alter_supplier_email")]
    operations = [
        migrations.AlterField(model_name="supplier", name="registration_number", field=models.CharField(max_length=100, unique=True, blank=True, null=True)),
        migrations.RunPython(normalize_blank, migrations.RunPython.noop),
    ]
