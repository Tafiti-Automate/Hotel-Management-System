"""Retail preview catalogue only. No stock or payment writes."""
from decimal import Decimal
from datetime import timedelta
from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q, Sum, OuterRef, Subquery
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError, NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.departments.models import Branch
from apps.hospitality.services import assigned_employee
from core.combined_workspace import require_branch_sector, effective_modules
from apps.materials_control.models import OutletAssignment
from apps.audit_logs.services import record_audit
from .models import Item, UnitOfMeasure, StoreLocation, InventoryBalance, InventoryBatch, RetailOffer, RetailBarcode, RetailPrice, RetailOfferPhoto
from .retail_photos import make_thumbnail, MAX_INPUT_CHARS

ZERO=Decimal('0')
MANAGERS=('Cost Controller','Financial Manager','General Manager')


def context(request,write=False):
    if getattr(settings,'AXIS_DEPLOYMENT_PROFILE','hospitality') not in ('retail_preview','combined'):
        raise NotFound('Retail catalogue is not enabled.')
    user=request.user
    if user.is_superuser:raise PermissionDenied('Use an assigned operating account.')
    employee=assigned_employee(user)
    require_branch_sector(employee.branch_id, 'retail')
    if getattr(settings,'AXIS_DEPLOYMENT_PROFILE','')=='combined' and 'retail_catalogue' not in effective_modules(user):
        raise NotFound('Retail catalogue is not enabled for your operating branch.')
    manager=user.groups.filter(name__in=MANAGERS).exists()
    editor=user.groups.filter(name='Cost Controller').exists()
    if write and not editor:raise PermissionDenied('Cost Controller required for retail catalogue configuration.')
    if not manager and not user.groups.filter(name='Cashier').exists():raise PermissionDenied('Retail catalogue role required.')
    stores=StoreLocation.objects.filter(branch_id=employee.branch_id,is_active=True,is_virtual_transit=False)
    if not manager:
        stores=stores.filter(pk__in=OutletAssignment.objects.filter(employee=employee,is_active=True).values('outlet_id'))
    return employee,stores,manager


def output(data,status=200):
    r=Response(data,status=status);r['Cache-Control']='no-store';return r


def store_for(stores,value):
    pk=serializers.UUIDField().run_validation(value)
    row=stores.filter(pk=pk).first()
    if not row:raise NotFound('Retail outlet is not assigned to this account.')
    return row


def items():
    return Item.objects.filter(is_active=True,business_type='resale_revenue',base_unit__isnull=False)


class PriceInput(serializers.Serializer):
    effective_date=serializers.DateField()
    retail_price=serializers.DecimalField(max_digits=15,decimal_places=2,min_value=Decimal('.01'))
    wholesale_price=serializers.DecimalField(max_digits=15,decimal_places=2,min_value=Decimal('.01'),required=False,allow_null=True,default=None)
    wholesale_minimum=serializers.DecimalField(max_digits=12,decimal_places=4,min_value=Decimal('.0001'),required=False,allow_null=True,default=None)
    tax_category=serializers.ChoiceField(choices=('standard','zero','exempt'))
    tax_rate=serializers.DecimalField(max_digits=7,decimal_places=4,min_value=ZERO,max_value=Decimal('100'))
    evidence=serializers.CharField(min_length=12,max_length=500)
    def validate(self,v):
        if v['effective_date']<timezone.localdate():raise serializers.ValidationError('Price cannot be backdated.')
        if (v['tax_category']=='standard')!=(v['tax_rate']>0):raise serializers.ValidationError('Tax rate must match the explicit tax category.')
        w,m=v['wholesale_price'],v['wholesale_minimum']
        if (w is None)!=(m is None) or (w is not None and w>v['retail_price']):raise serializers.ValidationError('Provide valid wholesale price and minimum together.')
        return v


class OfferInput(serializers.Serializer):
    store=serializers.UUIDField()
    item=serializers.UUIDField()
    unit=serializers.UUIDField()
    weighted=serializers.BooleanField(default=False)
    barcodes=serializers.ListField(child=serializers.RegexField(r'^[!-~]{1,100}$',max_length=100),min_length=1,max_length=20)
    price=PriceInput()
    def validate_barcodes(self,v):
        if len(set(v))!=len(v):raise serializers.ValidationError('Duplicate barcode.')
        return v


def price_data(p,manager):
    if not p:return None
    row=dict(id=str(p.pk),effective_date=p.effective_date,retail_price=str(p.retail_price),
        wholesale_price=str(p.wholesale_price) if p.wholesale_price is not None else None,
        wholesale_minimum=str(p.wholesale_minimum) if p.wholesale_minimum is not None else None,
        tax_category=p.tax_category,tax_rate=str(p.tax_rate))
    if manager:row['evidence']=p.evidence
    return row


