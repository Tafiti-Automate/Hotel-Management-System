from django.db import migrations, models
import django.db.models.deletion as deletion

class Migration(migrations.Migration):
    dependencies=[("hospitality","0013_pos_extra_charge")]
    operations=[
        migrations.AddField(model_name="poscheck",name="room_service_delivered_at",field=models.DateTimeField(null=True,blank=True)),
        migrations.AddField(model_name="poscheck",name="room_service_delivered_by",field=models.ForeignKey(to="employees.employee",on_delete=deletion.PROTECT,null=True,blank=True,related_name="delivered_room_service_checks")),
        migrations.AddField(model_name="poscheck",name="room_service_delivery_note",field=models.CharField(max_length=250,blank=True,default=""),preserve_default=False),
        migrations.AddConstraint(model_name="poscheck",constraint=models.UniqueConstraint(fields=("reservation","outlet"),condition=models.Q(status="open",reservation__isnull=False),name="unique_open_room_service_per_outlet")),
        migrations.AddConstraint(model_name="poscheck",constraint=models.CheckConstraint(condition=models.Q(room_service_delivered_at__isnull=True,room_service_delivered_by__isnull=True)|models.Q(reservation__isnull=False,room_service_delivered_at__isnull=False,room_service_delivered_by__isnull=False),name="room_service_delivery_evidence")),
    ]
