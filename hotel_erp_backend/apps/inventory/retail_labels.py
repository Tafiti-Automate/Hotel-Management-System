"""Branch-scoped internal barcode allocation and print previews."""
import secrets
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from apps.departments.models import Branch
from apps.audit_logs.services import record_audit
from .models import RetailOffer, RetailBarcode
from .retail_catalogue import context, output, store_for
from .retail_barcode_codes import FORMATS, MAX_LABELS, label_geometry


def active_offers(store):
    return RetailOffer.objects.filter(store=store, is_active=True, item__is_active=True,
        item__business_type='resale_revenue', unit__is_active=True)


class InternalInput(serializers.Serializer):
    store = serializers.UUIDField()
    offer_ids = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=100)

    def validate_offer_ids(self, value):
        if len(value) != len(set(value)):
            raise serializers.ValidationError('Select each selling unit only once.')
        return value


class RetailInternalBarcodes(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request):
        employee, stores, _ = context(request, write=True)
        s = InternalInput(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        Branch.objects.select_for_update().get(pk=employee.branch_id)
        store = store_for(stores, str(v['store']))
        offers = list(active_offers(store).filter(pk__in=v['offer_ids']).order_by('pk'))
        if len(offers) != len(v['offer_ids']):
            raise NotFound('One or more active selling units are not available in this outlet.')
        result = []
        for offer in offers:
            row = offer.barcodes.filter(kind='internal').first()
            if row is None:
                if offer.barcodes.count() >= 20:
                    raise ValidationError('A selling unit already has the maximum of 20 barcodes.')
                for _ in range(20):
                    code = f'AX-{secrets.randbelow(10**10):010d}'
                    if RetailBarcode.objects.filter(code__iexact=code).exists():
                        continue
                    try:
                        with transaction.atomic():
                            row = RetailBarcode.objects.create(store=store, offer=offer, code=code, kind='internal')
                        break
                    except IntegrityError:
                        row = offer.barcodes.filter(kind='internal').first()
                        if row is not None:
                            break
                if row is None:
                    raise ValidationError('Unable to allocate an internal barcode. Please try again.')
                record_audit(action='retail_internal_barcode_generated', entity_type='inventory.RetailOffer',
                    entity_id=str(offer.pk), actor=request.user, metadata={'store':str(store.pk),'code':row.code})
            result.append(dict(offer=str(offer.pk), code=row.code, kind=row.kind))
        return output({'results':result})


class LabelLine(serializers.Serializer):
    offer = serializers.UUIDField()
    code = serializers.RegexField(r'^[!-~]{1,100}$', max_length=100, trim_whitespace=False)
    quantity = serializers.IntegerField(min_value=1, max_value=MAX_LABELS)


class LabelInput(serializers.Serializer):
    store = serializers.UUIDField()
    label_size = serializers.ChoiceField(choices=tuple(FORMATS))
    include_price = serializers.BooleanField(default=False)
    labels = LabelLine(many=True, min_length=1, max_length=MAX_LABELS)

    def validate_labels(self, rows):
        if sum(r['quantity'] for r in rows) > MAX_LABELS:
            raise serializers.ValidationError(f'Print at most {MAX_LABELS} labels per batch.')
        if len({(r['offer'], r['code']) for r in rows}) != len(rows):
            raise serializers.ValidationError('Combine copies of the same barcode into one line.')
        return rows


class RetailLabelPreview(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request):
        employee, stores, _ = context(request, write=True)
        s = LabelInput(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        Branch.objects.select_for_update().get(pk=employee.branch_id)
        store = store_for(stores, str(v['store']))
        width, height = FORMATS[v['label_size']]
        offers = {o.pk:o for o in active_offers(store).filter(pk__in=[r['offer'] for r in v['labels']]).select_related('item','unit').prefetch_related('barcodes')}
        today = timezone.localdate()
        rows = []
        for line in v['labels']:
            offer = offers.get(line['offer'])
            if offer is None or not any(b.code == line['code'] and b.store_id == store.pk for b in offer.barcodes.all()):
                raise NotFound('A selected barcode is not assigned to that selling unit in this outlet.')
            try:
                geometry = label_geometry(line['code'], width)
            except ValueError as exc:
                raise ValidationError(f'{offer.item.name}: {exc}') from exc
            price = None
            if v['include_price']:
                effective = offer.prices.filter(effective_date__lte=today).order_by('-effective_date','-created_at','-pk').first()
                if not effective:
                    raise ValidationError(f'{offer.item.name}: no current selling price. Turn off price printing or configure the selling price.')
                price = str(effective.retail_price)
            rows.append(dict(offer=str(offer.pk),code=line['code'],quantity=line['quantity'],
                name=offer.item.name,sku=offer.item.sku,unit=str(offer.unit),price=price,**geometry))
        return output(dict(store=store.name,width_mm=width,height_mm=height,
            total=sum(r['quantity'] for r in rows),labels=rows))
