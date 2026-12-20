"""Bounded create-only retail catalogue migration. Stock opening is separate."""
import csv
import hashlib
import io
import json
from django.db import IntegrityError,transaction
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from apps.departments.models import Branch
from apps.audit_logs.services import record_audit
from .models import Category,Item,UnitOfMeasure,RetailOffer,RetailBarcode,RetailPrice
from .serializers import ItemSerializer
from .retail_catalogue import context,output,store_for,PriceInput,OfferInput

from .retail_workbook import HEADERS,MAX_ROWS,workbook_to_csv


class ImportInput(serializers.Serializer):
    store=serializers.UUIDField()
    csv_text=serializers.CharField(max_length=1000000,trim_whitespace=False,required=False)
    xlsx_base64=serializers.CharField(max_length=1333336,trim_whitespace=False,required=False)
    preview_digest=serializers.RegexField(r'^[0-9a-f]{64}$',required=False)

    def validate(self,attrs):
        if ('csv_text' in attrs)==('xlsx_base64' in attrs):
            raise serializers.ValidationError('Provide exactly one CSV or XLSX catalogue.')
        if 'xlsx_base64' in attrs:
            try:attrs['csv_text']=workbook_to_csv(attrs.pop('xlsx_base64'))
            except ValueError as exc:raise serializers.ValidationError(str(exc)) from exc
        return attrs


def boolean(v):
    return serializers.BooleanField().run_validation(v)


def parse(text):
    try:
        reader=csv.DictReader(io.StringIO(text.lstrip('\ufeff'),newline=''),strict=True)
        if tuple(reader.fieldnames or ())!=HEADERS:raise ValidationError('CSV headers must exactly match the provided template.')
        rows=[]
        for raw in reader:
            if len(rows)>=MAX_ROWS:raise ValidationError('Import at most 500 rows per batch.')
            if None in raw or any(v is None for v in raw.values()):raise ValidationError('Invalid CSV column count.')
            rows.append({k:v.strip() for k,v in raw.items()})
        if not rows:raise ValidationError('No product rows.')
        return rows
    except csv.Error as exc:raise ValidationError('Malformed CSV: '+str(exc)) from exc


def plan(store,raw_rows):
    result=[];errors=[];seen=set();barcodes=set();new_skus=set()
    for n,raw in enumerate(raw_rows,2):
        try:
            sku=serializers.CharField(max_length=50).run_validation(raw['sku'])
            name=serializers.CharField(max_length=255).run_validation(raw['name'])
            category=Category.objects.filter(code=raw['category_code'],parent__isnull=False,is_active=True).first()
            base=UnitOfMeasure.objects.filter(name=raw['base_unit'],is_active=True).first()
            unit=UnitOfMeasure.objects.filter(name=raw['selling_unit'],is_active=True).first()
            if not category or not base or not unit:raise ValidationError('Use an existing active item-group code and exact active unit names.')
            weighted=boolean(raw['weighted']);batch=boolean(raw['batch_tracking']);expiry=boolean(raw['expiry_tracking'])
            if expiry and not batch:raise ValidationError('Expiry tracking requires batch tracking.')
            codes=OfferInput().fields['barcodes'].run_validation([x.strip() for x in raw['barcodes'].split(';')])
            if len(set(codes))!=len(codes) or any(c in barcodes for c in codes):raise ValidationError('Duplicate barcode in this file.')
            if RetailBarcode.objects.filter(store=store,code__in=codes).exists():raise ValidationError('Barcode already configured in this outlet.')
            price=PriceInput(data={k:(raw[k] or None) if k in ('wholesale_price','wholesale_minimum') else raw[k] for k in ('effective_date','retail_price','wholesale_price','wholesale_minimum','tax_category','tax_rate','evidence')})
            price.is_valid(raise_exception=True)
            item=Item.objects.filter(sku=sku).first()
            create_item=None
            if item:
                if not item.is_active or item.business_type!='resale_revenue' or (item.name,item.category_id,item.base_unit_id,item.batch_tracking,item.expiry_tracking)!=(name,category.pk,base.pk,batch,expiry):
                    raise ValidationError('Existing SKU master differs; update it through controlled article maintenance.')
                factor=item.conversion_factor_for_unit(unit)
                if RetailOffer.objects.filter(store=store,item=item,unit=unit).exists():raise ValidationError('Selling unit already configured; use price revision.')
            else:
                if sku in new_skus:raise ValidationError('Create a new SKU base offer in one batch before importing alternate units.')
                if unit.pk!=base.pk:raise ValidationError('New SKU must first use its base selling unit.')
                ser=ItemSerializer(data=dict(sku=sku,name=name,category=str(category.pk),base_unit=str(base.pk),unit=base.abbreviation,reorder_level='0',business_type='resale_revenue',batch_tracking=batch,expiry_tracking=expiry,vat_applicable=price.validated_data['tax_category']=='standard'),context={'allow_sku_input':True})
                ser.is_valid(raise_exception=True)
                create_item=ser.validated_data
                factor=1
            identity=(sku,str(unit.pk))
            if identity in seen or factor<=0:raise ValidationError('Duplicate selling unit or invalid conversion.')
            seen.add(identity);barcodes.update(codes)
            if create_item is not None:new_skus.add(sku)
            result.append(dict(row=n,sku=sku,name=name,item=item,new=create_item,unit=unit,factor=factor,weighted=weighted,codes=codes,price=price.validated_data))
        except (ValidationError,DjangoValidationError,serializers.ValidationError) as exc:
            errors.append(dict(row=n,error=str(getattr(exc,'detail',exc))[:1000]))
    return result,errors


