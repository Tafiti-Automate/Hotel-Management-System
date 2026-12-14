"""Whole original line, same-day cash refund. No restock or COGS reversal."""
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework.exceptions import ValidationError,PermissionDenied,NotFound
from apps.departments.models import Branch
from apps.finance.ledger_models import LedgerJournal,LedgerLine
from apps.finance.ledger_validation import validate_lines
from apps.finance.models import CashFlow
from apps.materials_control.models import FiscalPeriod
from core.constants.choices import CashFlowType
from .models import POSItemReturn,POSCashLineSnapshot,POSCashReversal
from .cash_config import cash_config
from .cash_reversal import lock_receipt,require_original_till,text_note,reversal_rows
from .services import require_property
ZERO=Decimal('0.00')
def enabled(check):
    cfg=cash_config(check.outlet_id)
    policy=cfg.get('refunds') if cfg else None
    return bool(isinstance(policy,dict) and policy.get('enabled') is True and policy.get('item_cash_no_stock_recovery_approved') is True and policy.get('tax_reversal_approved') is True)
def payload(r):
    s=r.snapshot
    return dict(id=str(r.pk),reference=r.reference,receipt=s.receipt.receipt_number,check=str(s.receipt.pos_check_id),outlet=s.receipt.pos_check.outlet.name,item=s.name,quantity=str(s.quantity),amount=str(s.gross),tax=str(s.tax),net=str(s.gross-s.tax),status=r.status,disposition=r.disposition,reason=r.reason,decision_history=r.decision_history,journal_status=r.journal.status if r.journal_id else '',payout_note=r.payout_note,stock_recovered=False)
def receipt_returns(receipt):
    snapshots=list(receipt.line_snapshots.order_by('pk'))
    complete=bool(snapshots) and sum((s.gross for s in snapshots),ZERO)==receipt.gross and sum((s.tax for s in snapshots),ZERO)==receipt.tax
    rows=POSItemReturn.objects.filter(snapshot__receipt=receipt).select_related('snapshot__receipt__pos_check__outlet','journal').order_by('requested_at','pk')
    active=set(rows.filter(status__in=('pending','approved','paid')).values_list('snapshot_id',flat=True))
    return dict(item_returns_enabled=complete and enabled(receipt.pos_check) and not POSCashReversal.objects.filter(receipt=receipt).exclude(status='rejected').exists(),
        returnable_lines=[dict(id=str(s.pk),name=s.name,quantity=str(s.quantity),gross=str(s.gross),tax=str(s.tax)) for s in snapshots if complete and s.pk not in active],
        item_returns=[payload(r) for r in rows])
def verify_original(receipt):
    if POSCashReversal.objects.filter(receipt=receipt).exclude(status='rejected').exists():raise ValidationError('Full refund exists for this receipt.')
    snapshots=list(receipt.line_snapshots.select_related('line'))
    if not snapshots or any(s.line.pos_check_id!=receipt.pos_check_id for s in snapshots) or sum((s.gross for s in snapshots),ZERO)!=receipt.gross or sum((s.tax for s in snapshots),ZERO)!=receipt.tax:
        raise ValidationError('Original line tax snapshots are missing or receipt contains extra charges. Do not reconstruct historical allocations.')
    # Existing validated original journal must reconcile, and this increment
    # requires a single original revenue and tax account (no fee split).
    reversal_rows(receipt)
    lines=list(receipt.journal.lines.select_related('account'))
    cash=[l for l in lines if l.account.is_cash and l.debit>0]
    rev=[l for l in lines if l.account.kind=='revenue' and l.credit>0]
    tax=[l for l in lines if l.account.kind=='liability' and l.credit>0]
    if len(cash)!=1 or len(rev)!=1 or len(tax)!=(1 if receipt.tax else 0) or rev[0].credit!=receipt.net or sum((l.credit for l in tax),ZERO)!=receipt.tax:
        raise ValidationError('Original account allocation is unsupported.')
    return cash[0].account,rev[0].account,tax[0].account if tax else None
def refund_rows(s):
    cash,rev,tax=verify_original(s.receipt)
    rows=[(cash,ZERO,s.gross)]
    if s.gross>s.tax:rows.append((rev,s.gross-s.tax,ZERO))
    if s.tax:rows.append((tax,s.tax,ZERO))
    return rows
@transaction.atomic
def request_return(user,check,snapshot_id,disposition,reason):
    check,receipt,emp=lock_receipt(user,check)
    require_original_till(check,receipt,emp,item=True)
    snapshot_id=serializers.UUIDField().run_validation(snapshot_id)
    s=POSCashLineSnapshot.objects.filter(pk=snapshot_id,receipt=receipt).first()
    if not s:raise NotFound('Original sale line not found.')
    reason=text_note(reason)
    if disposition not in ('consumed','damaged','not_recovered'):raise ValidationError('Select a no-stock-recovery disposition.')
    prior=POSItemReturn.objects.filter(snapshot=s,status__in=('pending','approved','paid')).first()
    if prior:
        if prior.requested_by_id==user.pk and prior.reason==reason and prior.disposition==disposition:return prior,False
        raise ValidationError('Return already recorded or awaiting approval.')
    verify_original(receipt)
    import uuid
    row=POSItemReturn.objects.create(snapshot=s,reference='POS-ITEM-'+uuid.uuid4().hex.upper(),disposition=disposition,reason=reason,requested_by=user)
    return row,True
