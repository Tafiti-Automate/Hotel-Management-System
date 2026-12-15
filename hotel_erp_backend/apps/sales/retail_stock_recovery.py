"""Inspection and independent recovery of ordinary, non-lot retail goods."""
from decimal import Decimal,ROUND_HALF_UP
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
from apps.inventory.models import InventoryBalance,InventoryBatch,StockLedger,Item
from apps.inventory.sale_batches import lock_ordinary_sale_batches
from apps.inventory.retail_catalogue import context,output
from apps.finance.ledger_models import LedgerAccount,LedgerJournal,LedgerLine
from apps.finance.ledger_service import _period,_validate
from apps.audit_logs.services import record_audit
from core.constants.choices import LedgerReferenceType
from .models import RetailCashReturn,RetailReturnInspection
from .retail_returns import original_line,validate_post as validate_refund
from .retail_checkout import checked,money,ZERO,QTY


def enabled():
    return bool(getattr(settings,'AXIS_RETAIL_STOCK_RECOVERY',False))


def actor(request,role):
    emp,stores,_=context(request)
    if not request.user.groups.filter(name=role).exists():raise PermissionDenied(role+' required.')
    return emp,stores


def data(r):
    return dict(id=str(r.pk),condition=r.condition,status=r.status,evidence=r.evidence,review_note=r.review_note,
        base_quantity=str(r.base_quantity),recovered_cost=str(r.recovered_cost),journal_status=r.journal.status if r.journal_id else '')


class Inspection(APIView):
    permission_classes=[IsAuthenticated]
    @transaction.atomic
    def post(self,request,return_id):
        emp,stores=actor(request,'Cost Controller')
        if not enabled():raise PermissionDenied('Stock recovery pilot disabled.')
        class Input(serializers.Serializer):
            condition=serializers.ChoiceField(choices=('resellable','damaged','expired','defective'))
            evidence=serializers.CharField(min_length=12,max_length=500)
        s=Input(data=request.data);s.is_valid(raise_exception=True);v=s.validated_data
        Branch.objects.select_for_update().get(pk=emp.branch_id)
        refund=RetailCashReturn.objects.select_for_update().filter(pk=return_id,sale__till__store__in=stores,status='paid',disposition='received').first()
        if not refund:raise NotFound('Paid goods-received return not found.')
        prior=RetailReturnInspection.objects.filter(refund=refund).first()
        if prior:
            if prior.inspected_by_id==request.user.pk and prior.condition==v['condition'] and prior.evidence==v['evidence']:return output(data(prior))
            raise ValidationError('Inspection already recorded; controlled review required.')
        row=RetailReturnInspection.objects.create(refund=refund,inspected_by=request.user,**v)
        record_audit(action='retail_return_inspected',entity_type='sales.RetailReturnInspection',entity_id=str(row.pk),actor=request.user)
        return output(data(row),201)


class InspectionDecision(APIView):
    permission_classes=[IsAuthenticated]
    @transaction.atomic
    def post(self,request,return_id):
        emp,stores=actor(request,'General Manager')
        class Input(serializers.Serializer):
            decision=serializers.ChoiceField(choices=('approved','rejected'))
            note=serializers.CharField(min_length=12,max_length=500)
        s=Input(data=request.data);s.is_valid(raise_exception=True);v=s.validated_data
        Branch.objects.select_for_update().get(pk=emp.branch_id)
        row=RetailReturnInspection.objects.select_for_update().filter(refund_id=return_id,refund__sale__till__store__in=stores).first()
        if not row:raise NotFound('Inspection not found.')
        if row.inspected_by_id==request.user.pk or row.refund.requested_by_id==request.user.pk:raise PermissionDenied('Independent review required.')
        if row.status==v['decision'] and row.reviewed_by_id==request.user.pk and row.review_note==v['note']:return output(data(row))
        if row.status!='pending':raise ValidationError('Only pending inspections may be reviewed.')
        if v['decision']=='approved' and not enabled():raise PermissionDenied('Stock recovery pilot disabled.')
        row.status=v['decision'];row.reviewed_by=request.user;row.review_note=v['note'];row.reviewed_at=timezone.now()
        row.save(update_fields=['status','reviewed_by','review_note','reviewed_at'])
        record_audit(action='retail_inspection_'+row.status,entity_type='sales.RetailReturnInspection',entity_id=str(row.pk),actor=request.user)
        return output(data(row))


def source(row):
    refund=row.refund;sale=refund.sale;line=original_line(sale,refund.offer_id)
    if any(m.get('lots') for m in sale.movements if m['item']==line['item']):raise ValidationError('Lot-tracked goods require an original-lot recovery workflow; no anonymous restoration.')
    if refund.status!='paid' or refund.disposition!='received' or not refund.journal_id or refund.journal.status!='posted':
        raise ValidationError('Post original refund before inventory recovery.')
    checked(validate_refund,refund.journal)
    qty=Decimal(line['base_quantity'])*refund.quantity/Decimal(line['quantity'])
    if qty<=0 or qty!=qty.quantize(QTY):raise ValidationError('Original stock quantity cannot be recovered exactly.')
    qty=qty.quantize(QTY)
    move=StockLedger.objects.filter(reference_id=sale.pk,reference_type=LedgerReferenceType.SALE,store_id=sale.till.store_id,item_id=line['item']).first()
    if not move or not move.unit_cost_snapshot or move.quantity_out<qty:raise ValidationError('Original stock valuation missing.')
    cost=move.unit_cost_snapshot
    raw=qty*cost
    # The GL has cents and the stock ledger has four decimals. Do not invent
    # an adjustment for a fractional-cent recovery in this initial pilot.
    if raw!=money(raw) or money(raw)<=0:raise ValidationError('Fractional-cent recovery requires Finance reconciliation.')
    return line,qty,cost,money(raw)


