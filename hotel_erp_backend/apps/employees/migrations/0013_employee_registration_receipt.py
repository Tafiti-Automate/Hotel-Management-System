from django.conf import settings
from django.db import migrations,models
import django.db.models.deletion as deletion

class Migration(migrations.Migration):
    dependencies=[("employees","0012_employment_event"),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations=[migrations.CreateModel(name="EmployeeRegistrationReceipt",fields=[
        ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
        ("actor",models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT)),
        ("key",models.UUIDField()),
        ("employee",models.OneToOneField(to="employees.employee",on_delete=deletion.PROTECT,related_name="registration_receipt")),
        ("digest",models.CharField(max_length=64)),("created_at",models.DateTimeField(auto_now_add=True)),
    ],options={"constraints":[models.UniqueConstraint(fields=("actor","key"),name="unique_employee_registration_retry")]})]
