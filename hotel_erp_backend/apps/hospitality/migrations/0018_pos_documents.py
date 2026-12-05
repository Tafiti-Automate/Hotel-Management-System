from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies=[("hospitality","0017_pos_day_closure")]
    operations=[
        migrations.AddField(model_name="poscheck",name="pax",field=models.PositiveSmallIntegerField(null=True,blank=True)),
        migrations.AddField(model_name="poscheck",name="footer_snapshot",field=models.CharField(max_length=500,blank=True,default=""),preserve_default=False),
        migrations.AddConstraint(model_name="poscheck",constraint=models.CheckConstraint(condition=models.Q(pax__isnull=True)|models.Q(pax__gte=1,pax__lte=255),name="pos_check_pax_range")),
        migrations.AlterField(model_name="posbilloperation",name="action",field=models.CharField(max_length=20,choices=[("split","Split"),("merge","Merge"),("transfer_table","Transfer table"),("transfer_waiter","Transfer waiter"),("cancel","Cancel draft"),("discount","Discount"),("extra_charge","Extra charge"),("remove_charge","Remove extra charge"),("set_pax","Number of Pax")])),
    ]
