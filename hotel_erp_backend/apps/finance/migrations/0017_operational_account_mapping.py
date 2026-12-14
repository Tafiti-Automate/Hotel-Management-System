import uuid
from django.conf import settings
from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('finance','0016_chart_import'),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name='OperationalAccountMapping',fields=[
            ('id',models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ('profile',models.CharField(max_length=40)),('accounts',models.JSONField(default=dict)),
            ('status',models.CharField(max_length=12,default='submitted',choices=[(s,s.title()) for s in ('submitted','approved','rejected','superseded')])),
            ('evidence',models.CharField(max_length=500)),('review_note',models.CharField(max_length=500,blank=True)),
            ('created_at',models.DateTimeField(auto_now_add=True)),('reviewed_at',models.DateTimeField(null=True,blank=True)),
            ('branch',models.ForeignKey('departments.Branch',on_delete=models.PROTECT)),
            ('outlet',models.ForeignKey('inventory.StoreLocation',on_delete=models.PROTECT,null=True,blank=True)),
            ('prepared_by',models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')),
            ('reviewed_by',models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+',null=True,blank=True)),
        ],options={'constraints':[
            models.UniqueConstraint(fields=('branch','profile'),condition=models.Q(outlet__isnull=True,status='approved'),name='fin_map_property_approved'),
            models.UniqueConstraint(fields=('branch','outlet','profile'),condition=models.Q(outlet__isnull=False,status='approved'),name='fin_map_outlet_approved'),
        ]}),
    ]
