from datetime import timedelta
from decimal import Decimal
import pytest
from django.test import override_settings
from django.utils import timezone
from apps.inventory.models import Category,Item,UnitOfMeasure,ItemUnitPrice,InventoryBalance,RetailOffer,RetailPrice
from apps.materials_control.models import OutletAssignment
from .test_hospitality_api import operational_context


@pytest.mark.django_db
def test_retail_catalogue_is_gated_scoped_and_preserves_stock(operational_context):
    c=operational_context
    cc,_=c['staff']('Cost Controller','retail-cost',c['a'])
    cashier,emp=c['staff']('Cashier','retail-cashier',c['a'])
    OutletAssignment.objects.create(employee=emp,outlet=c['outlet_a'],is_active=True)
    root='/api/v1/retail-catalogue/'
    assert cc.get(root).status_code==404
    # Unit names/codes are independent of the hotel test fixtures.
    unit=UnitOfMeasure.objects.create(name='Retail demo piece',abbreviation='RDP')
    item=Item.objects.create(category=Category.objects.create(name='Retail test products'),name='Test milk',sku='RET-MILK',unit='piece',base_unit=unit,business_type='resale_revenue',reorder_level=0)
    b=InventoryBalance.objects.create(item=item,store=c['outlet_a'],quantity_in_stock=20,quantity_reserved=2,quantity_quarantined=3,weighted_average_cost=100)
    day=timezone.localdate()
    payload=dict(store=str(c['outlet_a'].pk),item=str(item.pk),unit=str(unit.pk),barcodes=['001234','009999'],price=dict(effective_date=str(day),retail_price='150.00',tax_category='standard',tax_rate='18',evidence='Synthetic client price policy'))
    with override_settings(AXIS_DEPLOYMENT_PROFILE='retail_preview'):
        assert cashier.post(root,payload,format='json').status_code==403
        assert cc.post(root,dict(payload,store=str(c['outlet_b'].pk)),format='json').status_code==404
        res=cc.post(root,payload,format='json')
        assert res.status_code==201,res.data
        assert cc.post(root,payload,format='json').status_code==400
        query={'store':str(c['outlet_a'].pk),'barcode':'001234'}
        result=cashier.get(root,query)
        assert result.status_code==200,result.data
        row=result.data['results'][0]
        assert row['barcodes']==['001234','009999'] or set(row['barcodes'])=={'001234','009999'}
        assert Decimal(row['available_packs'])==15
        assert row['price']['retail_price']=='150.00'
        assert 'estimated_pack_cost' not in row and 'evidence' not in row['price']
        assert row['checkout_enabled'] is False
        assert cashier.get(root,{'store':str(c['outlet_b'].pk)}).status_code==404
        assert cashier.get(root+'articles/',{'q':'milk'}).status_code==403
        revised=dict(payload['price'],effective_date=str(day+timedelta(days=1)),retail_price='175.00')
        assert cc.post(root+res.data['id']+'/prices/',revised,format='json').status_code==201
        assert cashier.get(root,query).data['results'][0]['price']['retail_price']=='150.00'
        assert RetailPrice.objects.count()==2 and RetailOffer.objects.count()==1
    b.refresh_from_db()
    assert b.quantity_in_stock==20 and b.quantity_reserved==2 and b.quantity_quarantined==3
