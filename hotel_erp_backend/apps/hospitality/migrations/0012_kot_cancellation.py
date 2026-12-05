import uuid
from django.db import migrations, models
import django.db.models.deletion as deletion

class Migration(migrations.Migration):
    dependencies=[("hospitality","0011_pos_line_discount")]
    operations=[
        migrations.AlterField(model_name="kitchenorderticket",name="status",field=models.CharField(max_length=20,choices=[("new","New"),("seen","Seen"),("processing","Processing"),("ready","Ready"),("cancelled","Cancelled")],default="new")),
        migrations.CreateModel(name="KOTCancellation",fields=[
            ("id",models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ("request_id",models.UUIDField(unique=True)),("reason",models.CharField(max_length=250)),
            ("created_at",models.DateTimeField(auto_now_add=True)),
            ("status",models.CharField(max_length=16,choices=[("pending","Pending"),("approved","Approved"),("rejected","Rejected")],default="pending")),
            ("reviewed_at",models.DateTimeField(null=True,blank=True)),("review_note",models.CharField(max_length=250,blank=True)),
            ("line",models.ForeignKey(to="hospitality.posorderline",on_delete=deletion.PROTECT,related_name="kitchen_cancellations")),
            ("requested_by",models.ForeignKey(to="employees.employee",on_delete=deletion.PROTECT,related_name="+")),
            ("reviewed_by",models.ForeignKey(to="employees.employee",on_delete=deletion.PROTECT,related_name="+",null=True,blank=True)),
        ],options={"ordering":("-created_at",),"constraints":[models.UniqueConstraint(fields=("line",),condition=models.Q(status__in=("pending","approved")),name="kot_cancel_active_line")]}),
    ]
