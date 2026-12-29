from datetime import timedelta
from decimal import Decimal
import pytest
from django.test import override_settings
from django.utils import timezone
from apps.inventory.models import Category,Item,UnitOfMeasure,ItemUnitPrice,InventoryBalance,RetailOffer,RetailPrice,RetailOfferPhoto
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
        aliases=root+res.data['id']+'/barcodes/'
        assert cashier.post(aliases,{'barcodes':['000987654321']},format='json').status_code==403
        assert cc.post(aliases,{'barcodes':['bad code']},format='json').status_code==400
        added=cc.post(aliases,{'barcodes':['000987654321']},format='json')
        assert added.status_code==201,added.data
        assert added.data['added']==['000987654321']
        assert cc.post(aliases,{'barcodes':['000987654321']},format='json').status_code==200
        assert cashier.get(root,dict(query,barcode='000987654321')).data['results'][0]['id']==res.data['id']
        assert cashier.get(root,dict(query,barcode='987654321')).data['count']==0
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
        second_item=Item.objects.create(category=item.category,name='Second retail item',sku='RET-OTHER',unit='piece',base_unit=unit,business_type='resale_revenue',reorder_level=0)
        second=cc.post(root,dict(payload,item=str(second_item.pk),barcodes=['002345']),format='json')
        assert second.status_code==201,second.data
        assert cc.post(root+second.data['id']+'/barcodes/',{'barcodes':['000987654321','000001']},format='json').status_code==400
        assert cashier.get(root,dict(query,barcode='000001')).data['count']==0
        other_cc,_=c['staff']('Cost Controller','retail-other-cost',c['b'])
        assert other_cc.post(aliases,{'barcodes':['001111']},format='json').status_code==404

        # Thumbnail storage is scoped to the selling unit and cannot change price or stock.
        from base64 import b64encode, b64decode
        from io import BytesIO
        from PIL import Image
        image=BytesIO()
        Image.new('RGBA',(800,400),(230,180,40,128)).save(image,format='PNG')
        raw='data:image/png;base64,'+b64encode(image.getvalue()).decode('ascii')
        photo_url=root+res.data['id']+'/photo/'
        assert row['photo_thumbnail'] is None
        assert cashier.post(photo_url,{'image':raw},format='json').status_code==403
        assert other_cc.post(photo_url,{'image':raw},format='json').status_code==404
        assert cc.post(photo_url,{'image':'https://other.example/product.jpg'},format='json').status_code==400
        assert cc.post(photo_url,{'image':'data:image/svg+xml;base64,PHN2Zz4='},format='json').status_code==400
        assert cc.post(photo_url,{'image':'data:image/jpeg;base64,AAAA'},format='json').status_code==400
        upload=cc.post(photo_url,{'image':raw},format='json')
        assert upload.status_code==200,upload.data
        thumbnail=upload.data['photo_thumbnail']
        assert thumbnail.startswith('data:image/jpeg;base64,')
        with Image.open(BytesIO(b64decode(thumbnail.split(',')[1]))) as decoded:
            assert decoded.format=='JPEG' and decoded.size==(320,160) and decoded.mode=='RGB'
        assert len(thumbnail)<33000
        assert RetailOfferPhoto.objects.filter(offer_id=res.data['id']).count()==1
        new_row=cashier.get(root,query).data['results'][0]
        assert new_row['photo_thumbnail']==thumbnail
        assert new_row['price']['retail_price']=='150.00' and Decimal(new_row['available_packs'])==15
        assert cashier.get(root,dict(query,barcode='002345')).data['results'][0]['photo_thumbnail'] is None
        assert cc.post(photo_url,{'image':None},format='json').status_code==200
        assert not RetailOfferPhoto.objects.filter(offer_id=res.data['id']).exists()
        assert cashier.get(root,query).data['results'][0]['photo_thumbnail'] is None
    b.refresh_from_db()
    assert b.quantity_in_stock==20 and b.quantity_reserved==2 and b.quantity_quarantined==3


