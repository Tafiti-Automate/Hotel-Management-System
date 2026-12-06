from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("accounts", "0006_employee_access_request")]
    operations = [
        migrations.AddField(model_name="user", name="login_failure_count", field=models.PositiveSmallIntegerField(default=0, editable=False)),
        migrations.AddField(model_name="user", name="login_failure_since", field=models.DateTimeField(null=True, blank=True, editable=False)),
        migrations.AddField(model_name="user", name="login_locked_until", field=models.DateTimeField(null=True, blank=True, editable=False)),
        migrations.AddField(model_name="user", name="mfa_secret_encrypted", field=models.TextField(blank=True, default="", editable=False)),
        migrations.AddField(model_name="user", name="mfa_last_step", field=models.BigIntegerField(default=-1, editable=False)),
    ]
