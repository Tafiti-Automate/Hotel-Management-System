import uuid
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion as deletion


class Migration(migrations.Migration):
    dependencies=[('inventory','0042_stocktake_dates_corrections_and_values')]
    operations=[
        migrations.CreateModel(name='RetailOffer',fields=[
            ('id',models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ('store',models.ForeignKey(to='inventory.storelocation',on_delete=deletion.PROTECT)),
            ('item',models.ForeignKey(to='inventory.item',on_delete=deletion.PROTECT)),
            ('unit',models.ForeignKey(to='inventory.unitofmeasure',on_delete=deletion.PROTECT)),
            ('conversion_factor',models.DecimalField(max_digits=12,decimal_places=4)),
            ('weighted',models.BooleanField(default=False)),
            ('is_active',models.BooleanField(default=True)),
            ('created_by',models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT,related_name='+')),
            ('created_at',models.DateTimeField(auto_now_add=True)),
        ],options={'constraints':[models.UniqueConstraint(fields=('store','item','unit'),name='retail_offer_store_item_unit'),models.CheckConstraint(condition=models.Q(conversion_factor__gt=0),name='retail_offer_positive_factor')]}),
        migrations.CreateModel(name='RetailBarcode',fields=[
            ('id',models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ('store',models.ForeignKey(to='inventory.storelocation',on_delete=deletion.PROTECT)),
            ('offer',models.ForeignKey(to='inventory.retailoffer',on_delete=deletion.PROTECT,related_name='barcodes')),
            ('code',models.CharField(max_length=100)),
        ],options={'constraints':[models.UniqueConstraint(fields=('store','code'),name='retail_barcode_store_code')]}),
        migrations.CreateModel(name='RetailPrice',fields=[
            ('id',models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ('offer',models.ForeignKey(to='inventory.retailoffer',on_delete=deletion.PROTECT,related_name='prices')),
            ('effective_date',models.DateField()),
            ('retail_price',models.DecimalField(max_digits=15,decimal_places=2)),
            ('wholesale_price',models.DecimalField(max_digits=15,decimal_places=2,null=True,blank=True)),
            ('wholesale_minimum',models.DecimalField(max_digits=12,decimal_places=4,null=True,blank=True)),
            ('tax_category',models.CharField(max_length=16,choices=[('standard','Standard'),('zero','Zero-rated'),('exempt','Exempt')])),
            ('tax_rate',models.DecimalField(max_digits=7,decimal_places=4)),
            ('evidence',models.CharField(max_length=500)),
            ('created_by',models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT,related_name='+')),
            ('created_at',models.DateTimeField(auto_now_add=True)),
        ],options={'constraints':[
            models.CheckConstraint(condition=models.Q(retail_price__gt=0,tax_rate__gte=0,tax_rate__lte=100),name='retail_price_valid'),
            models.CheckConstraint(condition=models.Q(wholesale_price__isnull=True,wholesale_minimum__isnull=True)|models.Q(wholesale_price__gt=0,wholesale_minimum__gt=0,wholesale_price__lte=models.F('retail_price')),name='retail_wholesale_valid'),
        ],'indexes':[models.Index(fields=('offer','effective_date','created_at'),name='retail_price_effective_idx')]}),
    ]
