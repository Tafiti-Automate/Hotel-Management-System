from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies=[("accounts","0004_department_supervisor_and_store_controls")]
    operations=[
        migrations.AddField(model_name="user",name="must_change_password",field=models.BooleanField(default=False)),
        migrations.AddField(model_name="user",name="temporary_password_expires_at",field=models.DateTimeField(blank=True,null=True)),
    ]
