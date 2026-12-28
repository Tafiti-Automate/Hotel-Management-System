"""Retail cash pilot: server prices, exact quantities, atomic custody/stock/GL evidence."""
import hashlib
import json
import uuid
from datetime import datetime
from collections import defaultdict
from decimal import Decimal,ROUND_HALF_UP
from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Sum,OuterRef,Subquery
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied,ValidationError,NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from apps.departments.models import Branch
from apps.inventory.models import RetailOffer,RetailPrice,InventoryBalance,StockLedger
from apps.inventory.retail_catalogue import context,store_for,output
from apps.inventory.retail_fefo import allocate,lot_evidence,consume
from apps.finance.ledger_models import LedgerAccount,LedgerJournal,LedgerLine
from apps.finance.ledger_service import _period,_validate
from apps.finance.operational_mapping import approved_accounts
from apps.finance.models import CashFlow,PaymentMethod
from apps.audit_logs.services import record_audit
from core.constants.choices import CashFlowType,LedgerReferenceType
from .models import RetailTill,RetailCashSale
from .retail_till_control import window, deadline, trading_state, require_trading, close_till, unresolved_for_cashier
from .retail_receipt import snapshot_receipt_context, receipt_tax_breakdown

ZERO=Decimal('0.00')
CENT=Decimal('.01')
QTY=Decimal('.0001')
LIMIT=Decimal('10000000000000')
def money(x):return x.quantize(CENT,rounding=ROUND_HALF_UP)
def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def cashier(request):
    employee,stores,_=context(request)
    if not request.user.groups.filter(name='Cashier').exists():raise PermissionDenied('Assigned cashier required.')
    # Even if a manager role is also assigned, checkout requires explicit outlet assignment.
    from apps.materials_control.models import OutletAssignment
    stores=stores.filter(pk__in=OutletAssignment.objects.filter(employee=employee,is_active=True).values('outlet_id'))
    return employee,stores
def pilot():
    if not getattr(settings,'AXIS_RETAIL_CASH_PILOT',False):raise PermissionDenied('Retail cash pilot is disabled.')
def checked(fn,*args,**kwargs):
    try:return fn(*args,**kwargs)
    except DjangoValidationError as exc:raise ValidationError(exc.messages)

class BasketLine(serializers.Serializer):
    offer=serializers.UUIDField()
    quantity=serializers.DecimalField(max_digits=10,decimal_places=4,min_value=QTY)
class BasketInput(serializers.Serializer):
    store=serializers.UUIDField()
    lines=BasketLine(many=True,min_length=1,max_length=200)
class SettleInput(BasketInput):
    till=serializers.UUIDField()
    request_key=serializers.UUIDField()
    fingerprint=serializers.RegexField(r'^[0-9a-f]{64}$')
    tendered=serializers.DecimalField(max_digits=15,decimal_places=2,min_value=CENT)
    confirmed=serializers.BooleanField()
    lots_confirmed=serializers.BooleanField(required=False,default=False)

def canonical(lines):
    merged=defaultdict(lambda:ZERO)
    for x in lines:merged[x['offer']]+=x['quantity']
    return sorted((str(k),format(v,'.4f')) for k,v in merged.items())

