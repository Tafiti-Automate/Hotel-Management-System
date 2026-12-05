import uuid
from django.db import migrations, models
from django.conf import settings
import django.db.models.deletion as deletion

class Migration(migrations.Migration):
    dependencies=[("hospitality","0018_pos_documents"),("materials_control","0008_recipe_production_department"),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations=[
        migrations.CreateModel(name="POSMenuProfile",fields=[
            ("recipe",models.OneToOneField(primary_key=True,serialize=False,to="materials_control.recipe",on_delete=deletion.PROTECT,related_name="pos_menu_profile")),
            ("category",models.CharField(blank=True,max_length=80)),
            ("description",models.CharField(blank=True,max_length=250)),
            ("hidden",models.BooleanField(default=False)),
        ]),
        migrations.CreateModel(name="POSMenuChange",fields=[
            ("id",models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ("previous",models.JSONField()),("current",models.JSONField()),("reason",models.CharField(max_length=250)),
            ("created_at",models.DateTimeField(auto_now_add=True)),
            ("actor",models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT)),
            ("recipe",models.ForeignKey(to="materials_control.recipe",on_delete=deletion.PROTECT,related_name="pos_menu_changes")),
        ]),
    ]
