from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies=[("hospitality","0012_kot_cancellation")]
    operations=[
        migrations.AddField(model_name="poscheck",name="extra_charge",field=models.JSONField(default=dict,blank=True)),
        migrations.AlterField(model_name="posbilloperation",name="action",field=models.CharField(max_length=20,choices=[("split","Split"),("merge","Merge"),("transfer_table","Transfer table"),("transfer_waiter","Transfer waiter"),("cancel","Cancel draft"),("discount","Discount"),("extra_charge","Extra charge"),("remove_charge","Remove extra charge")])),
    ]
