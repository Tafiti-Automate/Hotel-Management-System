from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('organization', '0005_alter_hotel_logo_max_length')]
    operations = [
        migrations.CreateModel(name='TenantInstallation', fields=[
            ('id', models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False, serialize=False)),
            ('tenant_id', models.UUIDField(unique=True, editable=False)),
            ('hostname', models.CharField(max_length=253, editable=False)),
            ('profile', models.CharField(max_length=32, editable=False)),
            ('initial_company_id', models.UUIDField(editable=False)),
            ('initial_admin_username', models.CharField(max_length=150, editable=False)),
            ('created_at', models.DateTimeField(auto_now_add=True)),
        ], options={'constraints': [models.CheckConstraint(condition=models.Q(id=1), name='tenant_installation_singleton')]}),
    ]
