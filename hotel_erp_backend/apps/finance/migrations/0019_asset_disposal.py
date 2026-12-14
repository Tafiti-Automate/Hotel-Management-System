import uuid
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies=[('finance','0018_bank_statements')]
    operations=[migrations.CreateModel(name='AssetDisposal',fields=[
        ('id',models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
        ('asset',models.OneToOneField('finance.FixedAsset',on_delete=models.PROTECT,related_name='disposal')),
        ('journal',models.OneToOneField('finance.LedgerJournal',on_delete=models.PROTECT)),
        ('method',models.CharField(max_length=12,choices=[('write_off','Write off'),('sale','Sale')])),
        ('disposal_date',models.DateField()),
        ('cost',models.DecimalField(max_digits=18,decimal_places=2)),
        ('accumulated',models.DecimalField(max_digits=18,decimal_places=2)),
        ('proceeds',models.DecimalField(max_digits=18,decimal_places=2,default=0)),
        ('receipt_journal',models.OneToOneField('finance.LedgerJournal',on_delete=models.PROTECT,null=True,blank=True,related_name='asset_sale_receipt')),
        ('clearing_account',models.ForeignKey('finance.LedgerAccount',on_delete=models.PROTECT,null=True,blank=True,related_name='+')),
        ('result_account',models.ForeignKey('finance.LedgerAccount',on_delete=models.PROTECT,null=True,blank=True,related_name='+')),
        ('evidence',models.CharField(max_length=500)),
        ('created_at',models.DateTimeField(auto_now_add=True)),
    ],options={'constraints':[
        models.CheckConstraint(condition=models.Q(cost__gt=0,accumulated__gte=0,accumulated__lte=models.F('cost'),proceeds__gte=0),name='fin_disposal_amounts'),
        models.CheckConstraint(condition=(models.Q(method='write_off',proceeds=0,receipt_journal__isnull=True,clearing_account__isnull=True)|models.Q(method='sale',proceeds__gt=0,receipt_journal__isnull=False,clearing_account__isnull=False)),name='fin_disposal_source'),
    ]})]