@pytest.mark.django_db
def test_promotion_server_price_restore_and_schedule_protection(operational_context):
    from unittest.mock import patch
    c=operational_context
    cc,_=c['staff']('Cost Controller','promotion-cost',c['a'])
    cashier,emp=c['staff']('Cashier','promotion-cashier',c['a'])
    OutletAssignment.objects.create(employee=emp,outlet=c['outlet_a'],is_active=True)
    unit=UnitOfMeasure.objects.create(name='Promotion piece',abbreviation='PMP')
    item=Item.objects.create(category=Category.objects.create(name='Promotion products'),name='Promoted product',sku='PROMO-001',unit='piece',base_unit=unit,business_type='resale_revenue',reorder_level=0)
    InventoryBalance.objects.create(item=item,store=c['outlet_a'],quantity_in_stock=20,weighted_average_cost=50)
    day=timezone.localdate();start=day+timedelta(days=1);end=day+timedelta(days=4)
    root='/api/v1/retail-catalogue/'
    price=dict(effective_date=str(day),retail_price='150.00',wholesale_price='130.00',wholesale_minimum='2',tax_category='standard',tax_rate='18',evidence='Synthetic regular price policy')
    payload=dict(store=str(c['outlet_a'].pk),item=str(item.pk),unit=str(unit.pk),barcodes=['000771'],price=price)
    with override_settings(AXIS_DEPLOYMENT_PROFILE='retail_preview'):
        response=cc.post(root,payload,format='json')
        assert response.status_code==201,response.data
        offer=response.data['id'];url=root+offer+'/prices/'
        order={'store':payload['store'],'lines':[{'offer':offer,'quantity':'2'}]}
        quote='/api/v1/retail-checkout/quote/'
        before=cashier.post(quote,order,format='json')
        assert before.status_code==200 and Decimal(before.data['gross'])==260
        promo=dict(effective_date=str(start),promotion_end=str(end),retail_price='118.00',evidence='Approved temporary campaign')
        assert cashier.post(url,promo,format='json').status_code==403
        assert cc.post(url,dict(promo,retail_price='200'),format='json').status_code==400
        scheduled=cc.post(url,promo,format='json')
        assert scheduled.status_code==201,scheduled.data
        assert Decimal(scheduled.data['restoration']['retail_price'])==150
        assert cc.post(url,promo,format='json').status_code==400
        assert cc.post(url,dict(price,effective_date=str(start+timedelta(days=1))),format='json').status_code==400
        manager=cc.get(root,{'store':payload['store'],'barcode':'000771'})
        assert manager.data['results'][0]['next_price']['effective_date']==start
        assert 'next_price' not in cashier.get(root,{'store':payload['store']}).data['results'][0]
        with patch('django.utils.timezone.localdate',return_value=start):
            active=cashier.post(quote,order,format='json')
            assert active.status_code==200,active.data
            assert Decimal(active.data['gross'])==236 and Decimal(active.data['tax'])==36
            assert active.data['fingerprint']!=before.data['fingerprint']
        with patch('django.utils.timezone.localdate',return_value=end):
            restored=cashier.post(quote,order,format='json')
            assert restored.status_code==200,restored.data
            assert Decimal(restored.data['gross'])==260
        assert RetailPrice.objects.filter(offer_id=offer).count()==3


@pytest.mark.django_db
def test_internal_barcode_and_label_batch_permissions_and_checkout_lookup(operational_context):
    from apps.inventory.models import RetailBarcode
    from apps.inventory.retail_barcode_codes import label_geometry
    c = operational_context
    cc, _ = c['staff']('Cost Controller', 'label-cost', c['a'])
    other, _ = c['staff']('Cost Controller', 'label-other', c['b'])
    cashier, emp = c['staff']('Cashier', 'label-cashier', c['a'])
    manager, _ = c['staff']('General Manager', 'label-manager', c['a'])
    OutletAssignment.objects.create(employee=emp, outlet=c['outlet_a'], is_active=True)
    unit = UnitOfMeasure.objects.create(name='Label piece', abbreviation='LBP')
    category = Category.objects.create(name='Label products')
    store = str(c['outlet_a'].pk)
    root = '/api/v1/retail-catalogue/'
    generate = root + 'internal-barcodes/'
    preview = root + 'labels/preview/'
    payload = dict(store=store, unit=str(unit.pk), price=dict(
        effective_date=str(timezone.localdate()), retail_price='150.00', tax_category='standard',
        tax_rate='18', evidence='Approved label testing price'))
    with override_settings(AXIS_DEPLOYMENT_PROFILE='retail_preview'):
        offers = []
        for n in range(2):
            item = Item.objects.create(category=category, name=f'Label product {n}', sku=f'LABEL-{n}',
                unit='piece', base_unit=unit, business_type='resale_revenue', reorder_level=0)
            InventoryBalance.objects.create(item=item, store=c['outlet_a'], quantity_in_stock=20, weighted_average_cost=100)
            response = cc.post(root, dict(payload, item=str(item.pk), barcodes=[f'00012345678{n}']), format='json')
            assert response.status_code == 201, response.data
            offers.append(response.data['id'])
        request = dict(store=store, offer_ids=offers)
        assert cashier.post(generate, request, format='json').status_code == 403
        assert manager.post(generate, request, format='json').status_code == 403
        assert other.post(generate, request, format='json').status_code == 404
        assert cc.post(generate, dict(request, offer_ids=[offers[0], offers[0]]), format='json').status_code == 400
        assert cc.post(root + offers[0] + '/barcodes/', {'barcodes':['AX-1234567890']}, format='json').status_code == 400
        allocated = cc.post(generate, request, format='json')
        assert allocated.status_code == 200, allocated.data
        codes = {row['offer']:row['code'] for row in allocated.data['results']}
        assert len(set(codes.values())) == 2 and all(code.startswith('AX-') for code in codes.values())
        assert cc.post(generate, request, format='json').data == allocated.data
        assert RetailBarcode.objects.filter(kind='internal').count() == 2
        raw = cashier.get(root, {'store':store, 'barcode':codes[offers[0]]})
        assert raw.status_code == 200 and raw.data['results'][0]['id'] == offers[0]
        assert {'code':codes[offers[0]], 'kind':'internal'} in raw.data['results'][0]['barcode_details']
        assert raw.data['results'][0]['price']['retail_price'] == '150.00'
        assert Decimal(raw.data['results'][0]['available_packs']) == 20
        rows = [{'offer':offers[0], 'code':'000123456780', 'quantity':2},
                {'offer':offers[1], 'code':codes[offers[1]], 'quantity':3}]
        batch = dict(store=store, label_size='50x30', include_price=True, labels=rows)
        assert cashier.post(preview, batch, format='json').status_code == 403
        assert other.post(preview, batch, format='json').status_code == 404
        assert cc.post(preview, dict(batch, labels=[dict(rows[0], code=codes[offers[1]])]), format='json').status_code == 404
        assert cc.post(preview, dict(batch, labels=[dict(rows[0], quantity=200), rows[1]]), format='json').status_code == 400
        assert cc.post(preview, dict(batch, labels=[rows[0], rows[0]]), format='json').status_code == 400
        labels = cc.post(preview, batch, format='json')
        assert labels.status_code == 200, labels.data
        assert labels.data['total'] == 5 and labels.data['width_mm'] == 50
        for row, line in zip(labels.data['labels'], rows):
            assert row['code'] == line['code'] and row['price'] == '150.00'
            assert row['bars'][0]['x'] == 10
            assert row['modules'] - row['bars'][-1]['x'] - row['bars'][-1]['width'] == 10
            assert row['width_mm'] <= 46
        assert cc.post(preview, dict(batch, include_price=False), format='json').data['labels'][0]['price'] is None
        assert RetailPrice.objects.count() == 2 and RetailBarcode.objects.count() == 4
        assert not InventoryBalance.objects.filter(item__sku__startswith='LABEL-').exclude(quantity_in_stock=20).exists()


