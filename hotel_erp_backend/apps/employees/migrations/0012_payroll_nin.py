from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("employees", "0011_shift_attendance_payroll_evidence")]
    operations = [
        migrations.AddField(
            model_name="payrollprofile", name="nin_number",
            field=models.CharField(max_length=50, blank=True),
        ),
    ]