def fingerprint(store,text,rows):
    # Include DB identity/conversion in the preview, not just the uploaded bytes.
    spec=[(r['sku'],str(r['item'].pk) if r['item'] else None,str(r['unit'].pk),str(r['factor']),r['codes'],r['price']) for r in rows]
    return hashlib.sha256(json.dumps([str(store.pk),text,spec],default=str,sort_keys=True).encode()).hexdigest()


class RetailImport(APIView):
    permission_classes=[IsAuthenticated]
    @transaction.atomic
    def post(self,request):
        emp,stores,_=context(request,write=True)
        s=ImportInput(data=request.data);s.is_valid(raise_exception=True);v=s.validated_data
        Branch.objects.select_for_update().get(pk=emp.branch_id)
        store=store_for(stores,str(v['store']))
        raw=parse(v['csv_text']);rows,errors=plan(store,raw)
        token=fingerprint(store,v['csv_text'],rows)
        result=dict(total=len(raw),valid=len(rows),errors=errors[:100],error_count=len(errors),new_articles=sum(r['new'] is not None for r in rows),preview_digest=token,created=0)
        if 'preview_digest' not in v:return output(result)
        if errors or token!=v['preview_digest']:raise ValidationError('Import preview is invalid or changed. Preview again.')
        try:
            with transaction.atomic():
                for r in rows:
                    item=r['item']
                    if item is None:
                        item=Item.objects.create(created_by=request.user,**r['new'])
                    offer=RetailOffer.objects.create(store=store,item=item,unit=r['unit'],conversion_factor=r['factor'],weighted=r['weighted'],created_by=request.user)
                    RetailBarcode.objects.bulk_create([RetailBarcode(store=store,offer=offer,code=c) for c in r['codes']])
                    RetailPrice.objects.create(offer=offer,created_by=request.user,**r['price'])
                record_audit(action='retail_catalogue_import',entity_type='inventory.StoreLocation',entity_id=str(store.pk),actor=request.user,metadata={'count':len(rows),'digest':token,'new_articles':result['new_articles']})
        except IntegrityError as exc:raise ValidationError('Concurrent catalogue change or duplicate. Nothing imported; preview again.') from exc
        result['created']=len(rows)
        return output(result,201)