def catalogue_rows(offers,store,manager):
    today=timezone.localdate()
    ids={o.item_id for o in offers}
    balances={b.item_id:b for b in InventoryBalance.objects.filter(store=store,item_id__in=ids)}
    from .retail_fefo import batch_groups,available_for,tracked,enabled
    groups=batch_groups(store.pk,ids)
    prices={p.offer_id:p for p in RetailPrice.objects.filter(pk__in=[o.current_price_id for o in offers if o.current_price_id])}
    upcoming={p.pk:p for p in RetailPrice.objects.filter(pk__in=[o.next_price_id for o in offers if manager and getattr(o,'next_price_id',None)])}
    rows=[]
    for o in offers:
        b=balances.get(o.item_id)
        batches=groups[o.item_id]
        needs_fefo=tracked(o.item,batches)
        available=available_for(o.item,b,batches,today)
        try:factor=o.item.conversion_factor_for_unit(o.unit)
        except DjangoValidationError:factor=None
        conversion_ok=factor==o.conversion_factor and o.item.base_unit_id is not None
        p=prices.get(o.pk)
        photo=getattr(o,'photo',None)
        row=dict(photo_thumbnail=photo.thumbnail if photo else None,id=str(o.pk),item_id=str(o.item_id),sku=o.item.sku,name=o.item.name,brand=o.item.brand,
                 unit=str(o.unit),factor=str(o.conversion_factor),weighted=o.weighted,barcodes=[x.code for x in o.barcodes.all()],
                 stock_base=str(available),available_packs=str((available/o.conversion_factor).quantize(Decimal('.0001'),rounding='ROUND_DOWN')),
                 active=o.is_active,conversion_ok=conversion_ok,requires_fefo=needs_fefo,fefo_enabled=enabled(),price=price_data(p,manager),
                 checkout_enabled=False)
        if manager:
            row['next_price']=price_data(upcoming.get(getattr(o,'next_price_id',None)),True)
            cost=b.weighted_average_cost*o.conversion_factor if b and b.quantity_in_stock>0 else None
            row['estimated_pack_cost']=str(cost.quantize(Decimal('.01'))) if cost is not None else None
        rows.append(row)
    return rows


class RetailCatalogue(APIView):
    permission_classes=[IsAuthenticated]
    def get(self,request):
        _,stores,manager=context(request)
        value=request.query_params.get('store')
        options=[dict(id=str(s.pk),name=s.name) for s in stores.order_by('name')]
        if not value:return output({'stores':options,'results':[],'count':0,'manager':manager})
        store=store_for(stores,value)
        q=request.query_params.get('q','').strip()[:100]
        exact=request.query_params.get('barcode','').strip()[:100]
        offset=serializers.IntegerField(min_value=0,max_value=1000000).run_validation(request.query_params.get('offset',0))
        qs=RetailOffer.objects.filter(store=store,item__is_active=True,item__business_type='resale_revenue').select_related('item','unit','photo').prefetch_related('barcodes')
        if not manager:qs=qs.filter(is_active=True)
        if exact:qs=qs.filter(barcodes__store=store,barcodes__code=exact)
        elif q:qs=qs.filter(Q(item__name__icontains=q)|Q(item__sku__icontains=q)|Q(barcodes__code__icontains=q)).distinct()
        qs=qs.annotate(current_price_id=Subquery(RetailPrice.objects.filter(offer_id=OuterRef('pk'),effective_date__lte=timezone.localdate()).order_by('-effective_date','-created_at','-pk').values('pk')[:1]),next_price_id=Subquery(RetailPrice.objects.filter(offer_id=OuterRef('pk'),effective_date__gt=timezone.localdate()).order_by('effective_date','-created_at','-pk').values('pk')[:1])).order_by('item__name','unit_id','pk')
        count=qs.count()
        return output({'stores':options,'results':catalogue_rows(list(qs[offset:offset+50]),store,manager),'count':count,'manager':manager})

    @transaction.atomic
    def post(self,request):
        employee,stores,_=context(request,write=True)
        s=OfferInput(data=request.data);s.is_valid(raise_exception=True);v=s.validated_data
        Branch.objects.select_for_update().get(pk=employee.branch_id)
        store=store_for(stores,str(v['store']))
        item=items().filter(pk=v['item']).first()
        unit=UnitOfMeasure.objects.filter(pk=v['unit']).first()
        if not item or not unit:raise ValidationError('Choose an active resale article with a configured base unit and valid selling unit.')
        try:factor=item.conversion_factor_for_unit(unit)
        except DjangoValidationError as e:raise ValidationError(e.messages)
        if factor<=0:raise ValidationError('Invalid conversion.')
        if RetailOffer.objects.filter(store=store,item=item,unit=unit).exists():raise ValidationError('An offer already exists for this article and unit.')
        if RetailBarcode.objects.filter(store=store,code__in=v['barcodes']).exists():raise ValidationError('Barcode already assigned in this outlet.')
        offer=RetailOffer.objects.create(store=store,item=item,unit=unit,conversion_factor=factor,weighted=v['weighted'],created_by=request.user)
        RetailBarcode.objects.bulk_create([RetailBarcode(store=store,offer=offer,code=c) for c in v['barcodes']])
        RetailPrice.objects.create(offer=offer,created_by=request.user,**v['price'])
        record_audit(action='retail_offer_created',entity_type='inventory.RetailOffer',entity_id=str(offer.pk),actor=request.user,metadata={'store':str(store.pk)})
        return output({'id':str(offer.pk)},201)


