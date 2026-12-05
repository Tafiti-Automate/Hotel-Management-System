import uuid
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion as deletion

class Migration(migrations.Migration):
    dependencies=[("hospitality","0016_reservation_deposits"),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations=[
        migrations.CreateModel(name="POSDayClosure",fields=[
            ("id",models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ("business_date",models.DateField()),("closed_at",models.DateTimeField(auto_now_add=True)),
            ("note",models.CharField(max_length=500)),("snapshot",models.JSONField()),
            ("outlet",models.ForeignKey(to="inventory.storelocation",on_delete=deletion.PROTECT,related_name="pos_day_closures")),
            ("closed_by",models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT)),
        ],options={"constraints":[models.UniqueConstraint(fields=("outlet","business_date"),name="unique_pos_outlet_day_closure")]}),
    ]