def quote(store,lines,lock=False):
    ordered=canonical(lines);day=timezone.localdate()
    offers={str(o.pk):o for o in RetailOffer.objects.filter(store=store,pk__in=[k for k,_ in ordered],
        is_active=True,item__is_active=True,item__business_type='resale_revenue',unit__is_active=True).select_related('item','unit').annotate(
        current_price_id=Subquery(RetailPrice.objects.filter(offer_id=OuterRef('pk'),effective_date__lte=day).order_by('-effective_date','-created_at','-pk').values('pk')[:1]))}
    if len(offers)!=len(ordered):raise ValidationError('A selling unit is unavailable in this outlet.')
    prices={p.pk:p for p in RetailPrice.objects.filter(pk__in=[o.current_price_id for o in offers.values() if o.current_price_id])}
    rows=[];demand=defaultdict(lambda:ZERO)
    for key,quantity in ordered:
        o=offers[key];q=Decimal(quantity);p=prices.get(o.current_price_id)
        if not p or o.item.base_unit_id is None or checked(o.item.conversion_factor_for_unit,o.unit)!=o.conversion_factor:
            raise ValidationError('Missing price or changed stock conversion.')
        if not o.weighted and q!=q.to_integral_value():raise ValidationError('Pack quantities must be whole numbers.')
        base=q*o.conversion_factor
        if base!=base.quantize(QTY) or base>=Decimal('10000000000'):raise ValidationError('Quantity exceeds stock precision.')
        # Normalize exponent as well as value; Decimal equality ignores scale,
        # but StockLedger.full_clean enforces a maximum of four decimal places.
        base=base.quantize(QTY)
        unit=p.wholesale_price if p.wholesale_price is not None and p.wholesale_minimum is not None and q>=p.wholesale_minimum else p.retail_price
        if unit<=0 or (p.tax_category=='standard')!=(p.tax_rate>0) or not ZERO<=p.tax_rate<=100:raise ValidationError('Invalid effective price or tax classification.')
        gross=money(unit*q);tax=money(gross*p.tax_rate/(100+p.tax_rate))
        if gross<=0:raise ValidationError('Line total must be positive.')
        demand[o.item_id]+=base
        rows.append(dict(offer=key,item=str(o.item_id),sku=o.item.sku,name=o.item.name,unit=str(o.unit),quantity=quantity,base_quantity=format(base,'.4f'),
            price_id=str(p.pk),unit_price=format(unit,'.2f'),tax_category=p.tax_category,tax_rate=str(p.tax_rate),gross=str(gross),net=str(gross-tax),tax=str(tax)))
    gross=sum((Decimal(r['gross']) for r in rows),ZERO);tax=sum((Decimal(r['tax']) for r in rows),ZERO)
    if gross>=LIMIT:raise ValidationError('Basket exceeds receipt amount limit.')
    qs=InventoryBalance.objects.filter(store=store,item_id__in=demand).order_by('item_id')
    if lock:qs=qs.select_for_update()
    balances={b.item_id:b for b in qs}
    for item_id,q in demand.items():
        b=balances.get(item_id)
        if not b or q>b.available_quantity:raise ValidationError('Insufficient combined available stock.')
        if b.weighted_average_cost<=0:raise ValidationError('Verified inventory cost required for retail cash pilot.')
    batches=checked(allocate,store.pk,demand,balances,lock=lock,day=day)
    lots=[row for key,(tracked,pieces) in sorted(batches.items(),key=lambda x:str(x[0])) if tracked for row in lot_evidence(key,pieces)]
    # Preserve the old fingerprint for ordinary sales and pending requests.
    basis=[str(store.pk),str(day),rows]
    if lots:basis.append(lots)
    return dict(lines=rows,gross=str(gross),net=str(gross-tax),tax=str(tax),lots=lots,fingerprint=digest(basis)),demand,balances,batches

def till_payload(t):
    total=t.receipts.aggregate(total=Sum('gross'))['total'] or ZERO
    from .models import RetailCashReturn
    refunds=RetailCashReturn.objects.filter(sale__till=t,status='paid').aggregate(total=Sum('gross'))['total'] or ZERO
    expected=t.opening_float+total-refunds
    return dict(id=str(t.pk),store=str(t.store_id),business_date=t.business_date,status=t.status,opening_float=str(t.opening_float),
        registered_cash_sales=str(total),registered_cash_refunds=str(refunds),expected_cash=str(expected),closing_count=str(t.closing_count) if t.closing_count is not None else None,
        variance=str(t.closing_count-expected) if t.closing_count is not None else None,
        trading_state=trading_state(t), cutoff_at=timezone.localtime(deadline(t)).isoformat(), variance_review_pending=(t.status=='closed' and t.closing_variance not in (None,ZERO) and not t.variance_reviewed_at))
def receipt(r):
    # Do not backfill immutable old receipts with invented historical identity.
    identity = r.receipt_context or snapshot_receipt_context(r.till.store, r.till.cashier)
    return dict(id=str(r.pk),request_key=str(r.request_key),receipt_number=r.receipt_number,business_date=r.business_date,
        recorded_at=timezone.localtime(r.created_at).isoformat(),till_id=str(r.till_id),currency='UGX',payment_method='Cash',
        receipt_context=identity,identity_source='snapshot' if r.receipt_context else 'current',
        gross=str(r.gross),net=str(r.net),tax=str(r.tax),tax_breakdown=receipt_tax_breakdown(r),
        tendered=str(r.tendered),change=str(r.change),lines=r.lines,
        lots=[lot for move in r.movements for lot in move.get('lots',[])],journal_status=r.journal.status,notice='Internal retail cash receipt; not an EFRIS fiscal invoice.')

