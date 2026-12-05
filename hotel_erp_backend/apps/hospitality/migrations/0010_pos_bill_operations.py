import uuid
from django.db import migrations, models
import django.db.models.deletion as deletion


class Migration(migrations.Migration):
    dependencies=[("hospitality","0009_special_pos_authorizations")]
    operations=[
        migrations.AddField(model_name="poscheck",name="assigned_waiter",field=models.ForeignKey(to="employees.employee",on_delete=deletion.PROTECT,null=True,blank=True,related_name="assigned_pos_checks")),
        migrations.CreateModel(name="POSBillOperation",fields=[
            ("id",models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ("action",models.CharField(max_length=20,choices=[("split","Split"),("merge","Merge"),("transfer_table","Transfer table"),("transfer_waiter","Transfer waiter"),("cancel","Cancel draft")])),
            ("request_id",models.UUIDField()),("request_hash",models.CharField(max_length=64)),
            ("reason",models.CharField(max_length=250)),("evidence",models.JSONField(default=dict)),
            ("created_at",models.DateTimeField(auto_now_add=True)),
            ("source",models.ForeignKey(to="hospitality.poscheck",on_delete=deletion.PROTECT,related_name="bill_operations")),
            ("destination",models.ForeignKey(to="hospitality.poscheck",on_delete=deletion.PROTECT,null=True,blank=True,related_name="received_bill_operations")),
            ("actor",models.ForeignKey(to="employees.employee",on_delete=deletion.PROTECT)),
        ],options={"ordering":("-created_at",),"constraints":[models.UniqueConstraint(fields=("source","request_id"),name="pos_bill_operation_request")]}),
    ]
