"""Full native cash refunds; no automated cash transfer or stock recovery."""
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError, PermissionDenied, NotFound
from apps.departments.models import Branch
from apps.finance.ledger_models import LedgerJournal, LedgerLine
from apps.finance.ledger_validation import validate_lines
from apps.finance.models import CashFlow
from apps.hospitality.models import POSCashReceipt, POSCashReversal, POSCheck, CashierSession
from apps.hospitality.cash_config import cash_config
from apps.hospitality.cash_settlement import cashier_for_check
from apps.hospitality.services import require_property
from apps.materials_control.models import FiscalPeriod
from core.constants.choices import CashFlowType

ZERO=Decimal("0.00")

def text_note(value):
    if not isinstance(value,str) or not 12<=len(value.strip())<=250:
        raise ValidationError("Record a 12–250 character reason or supporting evidence.")
    return value.strip()

def payload(row):
    return {"id":str(row.pk),"reference":row.reference,"receipt":row.receipt.receipt_number,
        "check":str(row.receipt.pos_check_id),"outlet":row.receipt.pos_check.outlet.name,
        "amount":format(row.amount,".2f"),"currency":"UGX","status":row.status,"reason":row.reason,
        "requested_at":row.requested_at.isoformat(),"decision_history":row.decision_history,
        "paid_at":row.paid_at.isoformat() if row.paid_at else "",
        "journal_status":row.journal.status if row.journal_id else "",
        "payout_note":row.payout_note,"stock_recovered":False,
        "notice":"Full cash refund only. Original receipt and ingredient cost retained. Internal evidence, not a fiscal credit note."}

def enabled(check):
    cfg=cash_config(check.outlet_id)
    policy=cfg.get("refunds") if cfg else None
    return isinstance(policy,dict) and policy.get("enabled") is True and policy.get("full_cash_no_stock_recovery_approved") is True and policy.get("tax_reversal_approved") is True

def lock_receipt(user,check):
    employee=cashier_for_check(user,check)
    Branch.objects.select_for_update().get(pk=check.branch_id)
    check=POSCheck.objects.select_for_update().get(pk=check.pk)
    cashier_for_check(user,check)
    receipt=POSCashReceipt.objects.select_for_update().filter(pos_check=check).first()
    if not receipt or receipt.session.cashier_id!=employee.pk:
        raise NotFound("Original cash receipt not found in your till.")
    return check,receipt,employee

def require_original_till(check,receipt,employee,*,item=False):
    from .item_returns import enabled as item_enabled
    if not (item_enabled(check) if item else enabled(check)):
        raise ValidationError("Full cash reversal is not enabled for this outlet.")
    if check.status!=POSCheck.STATUS_SETTLED or receipt.journal.status!="posted":
        raise ValidationError("The original settled receipt journal must be posted first.")
    session=CashierSession.objects.select_for_update().get(pk=receipt.session_id)
    today=timezone.localdate()
    from apps.hospitality.day_close import require_open_day
    require_open_day(check.outlet_id, today)
    if session.cashier_id!=employee.pk or session.status!="open" or receipt.business_date!=today or timezone.localdate(session.opened_at)!=today:
        raise ValidationError("This pilot requires the original cashier's open same-day till.")
    return session

@transaction.atomic
def request_reversal(user,check,reason):
    reason=text_note(reason)
    check,receipt,employee=lock_receipt(user,check)
    from .models import POSItemReturn
    if POSItemReturn.objects.filter(snapshot__receipt=receipt,status__in=("pending","approved","paid")).exists():
        raise ValidationError("Item return exists; full refund would duplicate the original sale reversal.")
    prior=POSCashReversal.objects.filter(receipt=receipt).first()
    if prior:
        if prior.requested_by_id!=user.pk or prior.reason!=reason:
            raise ValidationError("A reversal request already exists; review that record.")
        return prior,False
    require_original_till(check,receipt,employee)
    row=POSCashReversal.objects.create(receipt=receipt,reference="POS-REFUND-"+receipt.pk.hex.upper(),
        amount=receipt.gross,reason=reason,requested_by=user)
    return row,True

@transaction.atomic
def decide_reversal(user,branch_id,row_id,decision,note):
    require_property(user,branch_id)
    if not user.groups.filter(name="General Manager").exists():
        raise PermissionDenied("General Manager review required.")
    note=text_note(note)
    Branch.objects.select_for_update().get(pk=branch_id)
    row=POSCashReversal.objects.select_for_update().filter(pk=row_id,receipt__pos_check__branch_id=branch_id).first()
    if not row:
        raise NotFound("Reversal request not found in this property.")
    if row.requested_by_id==user.pk:
        raise PermissionDenied("Independent approval required.")
    if decision=="approve" and row.status=="pending":
        if not enabled(row.receipt.pos_check) or row.receipt.journal.status!="posted" or row.receipt.session.status!="open" or row.receipt.business_date!=timezone.localdate():
            raise ValidationError("Original posted sale, eligible date, open till and refund policy are required.")
        row.status="approved";row.approved_by=user
    elif decision=="reject" and row.status in ("pending","approved"):
        row.status="rejected"
    else:
        raise ValidationError("Invalid refund decision or status.")
    row.decision_history=[*row.decision_history,{"decision":decision,"actor":str(user.pk),"note":note,"at":timezone.now().isoformat()}]
    row.save(update_fields=("status","approved_by","decision_history"))
    return row