class RetailBasketQuote(APIView):
    permission_classes=[IsAuthenticated]
    def post(self,request):
        _,stores=cashier(request)
        s=BasketInput(data=request.data);s.is_valid(raise_exception=True);v=s.validated_data
        store=store_for(stores,str(v['store']))
        result,*_=quote(store,v['lines'])
        return output(result)

class RetailTills(APIView):
    permission_classes=[IsAuthenticated]
    def get(self,request):
        emp,stores=cashier(request)
        rows=RetailTill.objects.filter(cashier=emp,store__in=stores).order_by('-opened_at')[:20]
        return output({'pilot_enabled':bool(getattr(settings,'AXIS_RETAIL_CASH_PILOT',False)),'fictional_demo':bool(getattr(settings,'AXIS_RETAIL_FICTIONAL_DEMO',False)),'tills':[till_payload(t) for t in rows], 'outlet_hours':[window(store) for store in stores.order_by('name')], 'variance_review_pending':unresolved_for_cashier(emp)})
    @transaction.atomic
    def post(self,request):
        emp,stores=cashier(request);pilot()
        class Input(serializers.Serializer):
            store=serializers.UUIDField()
            opening_float=serializers.DecimalField(max_digits=15,decimal_places=2,min_value=ZERO)
        s=Input(data=request.data);s.is_valid(raise_exception=True);v=s.validated_data
        Branch.objects.select_for_update().get(pk=emp.branch_id)
        store=store_for(stores,str(v['store']))
        existing=RetailTill.objects.filter(cashier=emp,status='open').first()
        if existing:
            if existing.store_id==store.pk and existing.opening_float==v['opening_float'] and existing.business_date==timezone.localdate():return output(till_payload(existing))
            raise ValidationError('Close the existing retail till first.')
        if unresolved_for_cashier(emp):raise ValidationError('The previous till cash variance requires independent manager review before opening another till.')
        hours=window(store)
        if not hours['can_open']:raise ValidationError('This outlet is outside its configured trading hours.')
        t=RetailTill.objects.create(cashier=emp,store=store,business_date=timezone.localdate(),opening_float=v['opening_float'],cutoff_at=datetime.fromisoformat(hours['cutoff_at']))
        record_audit(action='retail_till_opened',entity_type='sales.RetailTill',entity_id=str(t.pk),actor=request.user)
        return output(till_payload(t),201)

class RetailTillClose(APIView):
    permission_classes=[IsAuthenticated]
    @transaction.atomic
    def post(self,request,till_id):
        emp,stores=cashier(request)
        class Input(serializers.Serializer):
            closing_count=serializers.DecimalField(max_digits=15,decimal_places=2,min_value=ZERO)
        s=Input(data=request.data);s.is_valid(raise_exception=True)
        Branch.objects.select_for_update().get(pk=emp.branch_id)
        t=RetailTill.objects.select_for_update().filter(pk=till_id,cashier=emp,store__in=stores).first()
        if not t:raise NotFound('Retail till not found.')
        count=s.validated_data['closing_count']
        return output(close_till(t,count,request.user))

def rows_for(codes,gross,net,tax,cogs):
    return [(codes['cash'],gross,ZERO),(codes['revenue'],ZERO,net),(codes['tax'],ZERO,tax),
        (codes['cogs'],cogs,ZERO),(codes['inventory'],ZERO,cogs)]