class Restore(APIView):
    permission_classes=[IsAuthenticated]
    @transaction.atomic
    def post(self,request,return_id):
        emp,stores=actor(request,'Cost Controller')
        Branch.objects.select_for_update().get(pk=emp.branch_id)
        row=RetailReturnInspection.objects.select_for_update().filter(refund_id=return_id,refund__sale__till__store__in=stores).first()
        if not row:raise NotFound('Inspection not found.')
        if row.status=='restored':return output(data(row))
        if not enabled():raise PermissionDenied('Stock recovery pilot disabled.')
        if row.status!='approved' or row.condition!='resellable' or not row.reviewed_by_id or row.reviewed_by_id==row.inspected_by_id:raise ValidationError('Independently approved resellable inspection required.')
        line,qty,cost,value=source(row)
        refund=row.refund;sale=refund.sale;store=sale.till.store
        already=RetailReturnInspection.objects.filter(refund__sale=sale,status='restored').aggregate(v=Sum('recovered_cost'))['v'] or ZERO
        if already+value>sale.cogs:raise ValidationError('Recovery exceeds original receipt cost.')
        b=InventoryBalance.objects.select_for_update().filter(store=store,item_id=line['item']).first()
        if not b:raise ValidationError('Original inventory balance missing.')
        checked(lock_ordinary_sale_batches,store.pk,{b.item_id:qty},{b.item_id:b})
        before=b.weighted_average_cost;old_qty=b.quantity_in_stock
        if old_qty<0 or (old_qty>0 and before<=0):raise ValidationError('Verified current stock cost required.')
        new_qty=old_qty+qty
        after=((old_qty*before+qty*cost)/new_qty).quantize(QTY,rounding=ROUND_HALF_UP)
        if new_qty>=Decimal('10000000000') or after>=Decimal('100000000000'):raise ValidationError('Recovery exceeds inventory precision.')
        day=timezone.localdate();period=checked(_period,emp.branch_id,day)
        codes=sale.account_codes
        accounts={a.code:a for a in LedgerAccount.objects.filter(branch_id=emp.branch_id,code__in=[codes['inventory'],codes['cogs']],is_active=True)}
        if len(accounts)!=2:raise ValidationError('Original active inventory/cost accounts required.')
        rows=[(accounts[codes['inventory']],value,ZERO),(accounts[codes['cogs']],ZERO,value)]
        checked(_validate,rows,False,'')
        journal=LedgerJournal.objects.create(branch_id=emp.branch_id,period=period,source_key='native-retail-recovery:'+str(row.pk),business_date=day,evidence='Inspected retail return '+str(row.pk),prepared_by=request.user)
        LedgerLine.objects.bulk_create([LedgerLine(journal=journal,account=a,debit=d,credit=c) for a,d,c in rows])
        b.quantity_in_stock=new_qty;b.weighted_average_cost=after;b.save(update_fields=['quantity_in_stock','weighted_average_cost','updated_at'])
        # Ordinary stock can be represented by an anonymous layer. Original
        # inventory cost snapshot remains four decimals in the stock ledger.
        InventoryBatch.objects.create(item=b.item,store=store,quantity=qty,remaining_quantity=qty,unit_cost=money(cost),created_by=request.user)
        movement=StockLedger.objects.create(item=b.item,store=store,business_date=day,quantity_in=qty,reference_type=LedgerReferenceType.RETAIL_RETURN,reference_id=row.pk,
            unit_cost_snapshot=cost,total_cost_snapshot=(qty*cost).quantize(QTY),wac_before=before,wac_after=after,note='Inspected retail return '+str(row.pk),created_by=request.user)
        row.status='restored';row.restored_by=request.user;row.restored_at=timezone.now();row.base_quantity=qty;row.original_unit_cost=cost;row.recovered_cost=value;row.movement=movement;row.journal=journal
        row.save(update_fields=['status','restored_by','restored_at','base_quantity','original_unit_cost','recovered_cost','movement','journal'])
        record_audit(action='retail_return_restored',entity_type='sales.RetailReturnInspection',entity_id=str(row.pk),actor=request.user)
        return output(data(row),201)


def validate_post(journal):
    row=RetailReturnInspection.objects.filter(journal=journal,status='restored',refund__sale__till__store__branch_id=journal.branch_id).select_related('refund__sale','movement').first()
    if not row or row.condition!='resellable' or not row.reviewed_by_id or row.reviewed_by_id==row.inspected_by_id or journal.source_key!='native-retail-recovery:'+str(row.pk) or journal.cash_activity or journal.is_opening:
        raise DjangoValidationError('Invalid retail stock recovery evidence.')
    try:line,qty,cost,value=source(row)
    except ValidationError as exc:raise DjangoValidationError(str(exc.detail)) from exc
    codes=row.refund.sale.account_codes;m=row.movement
    expected={(codes['inventory'],value,ZERO),(codes['cogs'],ZERO,value)}
    if (row.base_quantity,row.original_unit_cost,row.recovered_cost)!=(qty,cost,value) or not m or m.reference_id!=row.pk or m.reference_type!=LedgerReferenceType.RETAIL_RETURN or str(m.item_id)!=line['item'] or m.store_id!=row.refund.sale.till.store_id or m.business_date!=journal.business_date or m.quantity_in!=qty or m.quantity_out!=0 or m.unit_cost_snapshot!=cost or m.total_cost_snapshot!=value or set(journal.lines.values_list('account__code','debit','credit'))!=expected or journal.lines.count()!=2:
        raise DjangoValidationError('Retail recovery stock and journal evidence mismatch.')