def reversal_rows(receipt):
    # Reverse only cash/revenue/tax from the actual original posted journal.
    # Retain the original COGS and inventory movements (no physical recovery).
    cash_total=credit_total=cost_debits=inventory_credits=ZERO
    rows=[]
    for line in receipt.journal.lines.select_related("account").order_by("pk"):
        a=line.account
        if a.branch_id!=receipt.pos_check.branch_id or not a.is_active:
            raise ValidationError("Original ledger account is no longer eligible.")
        if a.is_cash and a.kind=="asset" and line.debit>0 and line.credit==0:
            cash_total+=line.debit;rows.append((a,ZERO,line.debit))
        elif a.kind in ("revenue","liability") and not a.is_cash and line.credit>0 and line.debit==0:
            credit_total+=line.credit;rows.append((a,line.credit,ZERO))
        elif a.kind=="expense" and line.debit>0 and line.credit==0:
            cost_debits+=line.debit
        elif a.kind=="asset" and not a.is_cash and line.credit>0 and line.debit==0:
            inventory_credits+=line.credit
        else:
            raise ValidationError("Original journal is not an eligible native cash sale.")
    if cash_total!=receipt.gross or credit_total!=receipt.gross or cost_debits!=receipt.cogs or inventory_credits!=receipt.cogs:
        raise ValidationError("Original journal does not reconcile to receipt and ingredient costs.")
    try:
        validate_lines([(a.kind,a.is_cash,debit,credit) for a,debit,credit in rows],cash_activity="operating")
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    return rows

@transaction.atomic
def record_payout(user,check,*,confirmed,note):
    if confirmed is not True:
        raise ValidationError("Explicit physical cash payout confirmation required.")
    note=text_note(note)
    check,receipt,employee=lock_receipt(user,check)
    row=POSCashReversal.objects.select_for_update().filter(receipt=receipt).first()
    if not row:
        raise ValidationError("Request and obtain approval before recording a payout.")
    if row.status=="paid":
        if row.paid_by_id!=user.pk or row.payout_note!=note:
            raise ValidationError("Refund already recorded. Do not pay again.")
        return row,False
    if row.status!="approved" or not row.approved_by_id or row.approved_by_id==user.pk or row.amount!=receipt.gross:
        raise ValidationError("Independent approval for this exact receipt is required.")
    from .models import POSItemReturn
    if POSItemReturn.objects.filter(snapshot__receipt=receipt,status__in=("pending","approved","paid")).exists():raise ValidationError("Item return exists; full payout blocked.")
    session=require_original_till(check,receipt,employee)
    from apps.hospitality.till_reconciliation import till_summary
    if Decimal(till_summary(session)["expected_cash"])<row.amount:
        raise ValidationError("Expected till funds are insufficient for this refund.")
    today=timezone.localdate()
    periods=list(FiscalPeriod.objects.select_for_update().filter(branch_id=check.branch_id,start_date__lte=today,end_date__gte=today))
    if len(periods)!=1 or periods[0].status!=FiscalPeriod.STATUS_OPEN:
        raise ValidationError("Exactly one open fiscal period is required.")
    if not receipt.cashflow.payment_method_id or receipt.cashflow.store_id!=check.outlet_id or receipt.cashflow.amount!=receipt.gross or receipt.cashflow.transaction_type!=CashFlowType.INFLOW:
        raise ValidationError("Original cashflow does not reconcile to the receipt.")
    rows=reversal_rows(receipt)
    journal=LedgerJournal.objects.create(branch_id=check.branch_id,period=periods[0],source_key="native-pos-refund:"+str(receipt.pk),
        business_date=today,evidence="Full refund "+row.reference+" for "+receipt.receipt_number+"; "+note,cash_activity="operating",prepared_by=user)
    LedgerLine.objects.bulk_create([LedgerLine(journal=journal,account=a,debit=debit,credit=credit) for a,debit,credit in rows])
    flow=CashFlow.objects.create(store_id=check.outlet_id,amount=row.amount,transaction_type=CashFlowType.OUTFLOW,
        payment_method=receipt.cashflow.payment_method,reference=row.reference,note="Recorded physical cash refund; original ingredient costs retained.",created_by=user)
    row.status="paid";row.journal=journal;row.cashflow=flow;row.paid_at=timezone.now();row.paid_by=user;row.payout_note=note
    row.save(update_fields=("status","journal","cashflow","paid_at","paid_by","payout_note"))
    return row,True