class RetailCashCheckout(APIView):
    permission_classes=[IsAuthenticated]
    @transaction.atomic
    def post(self,request):
        emp,stores=cashier(request)
        s=SettleInput(data=request.data);s.is_valid(raise_exception=True);v=s.validated_data
        if not v['confirmed']:raise ValidationError('Confirm physical cash received.')
        Branch.objects.select_for_update().get(pk=emp.branch_id)
        store=store_for(stores,str(v['store']))
        till=RetailTill.objects.select_for_update().filter(pk=v['till'],store=store,cashier=emp).first()
        if not till:raise NotFound('Retail till not found.')
        request_basis=[str(store.pk),canonical(v['lines']),v['fingerprint'],format(v['tendered'],'.2f')]
        if v['lots_confirmed']:request_basis.append(True)
        req=digest(request_basis)
        previous=RetailCashSale.objects.filter(till=till,request_key=v['request_key']).first()
        if previous:
            if previous.request_digest!=req:raise ValidationError('Request key already used with different sale details.')
            return output(receipt(previous))
        pilot()
        day=timezone.localdate()
        if till.status!='open' or till.business_date!=day:raise ValidationError('Open a current business-date retail till.')
        require_trading(till)
        period=checked(_period,emp.branch_id,day)
        if not LedgerJournal.objects.filter(branch_id=emp.branch_id,status='posted',is_opening=True,business_date__lt=day).exists():
            raise ValidationError('Verified opening ledger required.')
        result,demand,balances,batches=quote(store,v['lines'],lock=True)
        if result['fingerprint']!=v['fingerprint']:raise ValidationError('Basket price or allocated lots changed; review a fresh quote.')
        if result['lots'] and not v['lots_confirmed']:raise ValidationError('Confirm physical batch and expiry match the displayed allocation before payment.')
        gross,net,tax=(Decimal(result[k]) for k in ('gross','net','tax'))
        if v['tendered']<gross:raise ValidationError('Insufficient cash tendered.')
        codes=checked(approved_accounts,emp.branch_id,'pos_cash',store.pk)
        if not codes:raise ValidationError('Approved outlet accounting mapping required.')
        method=PaymentMethod.objects.filter(name=getattr(settings,'AXIS_RETAIL_CASH_PAYMENT_METHOD',''),is_active=True).first()
        if not method:raise ValidationError('Approved retail cash payment method required.')
        costs={k:(q*balances[k].weighted_average_cost).quantize(QTY) for k,q in demand.items()}
        cogs=money(sum(costs.values(),ZERO))
        if cogs<=0 or cogs>=LIMIT:raise ValidationError('Invalid inventory cost.')
        accounts={a.code:a for a in LedgerAccount.objects.filter(branch_id=emp.branch_id,code__in=codes.values(),is_active=True)}
        rows=[(accounts[code],d,c) for code,d,c in rows_for(codes,gross,net,tax,cogs) if d or c]
        checked(_validate,rows,False,'operating')
        key=uuid.uuid4();number='RET-'+key.hex.upper()
        journal=LedgerJournal.objects.create(branch_id=emp.branch_id,period=period,source_key='native-retail-cash:'+str(key),
            business_date=day,evidence=number,cash_activity='operating',prepared_by=request.user)
        LedgerLine.objects.bulk_create([LedgerLine(journal=journal,account=a,debit=d,credit=c) for a,d,c in rows])
        flow=CashFlow.objects.create(store=store,amount=gross,transaction_type=CashFlowType.INFLOW,reference=number,payment_method=method,created_by=request.user)
        movements=[]
        for item_id,q in sorted(demand.items(),key=lambda x:str(x[0])):
            b=balances[item_id];cost=b.weighted_average_cost
            is_tracked,pieces=batches[item_id]
            checked(consume,pieces)
            b.quantity_in_stock-=q;b.save(update_fields=['quantity_in_stock','updated_at'])
            move=StockLedger.objects.create(item_id=item_id,store=store,business_date=day,quantity_out=q,reference_type=LedgerReferenceType.SALE,
                reference_id=key,unit_cost_snapshot=cost,total_cost_snapshot=costs[item_id],wac_before=cost,wac_after=cost,
                note=number,created_by=request.user)
            evidence=dict(id=str(move.pk),item=str(item_id),quantity=str(q),cost=str(costs[item_id]))
            if is_tracked:evidence['lots']=lot_evidence(item_id,pieces)
            movements.append(evidence)
        r=RetailCashSale.objects.create(id=key,till=till,request_key=v['request_key'],request_digest=req,fingerprint=result['fingerprint'],
            receipt_number=number,business_date=day,gross=gross,net=net,tax=tax,cogs=cogs,tendered=v['tendered'],change=v['tendered']-gross,
            lines=result['lines'],movements=movements,account_codes=codes,receipt_context=snapshot_receipt_context(store,emp),journal=journal,cashflow=flow)
        record_audit(action='retail_cash_recorded',entity_type='sales.RetailCashSale',entity_id=str(r.pk),actor=request.user)
        return output(receipt(r),201)

