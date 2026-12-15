import uuid
from django.db import migrations,models
import django.db.models.deletion as deletion


class Migration(migrations.Migration):
    dependencies=[('sales','0003_four_decimal_quantities'),('finance','0026_shared_cost_allocation'),('inventory','0043_retail_catalogue')]
    operations=[
        migrations.CreateModel(name='RetailTill',fields=[
            ('id',models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ('store',models.ForeignKey(to='inventory.storelocation',on_delete=deletion.PROTECT)),
            ('cashier',models.ForeignKey(to='employees.employee',on_delete=deletion.PROTECT)),
            ('business_date',models.DateField()),
            ('opening_float',models.DecimalField(max_digits=15,decimal_places=2)),
            ('opened_at',models.DateTimeField(auto_now_add=True)),
            ('status',models.CharField(max_length=10,default='open',choices=[('open','Open'),('closed','Closed')])),
            ('closing_count',models.DecimalField(max_digits=15,decimal_places=2,null=True,blank=True)),
            ('closed_at',models.DateTimeField(null=True,blank=True)),
        ],options={'constraints':[models.UniqueConstraint(fields=('cashier',),condition=models.Q(status='open'),name='retail_one_open_till'),models.CheckConstraint(condition=models.Q(opening_float__gte=0),name='retail_till_float_positive')]}),
        migrations.CreateModel(name='RetailCashSale',fields=[
            ('id',models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ('till',models.ForeignKey(to='sales.retailtill',on_delete=deletion.PROTECT,related_name='receipts')),
            ('request_key',models.UUIDField()),
            ('fingerprint',models.CharField(max_length=64)),
            ('request_digest',models.CharField(max_length=64)),
            ('receipt_number',models.CharField(max_length=50,unique=True)),
            ('business_date',models.DateField()),
            ('gross',models.DecimalField(max_digits=15,decimal_places=2)),
            ('net',models.DecimalField(max_digits=15,decimal_places=2)),
            ('tax',models.DecimalField(max_digits=15,decimal_places=2)),
            ('cogs',models.DecimalField(max_digits=18,decimal_places=2)),
            ('tendered',models.DecimalField(max_digits=15,decimal_places=2)),
            ('change',models.DecimalField(max_digits=15,decimal_places=2)),
            ('lines',models.JSONField(default=list)),
            ('movements',models.JSONField(default=list)),
            ('account_codes',models.JSONField(default=dict)),
            ('journal',models.OneToOneField(to='finance.ledgerjournal',on_delete=deletion.PROTECT)),
            ('cashflow',models.OneToOneField(to='finance.cashflow',on_delete=deletion.PROTECT)),
            ('created_at',models.DateTimeField(auto_now_add=True)),
        ],options={'constraints':[models.UniqueConstraint(fields=('till','request_key'),name='retail_cash_request_unique'),
            models.CheckConstraint(condition=models.Q(gross__gt=0,net__gte=0,tax__gte=0,cogs__gt=0,gross=models.F('net')+models.F('tax'),change=models.F('tendered')-models.F('gross'),change__gte=0),name='retail_cash_balanced')]}),
    ]
