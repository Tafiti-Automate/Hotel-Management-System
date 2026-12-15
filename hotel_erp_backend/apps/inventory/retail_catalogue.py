"""Retail preview catalogue only. No stock or payment writes."""
from decimal import Decimal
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
from apps.materials_control.models import OutletAssignment
from apps.audit_logs.services import record_audit
from .models import Item, UnitOfMeasure, StoreLocation, InventoryBalance, InventoryBatch, RetailOffer, RetailBarcode, RetailPrice

ZERO=Decimal('0')
MANAGERS=('Cost Controller','Financial Manager','General Manager')


def context(request,write=False):
    if getattr(settings,'AXIS_DEPLOYMENT_PROFILE','hospitality')!='retail_preview':
        raise NotFound('Retail catalogue is not enabled.')
    user=request.user
    if user.is_superuser:raise PermissionDenied('Use an assigned operating account.')
    employee=assigned_employee(user)
    manager=user.groups.filter(name__in=MANAGERS).exists()
    editor=user.groups.filter(name='Cost Controller').exists()
    if write and not editor:raise PermissionDenied('Cost Controller required for retail price configuration.')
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
    batch_rows=InventoryBatch.objects.filter(store=store,item_id__in=ids,remaining_quantity__gt=0)
    tracked=set(batch_rows.filter(Q(expiry_date__isnull=False)|~Q(batch_number='')).values_list('item_id',flat=True))
    valid={r['item_id']:r['total'] for r in batch_rows.filter(Q(expiry_date__gte=today)|Q(expiry_date__isnull=True)).values('item_id').annotate(total=Sum('remaining_quantity'))}
    prices={p.offer_id:p for p in RetailPrice.objects.filter(pk__in=[o.current_price_id for o in offers if o.current_price_id])}
    rows=[]
    for o in offers:
        b=balances.get(o.item_id)
        available=b.available_quantity if b else ZERO
        needs_fefo=o.item.batch_tracking or o.item.expiry_tracking or o.item_id in tracked
        if needs_fefo:
            # Conservative estimate; no expiry-aware stock may be sold yet.
            batch_available=valid.get(o.item_id,ZERO)
            if o.item.expiry_tracking:
                batch_available=batch_rows.filter(item_id=o.item_id,expiry_date__gte=today).aggregate(total=Sum('remaining_quantity'))['total'] or ZERO
            available=min(available,max(ZERO,batch_available-(b.quantity_reserved+b.quantity_quarantined if b else ZERO)))
        try:factor=o.item.conversion_factor_for_unit(o.unit)
        except DjangoValidationError:factor=None
        conversion_ok=factor==o.conversion_factor and o.item.base_unit_id is not None
        p=prices.get(o.pk)
        row=dict(id=str(o.pk),item_id=str(o.item_id),sku=o.item.sku,name=o.item.name,brand=o.item.brand,
                 unit=str(o.unit),factor=str(o.conversion_factor),weighted=o.weighted,barcodes=[x.code for x in o.barcodes.all()],
                 stock_base=str(available),available_packs=str((available/o.conversion_factor).quantize(Decimal('.0001'),rounding='ROUND_DOWN')),
                 active=o.is_active,conversion_ok=conversion_ok,requires_fefo=needs_fefo,price=price_data(p,manager),
                 checkout_enabled=False)
        if manager:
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
        qs=RetailOffer.objects.filter(store=store,item__is_active=True,item__business_type='resale_revenue').select_related('item','unit').prefetch_related('barcodes')
        if not manager:qs=qs.filter(is_active=True)
        if exact:qs=qs.filter(barcodes__store=store,barcodes__code=exact)
        elif q:qs=qs.filter(Q(item__name__icontains=q)|Q(item__sku__icontains=q)|Q(barcodes__code__icontains=q)).distinct()
        qs=qs.annotate(current_price_id=Subquery(RetailPrice.objects.filter(offer_id=OuterRef('pk'),effective_date__lte=timezone.localdate()).order_by('-effective_date','-created_at','-pk').values('pk')[:1])).order_by('item__name','unit_id','pk')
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


class RetailPriceRevisions(APIView):
    permission_classes=[IsAuthenticated]
    @transaction.atomic
    def post(self,request,offer_id):
        employee,stores,_=context(request,write=True)
        s=PriceInput(data=request.data);s.is_valid(raise_exception=True)
        Branch.objects.select_for_update().get(pk=employee.branch_id)
        offer=RetailOffer.objects.filter(pk=offer_id,store__in=stores).first()
        if not offer:raise NotFound('Retail offer not found.')
        p=RetailPrice.objects.create(offer=offer,created_by=request.user,**s.validated_data)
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