class RetailReceiptHistory(APIView):
    permission_classes=[IsAuthenticated]
    def get(self,request,till_id):
        emp,stores=cashier(request)
        till=RetailTill.objects.filter(pk=till_id,cashier=emp,store__in=stores).first()
        if not till:raise NotFound('Retail till not found.')
        offset=serializers.IntegerField(min_value=0,max_value=1000000).run_validation(request.query_params.get('offset',0))
        qs=RetailCashSale.objects.filter(till=till).select_related('journal','till__store__branch__hotel','till__cashier__user').order_by('-created_at','-pk')
        return output({'count':qs.count(),'results':[receipt(r) for r in qs[offset:offset+25]]})


class RetailReceiptLookup(APIView):
    permission_classes=[IsAuthenticated]
    def get(self,request,till_id,request_key):
        emp,stores=cashier(request)
        r=RetailCashSale.objects.filter(till_id=till_id,till__cashier=emp,till__store__in=stores,request_key=request_key).select_related('journal','till__store__branch__hotel','till__cashier__user').first()
        if not r:raise NotFound('Receipt not found for this request.')
        return output(receipt(r))

def validate_post(journal):
    """GL review cannot post a fabricated retail reference or modified evidence."""
    r=RetailCashSale.objects.filter(journal=journal,till__store__branch_id=journal.branch_id).select_related('cashflow','till').first()
    if not r or journal.source_key!='native-retail-cash:'+str(r.pk) or r.business_date!=journal.business_date or journal.cash_activity!='operating' or journal.is_opening:
        raise DjangoValidationError('Missing retail cash source.')
    if r.gross!=r.net+r.tax or r.tendered-r.gross!=r.change or r.cashflow.amount!=r.gross or r.cashflow.reference!=r.receipt_number or r.cashflow.store_id!=r.till.store_id or r.cashflow.transaction_type!=CashFlowType.INFLOW:
        raise DjangoValidationError('Retail receipt and cashflow do not reconcile.')
    try:
        line_totals=[sum((Decimal(x[k]) for x in r.lines),ZERO) for k in ('gross','net','tax')]
        expected={(code,d,c) for code,d,c in rows_for(r.account_codes,r.gross,r.net,r.tax,r.cogs) if d or c}
        actual=set(journal.lines.values_list('account__code','debit','credit'))
        if line_totals!=[r.gross,r.net,r.tax] or expected!=actual or journal.lines.count()!=len(expected):
            raise DjangoValidationError('Retail journal differs from immutable receipt.')
        moves=list(StockLedger.objects.filter(reference_id=r.pk,reference_type=LedgerReferenceType.SALE,store_id=r.till.store_id))
        actual_moves={(str(m.pk),str(m.item_id),m.quantity_out,m.total_cost_snapshot) for m in moves}
        for m in r.movements:
            if 'lots' in m:
                lots=m['lots']
                if not lots or len({x['batch_id'] for x in lots})!=len(lots) or sum((Decimal(x['quantity']) for x in lots),ZERO)!=Decimal(m['quantity']):
                    raise DjangoValidationError('Retail lot allocation does not reconcile.')
                from datetime import date
                from apps.inventory.models import InventoryBatch
                for lot in lots:
                    if lot['item']!=m['item'] or not lot['batch_number'] or Decimal(lot['quantity'])<=0 or (lot['expiry_date'] and date.fromisoformat(lot['expiry_date'])<=r.business_date) or not InventoryBatch.objects.filter(pk=lot['batch_id'],item_id=m['item'],store_id=r.till.store_id).exists():
                        raise DjangoValidationError('Invalid historical retail lot evidence.')
        if actual_moves!={(m['id'],m['item'],Decimal(m['quantity']),Decimal(m['cost'])) for m in r.movements} or money(sum((m.total_cost_snapshot for m in moves),ZERO))!=r.cogs:
            raise DjangoValidationError('Retail stock evidence does not reconcile.')
    except (KeyError,TypeError,ArithmeticError) as exc:
        raise DjangoValidationError('Invalid retail receipt evidence.') from exc
