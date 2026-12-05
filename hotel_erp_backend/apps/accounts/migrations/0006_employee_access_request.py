import uuid
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion as deletion

class Migration(migrations.Migration):
    dependencies=[("accounts","0005_required_password_setup"),("employees","0011_shift_attendance_payroll_evidence")]
    operations=[migrations.CreateModel(name="EmployeeAccessRequest",fields=[
        ("id",models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
        ("employee",models.ForeignKey(to="employees.employee",on_delete=deletion.PROTECT,related_name="access_requests")),
        ("property",models.ForeignKey(to="departments.branch",on_delete=deletion.PROTECT)),
        ("department",models.ForeignKey(to="departments.department",on_delete=deletion.PROTECT)),
        ("requested_role",models.CharField(max_length=150)),("reason",models.CharField(max_length=500)),
        ("requested_by",models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT,related_name="submitted_access_requests")),
        ("requested_at",models.DateTimeField(auto_now_add=True)),
        ("status",models.CharField(max_length=16,default="pending",choices=[(x,x.title()) for x in ("pending","approved","rejected","cancelled","fulfilled")])),
        ("reviewed_by",models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT,null=True,blank=True,related_name="reviewed_access_requests")),
        ("reviewed_at",models.DateTimeField(null=True,blank=True)),("review_note",models.CharField(max_length=500,blank=True)),
        ("fulfilled_by",models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT,null=True,blank=True,related_name="fulfilled_access_requests")),
        ("fulfilled_at",models.DateTimeField(null=True,blank=True)),
        ("cancelled_by",models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT,null=True,blank=True,related_name="cancelled_access_requests")),
        ("cancelled_at",models.DateTimeField(null=True,blank=True)),("cancellation_note",models.CharField(max_length=500,blank=True)),
    ],options={"ordering":("-requested_at",),"constraints":[models.UniqueConstraint(fields=("employee",),condition=models.Q(status__in=("pending","approved")),name="unique_open_employee_access_request")]})]
