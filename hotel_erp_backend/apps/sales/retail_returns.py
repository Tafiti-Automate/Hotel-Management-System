"""Same-day original-till cash returns; no inventory or cost-of-sales reversal."""
from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied,ValidationError,NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from apps.departments.models import Branch
from apps.inventory.retail_catalogue import context,output
from apps.finance.ledger_models import LedgerAccount,LedgerJournal,LedgerLine
from apps.finance.ledger_service import _period,_validate
from apps.finance.models import CashFlow
from apps.audit_logs.services import record_audit
from core.constants.choices import CashFlowType
from .models import RetailCashSale,RetailCashReturn,RetailTill
from .retail_checkout import cashier,pilot,checked,money,validate_post as validate_original,ZERO,QTY
from .retail_till_control import require_trading, trading_state


def enabled():
    return bool(getattr(settings,'AXIS_RETAIL_CASH_PILOT',False) and getattr(settings,'AXIS_RETAIL_REFUND_PILOT',False))


def gate():
    pilot()
    if not enabled():raise PermissionDenied('Retail refund pilot is disabled.')


def scope(request,review=False):
    emp,stores,_=context(request)
    manager=request.user.groups.filter(name='General Manager').exists()
    inspector=request.user.groups.filter(name='Cost Controller').exists()
    if review:
        if not manager:raise PermissionDenied('Independent General Manager required.')
    elif not manager and not inspector:
        emp,stores=cashier(request)
    sales=RetailCashSale.objects.filter(till__store__in=stores,till__store__branch_id=emp.branch_id)
    if not manager and not inspector:sales=sales.filter(till__cashier=emp)
    return emp,sales,manager


def original_line(sale,offer):
    lines=[x for x in sale.lines if x['offer']==str(offer)]
    if len(lines)!=1:raise ValidationError('Original receipt line not found.')
    return lines[0]


def prorate(gross,tax,sold,previous,quantity,previous_gross,previous_tax):
    if quantity<=0 or previous+quantity>sold:raise ValidationError('Return exceeds remaining original quantity.')
    new=previous+quantity
    # Cumulative rounding makes the last partial return exact.
    g=money(gross*new/sold)-previous_gross
    t=money(tax*new/sold)-previous_tax
    if g<=0 or t<0 or t>g:raise ValidationError('Quantity produces unsupported rounded refund amount.')
    return g,t


def amount_for(sale,offer,qty):
    line=original_line(sale,offer)
    prior=sale.returns.filter(offer_id=offer,status='paid').aggregate(q=Sum('quantity'),g=Sum('gross'),t=Sum('tax'))
    # Non-weighted sale snapshots have no quantity mode field in R3. Use whole
    # units for every return in this pilot; never infer fractional eligibility.
    if qty!=qty.to_integral_value():raise ValidationError('Only whole selling-unit returns supported in this pilot.')
    return prorate(Decimal(line['gross']),Decimal(line['tax']),Decimal(line['quantity']),prior['q'] or ZERO,qty,prior['g'] or ZERO,prior['t'] or ZERO)


def current_till(sale):
    till=RetailTill.objects.select_for_update().get(pk=sale.till_id)
    if till.status!='open' or till.business_date!=timezone.localdate() or sale.business_date!=till.business_date:
        raise ValidationError('Only same-day returns on the original open till are supported.')
    if sale.journal.status!='posted':raise ValidationError('Finance must post the original sale before refund approval.')
    checked(validate_original,sale.journal)
    return till


def row_data(r):
    line=original_line(r.sale,r.offer_id)
    from .retail_stock_recovery import data as inspection_data
    inspection=getattr(r,'inspection',None)
    return dict(inspection=inspection_data(inspection) if inspection else None,id=str(r.pk),receipt=r.sale.receipt_number,sale=str(r.sale_id),name=line['name'],quantity=str(r.quantity),gross=str(r.gross),
        tax=str(r.tax),net=str(r.gross-r.tax),status=r.status,disposition=r.disposition,reason=r.reason,review_note=r.review_note,
        payout_note=r.payout_note,till_overdue=trading_state(r.sale.till)=='awaiting_reconciliation',journal_status=r.journal.status if r.journal_id else '',stock_restored=bool(inspection and inspection.status=='restored'))


