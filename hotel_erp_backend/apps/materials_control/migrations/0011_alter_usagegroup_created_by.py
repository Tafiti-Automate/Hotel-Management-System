from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion as deletion

class Migration(migrations.Migration):
    dependencies = [('materials_control','0010_usage_groups'), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.AlterField(model_name='usagegroup',name='created_by',field=models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.SET_NULL,null=True,blank=True,related_name='created_%(class)ss')),
    ]