class BarcodeAliasesInput(serializers.Serializer):
    barcodes=serializers.ListField(child=serializers.RegexField(r'^[!-~]{1,100}$',max_length=100),min_length=1,max_length=20)
    def validate_barcodes(self,v):
        if len(set(v))!=len(v):raise serializers.ValidationError('Duplicate barcode in request.')
        return v


class RetailBarcodeAliases(APIView):
    """Add exact physical package codes to an existing offer without changing stock or price."""
    permission_classes=[IsAuthenticated]
    @transaction.atomic
    def post(self,request,offer_id):
        employee,stores,_=context(request,write=True)
        s=BarcodeAliasesInput(data=request.data);s.is_valid(raise_exception=True)
        Branch.objects.select_for_update().get(pk=employee.branch_id)
        offer=RetailOffer.objects.filter(pk=offer_id,store__in=stores,is_active=True,item__is_active=True,item__business_type='resale_revenue',unit__is_active=True).first()
        if not offer:raise NotFound('Active retail offer not found.')
        codes=s.validated_data['barcodes']
        matches=dict(RetailBarcode.objects.filter(store_id=offer.store_id,code__in=codes).values_list('code','offer_id'))
        if any(owner!=offer.pk for owner in matches.values()):
            raise ValidationError('A barcode is already assigned to another selling unit in this outlet. Check the package and product.')
        new=[code for code in codes if code not in matches]
        if offer.barcodes.count()+len(new)>20:raise ValidationError('A selling unit can have at most 20 barcodes.')
        if new:
            RetailBarcode.objects.bulk_create([RetailBarcode(store_id=offer.store_id,offer=offer,code=code) for code in new])
            record_audit(action='retail_barcodes_added',entity_type='inventory.RetailOffer',entity_id=str(offer.pk),actor=request.user,
                metadata={'store':str(offer.store_id),'barcodes':new})
        return output({'id':str(offer.pk),'added':new,'barcodes':list(offer.barcodes.order_by('code').values_list('code',flat=True))},201 if new else 200)


class RetailProductPhotoInput(serializers.Serializer):
    image=serializers.CharField(allow_null=True,max_length=MAX_INPUT_CHARS)


class RetailProductPhoto(APIView):
    permission_classes=[IsAuthenticated]
    @transaction.atomic
    def post(self,request,offer_id):
        employee,stores,_=context(request,write=True)
        serializer=RetailProductPhotoInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        Branch.objects.select_for_update().get(pk=employee.branch_id)
        offer=RetailOffer.objects.filter(pk=offer_id,store__in=stores,is_active=True,item__is_active=True,item__business_type='resale_revenue',unit__is_active=True).first()
        if not offer:raise NotFound('Active retail offer not found.')
        raw=serializer.validated_data['image']
        thumbnail=make_thumbnail(raw) if raw is not None else None
        previous=RetailOfferPhoto.objects.filter(offer=offer).first()
        if (previous.thumbnail if previous else None)!=thumbnail:
            if thumbnail:
                RetailOfferPhoto.objects.update_or_create(offer=offer,defaults={'thumbnail':thumbnail,'updated_by':request.user})
            elif previous:
                previous.delete()
            record_audit(action='retail_product_photo_updated' if thumbnail else 'retail_product_photo_removed',
                entity_type='inventory.RetailOffer',entity_id=str(offer.pk),actor=request.user,
                metadata={'store':str(offer.store_id),'item':str(offer.item_id)})
        return output({'id':str(offer.pk),'photo_thumbnail':thumbnail})