class RetailReturns(APIView):
    permission_classes=[IsAuthenticated]
    def get(self,request):
        emp,sales,manager=scope(request)
        ref=request.query_params.get('receipt','').strip()
        qs=RetailCashReturn.objects.filter(sale__in=sales).select_related('sale','journal').order_by('-created_at','-pk')
        sale=sales.filter(receipt_number=ref).select_related('journal','till').first() if ref else None
        if ref:qs=qs.filter(sale__receipt_number=ref)
        lines=[]
        if sale:
            used={str(x['offer_id']):x['qty'] for x in sale.returns.filter(status__in=('pending','approved','paid')).values('offer_id').annotate(qty=Sum('quantity'))}
            lines=[dict(x,remaining=str(max(ZERO,Decimal(x['quantity'])-used.get(x['offer'],ZERO)))) for x in sale.lines]
        return output({'enabled':enabled(),'inspection_enabled':bool(getattr(settings,'AXIS_RETAIL_STOCK_RECOVERY',False)),'sale':str(sale.pk) if sale else None,'lines':lines,'results':[row_data(r) for r in qs[:100]],'truncated':qs.count()>100})

    @transaction.atomic
    def post(self,request):
        emp,stores=cashier(request);gate()
        class Input(serializers.Serializer):
            sale=serializers.UUIDField()
            offer=serializers.UUIDField()
            request_key=serializers.UUIDField()
            quantity=serializers.DecimalField(max_digits=10,decimal_places=4,min_value=QTY)
            disposition=serializers.ChoiceField(choices=('damaged','not_recovered','received'))
            reason=serializers.CharField(min_length=12,max_length=500)
        s=Input(data=request.data);s.is_valid(raise_exception=True);v=s.validated_data
        Branch.objects.select_for_update().get(pk=emp.branch_id)
        sale=RetailCashSale.objects.select_for_update().filter(pk=v['sale'],till__cashier=emp,till__store__in=stores).first()
        if not sale:raise NotFound('Original receipt not found.')
        prior=sale.returns.filter(request_key=v['request_key']).first()
        if prior:
            if prior.offer_id==v['offer'] and prior.quantity==v['quantity'] and prior.disposition==v['disposition'] and prior.reason==v['reason'] and prior.requested_by_id==request.user.pk:return output(row_data(prior))
            raise ValidationError('Return request key conflicts with original request.')
        if v['disposition']=='received' and not getattr(settings,'AXIS_RETAIL_STOCK_RECOVERY',False):raise ValidationError('Goods-received inspection pilot disabled.')
        require_trading(current_till(sale))
        if sale.returns.filter(offer_id=v['offer'],status__in=('pending','approved')).exists():
            raise ValidationError('Resolve the existing return for this line first.')
        gross,tax=amount_for(sale,v['offer'],v['quantity'])
        r=RetailCashReturn.objects.create(sale=sale,offer_id=v['offer'],request_key=v['request_key'],quantity=v['quantity'],gross=gross,tax=tax,disposition=v['disposition'],reason=v['reason'],requested_by=request.user)
        record_audit(action='retail_return_requested',entity_type='sales.RetailCashReturn',entity_id=str(r.pk),actor=request.user,metadata={'receipt':sale.receipt_number})
        return output(row_data(r),201)


class RetailReturnDecision(APIView):
    permission_classes=[IsAuthenticated]
    @transaction.atomic
    def post(self,request,return_id):
        emp,sales,_=scope(request,review=True)
        class Input(serializers.Serializer):
            decision=serializers.ChoiceField(choices=('approved','rejected'))
            note=serializers.CharField(min_length=12,max_length=500)
            no_cash_paid=serializers.BooleanField(required=False,default=False)
        s=Input(data=request.data);s.is_valid(raise_exception=True);v=s.validated_data
        Branch.objects.select_for_update().get(pk=emp.branch_id)
        r=RetailCashReturn.objects.select_for_update().filter(pk=return_id,sale__in=sales).first()
        if not r:raise NotFound('Return not found.')
        if r.requested_by_id==request.user.pk:raise PermissionDenied('Independent approval required.')
        if r.status==v['decision'] and r.reviewed_by_id==request.user.pk and r.review_note==v['note']:return output(row_data(r))
        prior_review = None
        if r.status=='approved' and v['decision']=='rejected':
            till=RetailTill.objects.select_for_update().get(pk=r.sale.till_id)
            if trading_state(till)!='awaiting_reconciliation' or not v['no_cash_paid']:
                raise ValidationError('Only overdue approved returns confirmed physically unpaid can be cancelled.')
            prior_review = {'actor':str(r.reviewed_by_id),'at':r.reviewed_at.isoformat() if r.reviewed_at else None,'note':r.review_note}
        elif r.status!='pending':raise ValidationError('Only pending returns can be reviewed.')
        if v['decision']=='approved':
            gate();require_trading(current_till(r.sale))
            if amount_for(r.sale,r.offer_id,r.quantity)!=(r.gross,r.tax):raise ValidationError('Return amount changed.')
        r.status=v['decision'];r.reviewed_by=request.user;r.review_note=v['note'];r.reviewed_at=timezone.now()
        r.save(update_fields=['status','reviewed_by','review_note','reviewed_at'])
        record_audit(action='retail_return_'+r.status,entity_type='sales.RetailCashReturn',entity_id=str(r.pk),actor=request.user,metadata={'note':v['note'],**({'previous_approval':prior_review,'confirmed_no_cash_paid':True} if prior_review else {})})
        return output(row_data(r))


