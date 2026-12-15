from django.db import migrations,models


class Migration(migrations.Migration):
    dependencies=[('inventory','0043_retail_catalogue')]
    operations=[migrations.AlterField(model_name='stockledger',name='reference_type',field=models.CharField(max_length=50,choices=[["goods_receipt","Goods Receipt"],["grn_receipt","GRN Receipt"],["transit_dispatch","Transit Dispatch"],["transit_pickup","Transit Pickup"],["purchase_order","Purchase Order"],["stock_adjustment","Stock Adjustment"],["stock_issue","Stock Issue"],["stock_transfer","Stock Transfer"],["sale","Sale"],["retail_return","Retail Return Recovery"],["return_to_vendor","Return to Vendor"],["store_return","Store Return"],["stock_count","Stock Count"],["waste","Waste / Spoilage"],["pos_depletion","POS Recipe Depletion"]]))]