def test_code128_encoder_with_exact_leading_zeros_and_physical_width():
    from apps.inventory.retail_barcode_codes import label_geometry
    a = label_geometry('000123456780', 50)
    b = label_geometry('000123456781', 50)
    assert a['bars'] != b['bars']
    # Known Code 128 B start symbol (211214); a 10-module quiet zone precedes it.
    c = label_geometry('ABC', 50)
    assert c['bars'][:3] == [{'x':10,'width':2},{'x':13,'width':1},{'x':16,'width':1}]
    with pytest.raises(ValueError):
        label_geometry('A'*100, 50)
    with pytest.raises(ValueError):
        label_geometry('invalid barcode', 80)


@pytest.mark.django_db
def test_whole_packs_and_weighed_stock_keep_distinct_availability(operational_context):
    c=operational_context
    cc,_=c["staff"]("Cost Controller","selling-unit-cc",c["a"])
    cashier,emp=c["staff"]("Cashier","selling-unit-cashier",c["a"])
    OutletAssignment.objects.create(employee=emp,outlet=c["outlet_a"],is_active=True)
    piece=UnitOfMeasure.objects.create(name="Selling unit piece",abbreviation="SUPC")
    pack=UnitOfMeasure.objects.create(name="Six-pack",abbreviation="SU6")
    kg=UnitOfMeasure.objects.create(name="Selling unit kilogram",abbreviation="SUKG")
    category=Category.objects.create(name="Selling unit products")
    def article(name,sku,unit,stock):
        item=Item.objects.create(category=category,name=name,sku=sku,unit=unit.abbreviation,
            base_unit=unit,business_type="resale_revenue",reorder_level=0)
        InventoryBalance.objects.create(item=item,store=c["outlet_a"],
            quantity_in_stock=Decimal(stock),weighted_average_cost=100)
        return item
    pieces=article("Loose products","SU-PIECES",piece,"3")
    weighed=article("Weighed produce","SU-WEIGHED",kg,"0.375")
    ItemUnitPrice.objects.create(item=pieces,unit=pack,conversion_factor=6)
    root="/api/v1/retail-catalogue/"
    store=str(c["outlet_a"].pk)
    price=dict(effective_date=str(timezone.localdate()),retail_price="100.00",tax_category="standard",tax_rate="18",evidence="Synthetic price")
    with override_settings(AXIS_DEPLOYMENT_PROFILE="retail_preview"):
        for item,unit,weighted,barcode,expected in [
            (pieces,piece,False,"000611","3"),
            (pieces,pack,False,"000612","0"),
            (weighed,kg,True,"000613","0.375"),
        ]:
            res=cc.post(root,dict(store=store,item=str(item.pk),unit=str(unit.pk),weighted=weighted,
                barcodes=[barcode],price=price),format="json")
            assert res.status_code==201,res.data
            result=cashier.get(root,{"store":store,"barcode":barcode})
            assert result.status_code==200,result.data
            row=result.data["results"][0]
            assert Decimal(row["available_packs"])==Decimal(expected)
            assert row["weighted"]==weighted
            if weighted:
                quoted=cashier.post("/api/v1/retail-checkout/quote/",{
                    "store":store,"lines":[{"offer":row["id"],"quantity":"0.375"}]
                },format="json")
                assert quoted.status_code==200,quoted.data
                assert Decimal(quoted.data["lines"][0]["base_quantity"])==Decimal("0.375")