class PromotionInput(serializers.Serializer):
    effective_date=serializers.DateField()
    promotion_end=serializers.DateField()
    retail_price=serializers.DecimalField(max_digits=15,decimal_places=2,min_value=Decimal('.01'))
    evidence=serializers.CharField(min_length=12,max_length=500)
    def validate(self,v):
        today=timezone.localdate()
        start,end=v['effective_date'],v['promotion_end']
        if start<today or start>today+timedelta(days=365) or not 1<=(end-start).days<=90:
            raise serializers.ValidationError('Choose a start within one year and 1–90 promotional days; the end date restores the regular price.')
        return v


class RetailPriceRevisions(APIView):
    permission_classes=[IsAuthenticated]
    @transaction.atomic
    def post(self,request,offer_id):
        employee,stores,_=context(request,write=True)
        promotional='promotion_end' in request.data
        s=(PromotionInput if promotional else PriceInput)(data=request.data);s.is_valid(raise_exception=True)
        Branch.objects.select_for_update().get(pk=employee.branch_id)
        offer=RetailOffer.objects.filter(pk=offer_id,store__in=stores,is_active=True).first()
        if not offer:raise NotFound('Active retail offer not found.')
        v=s.validated_data
        today=timezone.localdate()
        future=offer.prices.filter(effective_date__gt=today).order_by('-effective_date','-created_at','-pk').first()
        if promotional:
            # Promotions are two immutable price revisions. Reject an existing
            # future schedule, including an outstanding restoration; there is
            # no silent cancellation or overlapping promotion.
            if future:raise ValidationError('This offer already has a future price schedule. Complete that schedule before creating a promotion.')
            regular=offer.prices.filter(effective_date__lte=today).order_by('-effective_date','-created_at','-pk').first()
            if not regular or v['retail_price']>=regular.retail_price:
                raise ValidationError('An effective regular price and a lower promotional retail price are required.')
            wholesale=min(regular.wholesale_price,v['retail_price']) if regular.wholesale_price is not None else None
            common=dict(offer=offer,created_by=request.user,tax_category=regular.tax_category,tax_rate=regular.tax_rate,wholesale_minimum=regular.wholesale_minimum)
            p=RetailPrice.objects.create(**common,effective_date=v['effective_date'],retail_price=v['retail_price'],wholesale_price=wholesale,evidence=v['evidence'])
            restore=RetailPrice.objects.create(**common,effective_date=v['promotion_end'],retail_price=regular.retail_price,wholesale_price=regular.wholesale_price,
                evidence='Scheduled restoration of regular price after promotion '+str(p.pk)+'; baseline '+str(regular.pk))
            record_audit(action='retail_promotion_scheduled',entity_type='inventory.RetailPrice',entity_id=str(p.pk),actor=request.user,
                metadata={'offer':str(offer.pk),'baseline':str(regular.pk),'restore_id':str(restore.pk),'start':str(p.effective_date),'end_exclusive':str(restore.effective_date)})
            return output(dict(price_data(p,True),restoration=price_data(restore,True)),201)
        # Append beyond any future schedule. Inserting on or before a scheduled
        # restoration could silently override the approved promotion/regular price.
        if future and v['effective_date']<=future.effective_date:
            raise ValidationError('A future price schedule already exists. New revisions must follow its last date.')
        p=RetailPrice.objects.create(offer=offer,created_by=request.user,**v)
        record_audit(action='retail_price_revision',entity_type='inventory.RetailPrice',entity_id=str(p.pk),actor=request.user,metadata={'offer':str(offer.pk)})
        return output(price_data(p,True),201)


class RetailArticleOptions(APIView):
    permission_classes=[IsAuthenticated]
    def get(self,request):
        _,_,manager=context(request)
        if not manager:raise PermissionDenied('Catalogue configuration role required.')
        q=request.query_params.get('q','').strip()[:100]
        if len(q)<2:return output({'results':[]})
        rows=[]
        for item in items().filter(Q(name__icontains=q)|Q(sku__icontains=q)|Q(barcode=q)).select_related('base_unit').prefetch_related('unit_prices__unit').order_by('name','pk')[:30]:
            units=[dict(id=str(item.base_unit_id),name=str(item.base_unit),factor='1.0000')]
            units.extend(dict(id=str(u.unit_id),name=str(u.unit),factor=str(u.conversion_factor)) for u in item.unit_prices.all() if u.is_active and u.unit_id!=item.base_unit_id)
            rows.append(dict(id=str(item.pk),name=item.name,sku=item.sku,barcode=item.barcode,units=units))
        return output({'results':rows})
