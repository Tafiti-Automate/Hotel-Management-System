import uuid
from django.conf import settings
from django.db import migrations,models
import django.db.models.deletion as deletion


class Migration(migrations.Migration):
    dependencies=[('sales','0004_retail_cash_pilot')]
    operations=[
        migrations.CreateModel(name='RetailCashReturn',fields=[
            ('id',models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ('sale',models.ForeignKey(to='sales.retailcashsale',on_delete=deletion.PROTECT,related_name='returns')),
            ('offer_id',models.UUIDField()),
            ('request_key',models.UUIDField()),
            ('quantity',models.DecimalField(max_digits=10,decimal_places=4)),
            ('gross',models.DecimalField(max_digits=15,decimal_places=2)),
            ('tax',models.DecimalField(max_digits=15,decimal_places=2)),
            ('disposition',models.CharField(max_length=20,choices=[('damaged','Damaged'),('not_recovered','Not recovered')])),
            ('reason',models.CharField(max_length=500)),
            ('status',models.CharField(max_length=12,default='pending',choices=[(v,v.title()) for v in ('pending','approved','rejected','paid')])),
            ('requested_by',models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT,related_name='+')),
            ('reviewed_by',models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT,related_name='+',null=True,blank=True)),
            ('review_note',models.CharField(max_length=500,blank=True)),
            ('reviewed_at',models.DateTimeField(null=True,blank=True)),
            ('paid_by',models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.PROTECT,related_name='+',null=True,blank=True)),
            ('paid_at',models.DateTimeField(null=True,blank=True)),
            ('payout_note',models.CharField(max_length=500,blank=True)),
            ('journal',models.OneToOneField(to='finance.ledgerjournal',on_delete=deletion.PROTECT,null=True,blank=True)),
            ('cashflow',models.OneToOneField(to='finance.cashflow',on_delete=deletion.PROTECT,null=True,blank=True)),
            ('created_at',models.DateTimeField(auto_now_add=True)),
        ],options={'constraints':[
            models.UniqueConstraint(fields=('sale','request_key'),name='retail_return_request_unique'),
            models.UniqueConstraint(fields=('sale','offer_id'),condition=models.Q(status__in=('pending','approved')),name='retail_one_pending_return_line'),
            models.CheckConstraint(condition=models.Q(quantity__gt=0,gross__gt=0,tax__gte=0,tax__lte=models.F('gross')),name='retail_return_positive'),
        ]}),
    ]
