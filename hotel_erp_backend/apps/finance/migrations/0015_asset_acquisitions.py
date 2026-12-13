from django.db import migrations, models
import django.db.models.deletion as deletion

class Migration(migrations.Migration):
    dependencies = [('finance','0014_room_statistics'), ('procurement','0040_supplier_return_created_by_state')]
    operations = [
        migrations.AddField(model_name='fixedasset',name='receipt_item',field=models.ForeignKey(to='procurement.goodsreceiptitem',on_delete=deletion.PROTECT,null=True,blank=True,related_name='fixed_assets')),
        migrations.AddField(model_name='fixedasset',name='receipt_unit',field=models.PositiveIntegerField(null=True,blank=True)),
        migrations.AddField(model_name='fixedasset',name='acquisition_journal',field=models.OneToOneField(to='finance.ledgerjournal',on_delete=deletion.PROTECT,null=True,blank=True,related_name='acquired_asset')),
        migrations.AddField(model_name='fixedasset',name='location',field=models.CharField(max_length=150,blank=True)),
        migrations.AddField(model_name='fixedasset',name='serial_number',field=models.CharField(max_length=100,blank=True)),
        migrations.AddConstraint(model_name='fixedasset',constraint=models.UniqueConstraint(fields=('receipt_item','receipt_unit'),name='fin_asset_receipt_unit_unique')),
        migrations.AddConstraint(model_name='fixedasset',constraint=models.CheckConstraint(condition=(models.Q(receipt_item__isnull=True,receipt_unit__isnull=True,acquisition_journal__isnull=True)|models.Q(receipt_item__isnull=False,receipt_unit__isnull=False,receipt_unit__gt=0,acquisition_journal__isnull=False)),name='fin_asset_acquisition_link')),
    ]