def refund_rows(r):
    codes=r.sale.account_codes
    return [(codes['cash'],ZERO,r.gross),(codes['revenue'],r.gross-r.tax,ZERO),(codes['tax'],r.tax,ZERO)]


class RetailReturnPayout(APIView):
    permission_classes=[IsAuthenticated]
    @transaction.atomic
    def post(self,request,return_id):
        emp,stores=cashier(request)
        class Input(serializers.Serializer):
            confirmed=serializers.BooleanField()
            note=serializers.CharField(min_length=12,max_length=500)
        s=Input(data=request.data);s.is_valid(raise_exception=True);v=s.validated_data
        if not v['confirmed']:raise ValidationError('Confirm physical cash already paid; never hand out cash twice.')
        Branch.objects.select_for_update().get(pk=emp.branch_id)
        r=RetailCashReturn.objects.select_for_update().filter(pk=return_id,sale__till__cashier=emp,sale__till__store__in=stores).first()
        if not r:raise NotFound('Return not found for your till.')
        if r.status=='paid':
            if r.paid_by_id==request.user.pk and r.payout_note==v['note']:return output(row_data(r))
            raise ValidationError('Return already paid. Do not pay again.')
        gate()
        if r.status!='approved' or not r.reviewed_by_id or r.reviewed_by_id==r.requested_by_id or not r.reviewed_at:raise ValidationError('Independent approval required.')
        till=current_till(r.sale)
        if amount_for(r.sale,r.offer_id,r.quantity)!=(r.gross,r.tax):raise ValidationError('Return amount changed.')
        received=till.receipts.aggregate(v=Sum('gross'))['v'] or ZERO
        refunded=RetailCashReturn.objects.filter(sale__till=till,status='paid').aggregate(v=Sum('gross'))['v'] or ZERO
        if r.gross>till.opening_float+received-refunded:raise ValidationError('Insufficient recorded till cash.')
        period=checked(_period,emp.branch_id,timezone.localdate())
        accounts={a.code:a for a in LedgerAccount.objects.filter(branch_id=emp.branch_id,code__in=r.sale.account_codes.values(),is_active=True)}
        needed=[(k,d,c) for k,d,c in refund_rows(r) if d or c]
        if any(k not in accounts for k,_,_ in needed):raise ValidationError('Original account no longer active; finance review required.')
        rows=[(accounts[k],d,c) for k,d,c in needed]
        checked(_validate,rows,False,'operating')
        reference='RET-REF-'+r.pk.hex.upper()
        j=LedgerJournal.objects.create(branch_id=emp.branch_id,period=period,source_key='native-retail-refund:'+str(r.pk),business_date=timezone.localdate(),evidence=reference,cash_activity='operating',prepared_by=request.user)
        LedgerLine.objects.bulk_create([LedgerLine(journal=j,account=a,debit=d,credit=c) for a,d,c in rows])
        flow=CashFlow.objects.create(store=till.store,amount=r.gross,transaction_type=CashFlowType.OUTFLOW,reference=reference,payment_method=r.sale.cashflow.payment_method,created_by=request.user)
        r.status='paid';r.journal=j;r.cashflow=flow;r.paid_by=request.user;r.paid_at=timezone.now();r.payout_note=v['note']
        r.save(update_fields=['status','journal','cashflow','paid_by','paid_at','payout_note'])
        record_audit(action='retail_return_paid',entity_type='sales.RetailCashReturn',entity_id=str(r.pk),actor=request.user)
        return output(row_data(r),201)


def validate_post(journal):
    r=RetailCashReturn.objects.filter(journal=journal,status='paid',sale__till__store__branch_id=journal.branch_id).select_related('sale__journal','cashflow','sale__till').first()
    if not r or journal.source_key!='native-retail-refund:'+str(r.pk) or r.sale.journal.status!='posted' or journal.business_date!=r.sale.business_date or journal.cash_activity!='operating' or journal.is_opening:
        raise DjangoValidationError('Invalid original retail refund evidence.')
    validate_original(r.sale.journal)
    expected={(k,d,c) for k,d,c in refund_rows(r) if d or c}
    if set(journal.lines.values_list('account__code','debit','credit'))!=expected or journal.lines.count()!=len(expected) or r.cashflow.amount!=r.gross or r.cashflow.store_id!=r.sale.till.store_id or r.cashflow.transaction_type!=CashFlowType.OUTFLOW or r.cashflow.reference!='RET-REF-'+r.pk.hex.upper():
        raise DjangoValidationError('Retail refund evidence does not reconcile.')
