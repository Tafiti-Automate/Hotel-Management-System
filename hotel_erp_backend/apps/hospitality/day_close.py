"""Native POS Close Day, not property-wide accommodation night audit."""
from decimal import Decimal
from hashlib import sha256
import json
from django.db import transaction
from django.db.models import Sum,Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError,PermissionDenied,NotFound
from apps.departments.models import Branch
from apps.inventory.models import StoreLocation
from apps.hospitality.models import (POSDayClosure,POSCheck,CashierSession,POSCashReceipt,
    POSAccountCharge,POSCashReversal,POSElectronicEvidence,KitchenOrderTicket,
    KOTCancellation,ReservationDeposit,ReservationDepositAllocation)
from apps.hospitality.cash_config import cash_config
from apps.hospitality.services import require_property
from apps.hospitality.till_reconciliation import till_summary
from apps.materials_control.models import POSImportBatch,FiscalPeriod

ZERO=Decimal("0.00")

def require_open_day(outlet_id,business_date=None):
    if POSDayClosure.objects.filter(outlet_id=outlet_id,business_date=business_date or timezone.localdate()).exists():
        raise ValidationError("This outlet business day is closed. New postings are not permitted.")

def enabled(outlet):
    cfg=cash_config(outlet.pk)
    policy=cfg.get("day_close") if cfg else None
    return isinstance(policy,dict) and policy.get("enabled") is True

def amount(rows,field):
    return rows.aggregate(total=Sum(field))["total"] or ZERO

def money(value):
    return format(value,".2f")

