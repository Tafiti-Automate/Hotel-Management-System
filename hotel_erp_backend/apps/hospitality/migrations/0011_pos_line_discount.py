from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies=[("hospitality","0010_pos_bill_operations")]
    operations=[
        migrations.AddField(model_name="posorderline",name="discount_amount",field=models.DecimalField(max_digits=17,decimal_places=2,default=0)),
        migrations.AddConstraint(model_name="posorderline",constraint=models.CheckConstraint(condition=models.Q(discount_amount__gte=0),name="pos_line_discount_nonnegative")),
        migrations.AlterField(model_name="posbilloperation",name="action",field=models.CharField(max_length=20,choices=[("split","Split"),("merge","Merge"),("transfer_table","Transfer table"),("transfer_waiter","Transfer waiter"),("cancel","Cancel draft"),("discount","Discount")])),
    ]
