import csv
import io
import pytest
from django.test import override_settings
from django.utils import timezone
from apps.inventory.models import Category,UnitOfMeasure,Item,RetailOffer,InventoryBalance
from apps.inventory.retail_import import HEADERS
from .test_hospitality_api import operational_context


@pytest.mark.django_db
def test_create_only_retail_import_preview_and_atomic_apply(operational_context):
    c=operational_context
    cc,_=c['staff']('Cost Controller','import-retail-cc',c['a'])
    parent=Category.objects.create(name='Retail import group',code='RIM')
    child=Category.objects.create(name='Retail import subgroup',code='RIMS',parent=parent)
    unit=UnitOfMeasure.objects.create(name='Import piece',abbreviation='IMP')
    buffer=io.StringIO()
    writer=csv.writer(buffer)
    writer.writerow(HEADERS)
    writer.writerow(['IMP-001','Import product',child.code,unit.name,unit.name,'000123;000456','false','false','false','100','','','exempt','0',str(timezone.localdate()),'Synthetic import evidence'])
    payload={'store':str(c['outlet_a'].pk),'csv_text':buffer.getvalue()}
    root='/api/v1/retail-catalogue/import/'
    with override_settings(AXIS_DEPLOYMENT_PROFILE='retail_preview'):
        preview=cc.post(root,payload,format='json')
        assert preview.status_code==200,preview.data
        assert preview.data['valid']==1 and not Item.objects.filter(sku='IMP-001').exists()
        assert cc.post(root,dict(payload,preview_digest='0'*64),format='json').status_code==400
        done=cc.post(root,dict(payload,preview_digest=preview.data['preview_digest']),format='json')
        assert done.status_code==201,done.data
        assert done.data['created']==1
        offer=RetailOffer.objects.get(item__sku='IMP-001')
        assert set(offer.barcodes.values_list('code',flat=True))=={'000123','000456'}
        assert not InventoryBalance.objects.filter(item=offer.item).exists()
        assert cc.post(root,dict(payload,preview_digest=preview.data['preview_digest']),format='json').status_code==400
