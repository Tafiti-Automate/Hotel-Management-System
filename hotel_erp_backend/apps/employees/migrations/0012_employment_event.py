import uuid
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion as deletion

class Migration(migrations.Migration):
    dependencies=[("employees","0011_shift_attendance_payroll_evidence"),("accounts","0006_employee_access_request"),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations=[migrations.CreateModel(name="EmploymentEvent",fields=[
        ("id",models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
        ("employee",models.ForeignKey(to="employees.employee",on_delete=deletion.PROTECT,related_name="employment_events")),
        ("action",models.CharField(max_length=24,choices=[(x,x.replace("_"," ").title()) for x in ("suspend_access","transfer","resignation","termination","retirement","rehire")])),
        ("effective_date",models.DateField()),("reason",models.CharField(max_length=500)),
        ("before",models.JSONField()),("after",models.JSONField()),
        ("actor",models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT,related_name="employment_events_applied")),
        ("recorded_at",models.DateTimeField(auto_now_add=True)),
    ],options={"ordering":("-recorded_at","-id")})]
