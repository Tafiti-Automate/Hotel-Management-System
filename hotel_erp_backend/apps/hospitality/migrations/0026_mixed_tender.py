from django.db import migrations,models
class Migration(migrations.Migration):
    dependencies=[('hospitality','0025_electronic_receipt')]
    operations=[
        migrations.AddField(model_name='poselectronicevidence',name='planned_cash_amount',field=models.DecimalField(max_digits=15,decimal_places=2,default=0)),
        migrations.AddConstraint(model_name='poselectronicevidence',constraint=models.CheckConstraint(condition=models.Q(planned_cash_amount__gte=0),name='pos_evidence_cash_nonnegative')),
        migrations.AddField(model_name='poselectronicreceipt',name='cash_amount',field=models.DecimalField(max_digits=15,decimal_places=2,default=0)),
        migrations.AddField(model_name='poselectronicreceipt',name='cash_account',field=models.ForeignKey('finance.LedgerAccount',on_delete=models.PROTECT,null=True,blank=True,related_name='mixed_pos_cash_receipts')),
        migrations.AddField(model_name='poselectronicreceipt',name='cashflow',field=models.OneToOneField('finance.CashFlow',on_delete=models.PROTECT,null=True,blank=True,related_name='mixed_pos_receipt')),
        migrations.AddConstraint(model_name='poselectronicreceipt',constraint=models.CheckConstraint(condition=models.Q(cash_amount__gte=0,cash_amount__lt=models.F('gross')),name='pos_electronic_cash_range')),
        migrations.AddConstraint(model_name='poselectronicreceipt',constraint=models.CheckConstraint(condition=models.Q(cash_amount=0,cash_account__isnull=True,cashflow__isnull=True)|models.Q(cash_amount__gt=0,cash_account__isnull=False,cashflow__isnull=False),name='pos_electronic_cash_links')),
    ]