@transaction.atomic
def decide(user,branch,row_id,decision,note):
    require_property(user,branch)
    if not user.groups.filter(name='General Manager').exists():raise PermissionDenied('General Manager required.')
    Branch.objects.select_for_update().get(pk=branch)
    r=POSItemReturn.objects.select_for_update().filter(pk=row_id,snapshot__receipt__pos_check__branch_id=branch).first()
    if not r:raise NotFound('Return not found in property.')
    if r.requested_by_id==user.pk:raise PermissionDenied('Independent approval required.')
    note=text_note(note);receipt=r.snapshot.receipt
    if decision=='approve' and r.status=='pending':
        require_original_till(receipt.pos_check,receipt,receipt.session.cashier,item=True)
        verify_original(receipt);r.status='approved';r.approved_by=user
    elif decision=='reject' and r.status in ('pending','approved'):r.status='rejected'
    else:raise ValidationError('Invalid decision or status.')
    r.decision_history=[*r.decision_history,dict(decision=decision,actor=str(user.pk),note=note,at=timezone.now().isoformat())]
    r.save(update_fields=['status','approved_by','decision_history'])
    return r
@transaction.atomic
def payout(user,check,row_id,confirmed,note):
    if confirmed is not True:raise ValidationError('Confirm actual cash refund; do not pay twice.')
    note=text_note(note);check,receipt,emp=lock_receipt(user,check)
    row_id=serializers.UUIDField().run_validation(row_id)
    r=POSItemReturn.objects.select_for_update().filter(pk=row_id,snapshot__receipt=receipt).first()
    if not r:raise NotFound('Return not found for this receipt.')
    if r.status=='paid':
        if r.paid_by_id==user.pk and r.payout_note==note:return r,False
        raise ValidationError('Refund already paid.')
    if r.status!='approved' or not r.approved_by_id or r.approved_by_id==user.pk:raise ValidationError('Independent approval required.')
    session=require_original_till(check,receipt,emp,item=True);s=r.snapshot
    from .till_reconciliation import till_summary
    if Decimal(till_summary(session)['expected_cash'])<s.gross:raise ValidationError('Insufficient till funds.')
    if receipt.cashflow.amount!=receipt.gross or receipt.cashflow.store_id!=check.outlet_id or receipt.cashflow.transaction_type!=CashFlowType.INFLOW:raise ValidationError('Original cashflow mismatch.')
    today=timezone.localdate();periods=list(FiscalPeriod.objects.select_for_update().filter(branch_id=check.branch_id,start_date__lte=today,end_date__gte=today))
    if len(periods)!=1 or periods[0].status!=FiscalPeriod.STATUS_OPEN:raise ValidationError('Exactly one open fiscal period required.')
    rows=refund_rows(s)
    try:validate_lines([(a.kind,a.is_cash,d,c) for a,d,c in rows],cash_activity='operating')
    except ValueError as exc:raise ValidationError(str(exc)) from exc
    journal=LedgerJournal.objects.create(branch_id=check.branch_id,period=periods[0],source_key='native-pos-item-return:'+str(r.pk),business_date=today,evidence=r.reference+' · '+note,cash_activity='operating',prepared_by=user)
    LedgerLine.objects.bulk_create([LedgerLine(journal=journal,account=a,debit=d,credit=c) for a,d,c in rows])
    r.cashflow=CashFlow.objects.create(store_id=check.outlet_id,amount=s.gross,transaction_type=CashFlowType.OUTFLOW,payment_method=receipt.cashflow.payment_method,reference=r.reference,note='Item refund; original stock consumption retained.',created_by=user)
    r.status='paid';r.journal=journal;r.paid_by=user;r.paid_at=timezone.now();r.payout_note=note
    r.save(update_fields=['cashflow','status','journal','paid_by','paid_at','payout_note'])
    return r,True
def validate_post(journal):
    r=POSItemReturn.objects.filter(journal=journal,status='paid',snapshot__receipt__pos_check__branch_id=journal.branch_id).first()
    try:
        if not r or journal.source_key!='native-pos-item-return:'+str(r.pk) or not r.approved_by_id or r.approved_by_id==r.paid_by_id or journal.business_date!=r.snapshot.receipt.business_date or journal.cash_activity!='operating':raise ValidationError('Item refund source mismatch.')
        s=r.snapshot;rows=refund_rows(s)
        if r.cashflow.amount!=s.gross or r.cashflow.store_id!=s.receipt.pos_check.outlet_id or r.cashflow.transaction_type!=CashFlowType.OUTFLOW or r.cashflow.reference!=r.reference or journal.lines.count()!=len(rows) or set(journal.lines.values_list('account_id','debit','credit'))!={(a.pk,d,c) for a,d,c in rows}:raise ValidationError('Item refund journal does not match original evidence.')
    except ValidationError as exc:raise DjangoValidationError(str(exc.detail)) from exc