def report(outlet,day):
    saved=POSDayClosure.objects.filter(outlet=outlet,business_date=day).first()
    if saved:
        return {**saved.snapshot,"status":"closed","can_close":False,"closed_at":saved.closed_at.isoformat(),"closure_note":saved.note}
    checks=POSCheck.objects.filter(outlet=outlet,branch_id=outlet.branch_id)
    till=CashierSession.objects.filter(outlet=outlet,branch_id=outlet.branch_id)
    from .models import POSElectronicReceipt
    electronic=POSElectronicReceipt.objects.filter(pos_check__in=checks,business_date=day)
    cash=POSCashReceipt.objects.filter(pos_check__in=checks,business_date=day)
    account=POSAccountCharge.objects.filter(pos_check__in=checks,business_date=day)
    from .models import POSItemReturn
    items=POSItemReturn.objects.filter(snapshot__receipt__pos_check__in=checks,status="paid",journal__business_date=day)
    block_items=POSItemReturn.objects.filter(snapshot__receipt__pos_check__in=checks,status__in=("pending","approved"))
    refund=POSCashReversal.objects.filter(receipt__pos_check__in=checks,status="paid",journal__business_date=day)
    deposits=ReservationDeposit.objects.filter(session__in=till,business_date=day)
    allocations=ReservationDepositAllocation.objects.filter(Q(deposit__session__outlet=outlet)|Q(charge__pos_check__outlet=outlet),journal__business_date=day)
    sale_accounts=account.exclude(method__in=("house_use","complimentary"))
    sessions=list(till.filter(opened_at__date=day).order_by("pk"))
    summaries=[till_summary(row) for row in sessions]
    blockers=[]
    def block(count,label):
        if count: blockers.append(f"{count} {label}")
    block(checks.filter(status="open").count(),"open check(s)")
    block(till.filter(status="open").count(),"open till(s)")
    block(KitchenOrderTicket.objects.filter(pos_check__in=checks,status__in=("new","seen","processing")).count(),"unfinished kitchen ticket(s)")
    block(KOTCancellation.objects.filter(line__pos_check__in=checks,status="pending").count(),"pending kitchen cancellation(s)")
    block(POSElectronicEvidence.objects.filter(pos_check__in=checks,status__in=("pending","matched")).count(),"unresolved electronic payment record(s)")
    block(POSCashReversal.objects.filter(receipt__pos_check__in=checks,status__in=("pending","approved")).count(),"unresolved refund request(s)")
    block(block_items.count(),"unresolved item refund(s)")
    block(sum(q.exclude(journal__status="posted").count() for q in (cash,account,electronic,refund,items,deposits,allocations)),"unposted native journal reference(s)")
    block(POSImportBatch.objects.filter(outlet=outlet,business_date=day).count(),"external POS import batch(es)")
    if day!=timezone.localdate(): blockers.append("Only the current local business date may be closed.")
    if not enabled(outlet): blockers.append("Native Close Day is not enabled for this outlet.")
    periods=FiscalPeriod.objects.filter(branch_id=outlet.branch_id,start_date__lte=day,end_date__gte=day)
    if periods.count()!=1 or not periods.filter(status=FiscalPeriod.STATUS_OPEN).exists():
        blockers.append("Exactly one open fiscal period required.")
    block(sum(1 for x in summaries if x["counted_cash"] is None),"till(s) without physical count")
    block(sum(1 for x in summaries if x["variance"] not in (None,"0.00","-0.00") and len(x["note"].strip())<8),"unexplained till variance(s)")
    result={"outlet_id":str(outlet.pk),"outlet":outlet.name,"business_date":day.isoformat(),
        "status":"open","can_close":not blockers,"blockers":blockers,"cash_sales":money(amount(cash,"gross")+amount(electronic,"cash_amount")),
        "cash_refunds":money(amount(refund,"amount")+amount(items,"snapshot__gross")),"cash_deposits":money(amount(deposits,"amount")),
        "electronic_sales":money(amount(electronic,"gross")-amount(electronic,"cash_amount")),"account_sales":money(amount(sale_accounts,"gross")),"net_sales_excluding_tax":money(amount(cash,"net")+amount(electronic,"net")+amount(sale_accounts,"net")-amount(refund,"receipt__net")-amount(items,"snapshot__gross")+amount(items,"snapshot__tax")),
        "net_tax":money(amount(cash,"tax")+amount(electronic,"tax")+amount(sale_accounts,"tax")-amount(refund,"receipt__tax")-amount(items,"snapshot__tax")),
        "ingredient_cost":money(amount(cash,"cogs")+amount(electronic,"cogs")+amount(account,"cogs")),
        "internal_consumption_cost":money(amount(account.filter(method__in=("house_use","complimentary")),"cogs")),
        "deposit_allocations":money(amount(allocations,"amount")),
        "expected_cash":money(sum((Decimal(x["expected_cash"]) for x in summaries),ZERO)),
        "counted_cash":money(sum((Decimal(x["counted_cash"]) for x in summaries if x["counted_cash"] is not None),ZERO)),
        "cash_variance":money(sum((Decimal(x["variance"]) for x in summaries if x["variance"] is not None),ZERO)),
        "till_count":len(summaries),"tills":summaries,
        "settlements":[{"method":method,"gross":money(amount(account.filter(method=method),"gross"))}
            for method in ("credit_sale","room_charge","event_charge","meal_plan","house_use","complimentary")],
        "notice":"Native outlet records only. Internal consumption menu value is not revenue; deposits are liabilities. Not a full hotel night audit."}
    result["fingerprint"]=sha256(json.dumps(result,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    return result

@transaction.atomic
def close_day(user,branch_id,outlet_id,expected,note):
    require_property(user,branch_id)
    if not user.groups.filter(name="General Manager").exists():
        raise PermissionDenied("General Manager Close Day approval required.")
    if not isinstance(note,str) or not 12<=len(note.strip())<=500:
        raise ValidationError("Record a 12–500 character reconciliation sign-off.")
    Branch.objects.select_for_update().get(pk=branch_id)
    outlet=StoreLocation.objects.filter(pk=outlet_id,branch_id=branch_id,is_active=True).first()
    if not outlet:
        raise NotFound("Outlet not found in this property.")
    day=timezone.localdate()
    prior=POSDayClosure.objects.filter(outlet=outlet,business_date=day).first()
    if prior:
        if prior.closed_by_id!=user.pk or prior.note!=note.strip() or prior.snapshot["fingerprint"]!=expected:
            raise ValidationError("Day already closed; no further posting permitted.")
        return report(outlet,day),False
    snapshot=report(outlet,day)
    if snapshot["fingerprint"]!=expected:
        raise ValidationError("Reconciliation changed. Refresh and review again.")
    if not snapshot["can_close"]:
        raise ValidationError(snapshot["blockers"])
    POSDayClosure.objects.create(outlet=outlet,business_date=day,closed_by=user,note=note.strip(),snapshot=snapshot)
    return report(outlet,day),True
