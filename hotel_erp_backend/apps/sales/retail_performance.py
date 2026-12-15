"""Retail management snapshot; operational evidence separate from posted GL."""
from collections import defaultdict
from decimal import Decimal
from datetime import timedelta
from django.db.models import Sum,Count
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied,ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from apps.inventory.retail_catalogue import context,store_for,output
from apps.inventory.models import InventoryBatch,InventoryBalance
from .models import RetailCashSale,RetailCashReturn,RetailReturnInspection

ZERO=Decimal('0.00')
def num(v):return str(v or ZERO)
def totals(qs,fields):
    return {k:qs.aggregate(v=Sum(k))['v'] or ZERO for k in fields}


class RetailPerformance(APIView):
    permission_classes=[IsAuthenticated]
    def get(self,request):
        emp,stores,manager=context(request)
        if not manager:raise PermissionDenied('Assigned retail management role required.')
        today=timezone.localdate()
        start=serializers.DateField().run_validation(request.query_params.get('start',str(today-timedelta(days=6))))
        end=serializers.DateField().run_validation(request.query_params.get('end',str(today)))
        if end<start or end>today or (end-start).days>92:raise ValidationError('Choose an historical date range of at most 93 days.')
        options=[dict(id=str(s.pk),name=s.name) for s in stores.order_by('name')]
        if request.query_params.get('store'):
            store=store_for(stores,request.query_params['store'])
            stores=stores.filter(pk=store.pk)
        sales=RetailCashSale.objects.filter(till__store__in=stores,business_date__range=(start,end))
        refunds=RetailCashReturn.objects.filter(sale__till__store__in=stores,status='paid',journal__business_date__range=(start,end))
        recoveries=RetailReturnInspection.objects.filter(refund__sale__till__store__in=stores,status='restored',journal__business_date__range=(start,end))
        s=totals(sales,['gross','net','tax','cogs']);r=totals(refunds,['gross','tax']);rec=totals(recoveries,['recovered_cost'])['recovered_cost']
        net=s['net']-r['gross']+r['tax'];cost=s['cogs']-rec
        days={str(start+timedelta(days=i)):dict(gross=ZERO,refunds=ZERO,transactions=0) for i in range((end-start).days+1)}
        for row in sales.values('business_date').annotate(gross=Sum('gross'),count=Count('pk')):
            d=days[str(row['business_date'])];d['gross']=row['gross'];d['transactions']=row['count']
        for row in refunds.values('journal__business_date').annotate(gross=Sum('gross')):
            days[str(row['journal__business_date'])]['refunds']=row['gross']
        posting=[]
        for label,qs,amount in [('Sales',sales,'gross'),('Refunds',refunds,'gross'),('Stock recovery',recoveries,'recovered_cost')]:
            for x in qs.values('journal__status').annotate(amount=Sum(amount),count=Count('pk')):
                posting.append(dict(source=label,status=x['journal__status'],amount=num(x['amount']),count=x['count']))
        # Snapshot only; do not imply historical as-of inventory values.
        balances=InventoryBalance.objects.filter(store__in=stores).select_related('item')
        stock=ZERO;unvalued=0
        for b in balances.iterator(chunk_size=1000):
            if b.quantity_in_stock>0 and b.weighted_average_cost<=0:unvalued+=1
            else:stock+=b.quantity_in_stock*b.weighted_average_cost
        batches=InventoryBatch.objects.filter(store__in=stores,remaining_quantity__gt=0,expiry_date__isnull=False)
        expiry=batches.filter(expiry_date__lte=today)
        soon=batches.filter(expiry_date__gt=today,expiry_date__lte=today+timedelta(days=14))
        return output(dict(stores=options,start=str(start),end=str(end),transactions=sales.count(),gross=num(s['gross']),refunds=num(r['gross']),
            net_revenue=num(net),net_tax=num(s['tax']-r['tax']),cogs=num(cost),gross_profit=num(net-cost),
            gross_margin=str(((net-cost)/net*100).quantize(Decimal('.01'))) if net>0 else None,
            average_basket=str((s['gross']/sales.count()).quantize(Decimal('.01'))) if sales.exists() else None,
            days=[dict(date=k,gross=num(v['gross']),refunds=num(v['refunds']),transactions=v['transactions']) for k,v in days.items()],
            posting=posting,stock_value=str(stock.quantize(Decimal('.01'))),unvalued_balances=unvalued,expired_lots=expiry.count(),near_expiry_lots=soon.count(),
            expiry_rows=[dict(item=b.item.name,store=b.store.name,batch=b.batch_number,expiry=str(b.expiry_date),remaining=str(b.remaining_quantity)) for b in batches.filter(expiry_date__lte=today+timedelta(days=14)).select_related('item','store').order_by('expiry_date','pk')[:100]],
            notice='Operational retail cash evidence, not posted financial statements. Stock and expiry are current snapshots; gross profit excludes operating expenses.'))
