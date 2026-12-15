import uuid
from django.conf import settings
from django.db import migrations,models
import django.db.models.deletion as deletion


class Migration(migrations.Migration):
    dependencies=[('sales','0005_retail_cash_returns'),('inventory','0044_retail_return_reference')]
    operations=[
        migrations.AlterField(model_name='retailcashreturn',name='disposition',field=models.CharField(max_length=20,choices=[('damaged','Damaged'),('not_recovered','Not recovered'),('received','Received for inspection')])),
        migrations.CreateModel(name='RetailReturnInspection',fields=[
            ('id',models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ('refund',models.OneToOneField(to='sales.retailcashreturn',on_delete=deletion.PROTECT,related_name='inspection')),
            ('condition',models.CharField(max_length=20,choices=[(v,v.title()) for v in ('resellable','damaged','expired','defective')])),
            ('evidence',models.CharField(max_length=500)),
            ('status',models.CharField(max_length=12,default='pending',choices=[(v,v.title()) for v in ('pending','approved','rejected','restored')])),
            ('inspected_by',models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT,related_name='+')),
            ('reviewed_by',models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT,related_name='+',null=True,blank=True)),
            ('review_note',models.CharField(max_length=500,blank=True)),
            ('reviewed_at',models.DateTimeField(null=True,blank=True)),
            ('restored_by',models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT,related_name='+',null=True,blank=True)),
            ('restored_at',models.DateTimeField(null=True,blank=True)),
            ('base_quantity',models.DecimalField(max_digits=14,decimal_places=4,default=0)),
            ('original_unit_cost',models.DecimalField(max_digits=15,decimal_places=4,default=0)),
            ('recovered_cost',models.DecimalField(max_digits=18,decimal_places=2,default=0)),
            ('movement',models.OneToOneField(to='inventory.stockledger',on_delete=deletion.PROTECT,null=True,blank=True)),
            ('journal',models.OneToOneField(to='finance.ledgerjournal',on_delete=deletion.PROTECT,null=True,blank=True)),
            ('created_at',models.DateTimeField(auto_now_add=True)),
        ]),
    ]
