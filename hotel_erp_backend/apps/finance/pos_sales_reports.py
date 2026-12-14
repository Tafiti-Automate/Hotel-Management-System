"""Combined POS sales evidence and cashier custody reports.
Order totals are not revenue. Native receipts/charges remain distinct from ledger posting.
"""
from decimal import Decimal
from django.db.models import Q, Sum, Value, CharField
from django.db.models.functions import Coalesce, NullIf
from rest_framework import serializers
from rest_framework.exceptions import ValidationError, NotFound
from rest_framework.response import Response
from .financial_reports import FinancialBase, DateInput
from apps.hospitality.models import POSCheck, POSOrderLine, CashierSession
from apps.hospitality.extra_charges import extra_amount
from apps.hospitality.till_reconciliation import till_summary
from apps.inventory.models import StoreLocation

ZERO=Decimal("0.00")
METHODS=("credit_sale","room_charge","event_charge","house_use","meal_plan","complimentary")
MAX_ROWS=500

class Filters(DateInput):
    view_by=serializers.ChoiceField(choices=("order","bill","receipt"),default="order")
    date_basis=serializers.ChoiceField(choices=("order","settlement"),default="order")
    outlet=serializers.UUIDField(required=False)
    cashier=serializers.UUIDField(required=False)
    reference=serializers.CharField(max_length=100,required=False,allow_blank=True)
    customer=serializers.CharField(max_length=180,required=False,allow_blank=True)
    table=serializers.CharField(max_length=60,required=False,allow_blank=True)
    status=serializers.ChoiceField(choices=("all","open","settled","void"),default="all")
    def validate(self,attrs):
        if not 0<=(attrs["end"]-attrs["start"]).days<=366:
            raise ValidationError("Choose a date range of at most 367 days.")
        return attrs

def money(value):
    return format(value,".2f") if value is not None else None

def employee_name(person):
    return person.user.get_full_name().strip() or person.user.get_username()

def response(data):
    result=Response(data)
    result["Cache-Control"]="no-store"
    return result

def scoped_checks(branch):
    return POSCheck.objects.filter(branch_id=branch,outlet__branch_id=branch).select_related(
        "outlet","table","membership__customer","pos_reservation","reservation__customer",
        "opened_by__user","cash_receipt__session__cashier__user","cash_receipt__journal",
        "cash_receipt__reversal__journal","electronic_receipt__session__cashier__user","electronic_receipt__journal","electronic_receipt__evidence","account_charge__session__cashier__user",
        "account_charge__journal","account_charge__customer","account_charge__folio__reservation__customer",
    ).annotate(
        customer_name=Coalesce(
            NullIf("account_charge__customer__name",Value("")),
            NullIf("account_charge__folio__reservation__customer__name",Value("")),
            NullIf("reservation__customer__name",Value("")),
            NullIf("membership__customer__name",Value("")),
            NullIf("pos_reservation__guest_name",Value("")),
            Value("Walk-in"),output_field=CharField()),
        table_name=Coalesce(NullIf("table__code",Value("")),NullIf("table_reference",Value("")),Value("Walk-in"),output_field=CharField()),
    )

def settlement(check):
    cash=getattr(check,"cash_receipt",None)
    charge=getattr(check,"account_charge",None)
    electronic=getattr(check,"electronic_receipt",None)
    if sum(x is not None for x in (cash,charge,electronic))>1:
        raise ValidationError("Conflicting native settlements detected; reconcile this check.")
    row=cash or charge or electronic
    if row and (row.session.branch_id!=check.branch_id or row.session.outlet_id!=check.outlet_id or row.journal.branch_id!=check.branch_id or check.status!="settled"):
        raise ValidationError("Inconsistent native settlement scope or status. Reconcile this check.")
    return cash,charge

def summary(check,draft):
    cash,charge=settlement(check)
    electronic=getattr(check,"electronic_receipt",None)
    settled=cash or charge or electronic
    method="cash" if cash else charge.method if charge else ("mixed" if electronic.cash_amount else electronic.evidence.channel) if electronic else ""
    reversal=getattr(cash,"reversal",None) if cash else None
    refunded=reversal is not None and reversal.status=="paid"
    from apps.hospitality.models import POSItemReturn
    from django.db.models import Sum
    item_rows=POSItemReturn.objects.filter(snapshot__receipt=cash,status="paid") if cash else POSItemReturn.objects.none()
    item_refunded=item_rows.aggregate(total=Sum("snapshot__gross"))["total"] or ZERO
    total=settled.gross if settled else draft if check.status=="open" else None
    return {"id":str(check.pk),"order_date":check.created_at.isoformat(),
        "settle_date":settled.business_date.isoformat() if settled else None,
        "order_no":check.reference,"bill_no":check.reference if check.status!="void" else None,
        "receipt_no":cash.receipt_number if cash else electronic.receipt_number if electronic else None,
        "charge_reference":charge.reference if charge else None,
        "customer":check.customer_name,"pos":check.outlet.name,"table_no":check.table_name,
        "cashier":employee_name(settled.session.cashier) if settled else None,"status":check.status,
        "total":money(total),"total_basis":"recorded settlement" if settled else "current provisional order" if total is not None else "unavailable",
        "cash":money(cash.gross) if cash else money(electronic.cash_amount) if electronic and electronic.cash_amount else None,"card":money(electronic.gross-electronic.cash_amount) if electronic and electronic.evidence.channel=="card" else None,"phone":money(electronic.gross-electronic.cash_amount) if electronic and electronic.evidence.channel=="mobile_money" else None,"bank_transfer":money(electronic.gross-electronic.cash_amount) if electronic and electronic.evidence.channel=="bank_transfer" else None,
        **{key:money(charge.gross) if charge and method==key else None for key in METHODS},
        "refund":money((reversal.amount if refunded else ZERO)+item_refunded) if refunded or item_refunded else None,
        "refund_date":reversal.journal.business_date.isoformat() if refunded else None,
        "refund_journal":reversal.journal.status if refunded else ("pending posting" if item_rows.exclude(journal__status="posted").exists() else "posted") if item_refunded else None,
        "journal_status":settled.journal.status if settled else None,
        "settlement_method":method or None,
        "recognized_net_before_refunds":money(ZERO if method in ("house_use","complimentary") else settled.net) if settled and settled.journal.status=="posted" else None}

def options(branch):
    outlets=list(StoreLocation.objects.filter(branch_id=branch).order_by("name").values("id","name"))
    sessions=CashierSession.objects.filter(branch_id=branch,outlet__branch_id=branch).select_related("cashier__user")
    people={}
    # Fetch distinct cashiers without a full session scan.
    from apps.employees.models import Employee
    for employee in Employee.objects.filter(pk__in=sessions.values("cashier_id")).select_related("user").order_by("user__username"):
        people[str(employee.pk)]=employee_name(employee)
    return {"pos_outlets":[{"id":str(x["id"]),"name":x["name"]} for x in outlets],
        "pos_cashiers":[{"id":key,"name":name} for key,name in people.items()]}

def limited(query):
    rows=list(query[:MAX_ROWS+1])
    if len(rows)>MAX_ROWS:
        raise ValidationError("More than 500 records match. Narrow the dates or filters; no partial report returned.")
    return rows

class DetailedPOSSales(FinancialBase):
    def get(self,request):
        branch=self.scope(request)["branch_id"]
        form=Filters(data=request.query_params);form.is_valid(raise_exception=True);f=form.validated_data
        query=scoped_checks(branch)
        dates=(f["start"],f["end"])
        view=f["view_by"]
        if view=="receipt":
            query=query.filter(Q(cash_receipt__business_date__range=dates)|Q(electronic_receipt__business_date__range=dates))
        elif f["date_basis"]=="settlement":
            query=query.filter(Q(cash_receipt__business_date__range=dates)|Q(account_charge__business_date__range=dates)|Q(electronic_receipt__business_date__range=dates))
        else:
            query=query.filter(created_at__date__range=dates)
        if view=="bill":
            query=query.exclude(status="void")
        if f.get("reference"):
            query=query.filter(Q(cash_receipt__receipt_number__icontains=f["reference"])|Q(electronic_receipt__receipt_number__icontains=f["reference"])) if view=="receipt" else query.filter(reference__icontains=f["reference"])
        if f.get("outlet"):
            query=query.filter(outlet_id=f["outlet"])
        if f.get("cashier"):
            query=query.filter(Q(cash_receipt__session__cashier_id=f["cashier"])|Q(account_charge__session__cashier_id=f["cashier"])|Q(electronic_receipt__session__cashier_id=f["cashier"]))
        if f.get("customer"):query=query.filter(customer_name__icontains=f["customer"])
        if f.get("table"):query=query.filter(table_name__icontains=f["table"])
        if f["status"]!="all":query=query.filter(status=f["status"])
        checks=limited(query.order_by("-created_at","pk"))
        sums={x["pos_check_id"]:x["total"] for x in POSOrderLine.objects.filter(pos_check__in=checks,voided_at__isnull=True).values("pos_check_id").annotate(total=Sum("line_total"))}
        rows=[summary(check,(sums.get(check.pk) or ZERO)+extra_amount(check) if check.status=="open" else None) for check in checks]
        return response({"pos_sales":rows,**options(branch),"notices":[{"label":"Bill No. uses the existing check reference; separate issued bill numbers are not yet available. Receipt view includes native cash and settled electronic receipts. Order/bill dates follow the selected date basis. Unsettled electronic evidence is not a settlement. Refunds are original-receipt linked, not a period cash movement total. Internal use and complimentary values are not revenue. External POS imports are excluded."}]})

class POSReportDetail(FinancialBase):
    def get(self,request,check_id):
        branch=self.scope(request)["branch_id"]
        check=scoped_checks(branch).filter(pk=check_id).first()
        if not check:raise NotFound("POS check not found in this property.")
        lines=limited(POSOrderLine.objects.filter(pos_check=check).select_related("kitchen_ticket").order_by("created_at","pk"))
        cash,charge=settlement(check)
        draft=sum((line.line_total for line in lines if not line.voided_at),ZERO)+extra_amount(check)
        data=summary(check,draft)
        receipt=[]
        if cash:
            receipt=[{"receipt_no":cash.receipt_number,"business_date":cash.business_date.isoformat(),"check":check.reference,"outlet":check.outlet.name,"gross":money(cash.gross),"net":money(cash.net),"tax":money(cash.tax),"tendered":money(cash.tendered),"change":money(cash.change),"journal_status":cash.journal.status,"refund":data["refund"],"refund_date":data["refund_date"],"footer":check.footer_snapshot}]
        electronic=getattr(check,"electronic_receipt",None)
        if electronic:receipt=[{"receipt_no":electronic.receipt_number,"business_date":electronic.business_date.isoformat(),"check":check.reference,"outlet":check.outlet.name,"gross":money(electronic.gross),"net":money(electronic.net),"tax":money(electronic.tax),"channel":electronic.evidence.channel,"cash_amount":money(electronic.cash_amount),"electronic_amount":money(electronic.gross-electronic.cash_amount),"journal_status":electronic.journal.status}]
        return response({"order":[data],"receipt":receipt,"items":[{"item":line.item_name_snapshot,"quantity":str(line.quantity),"unit_price":money(line.unit_price_snapshot),"discount":money(line.discount_amount),"line_total":money(line.line_total),"status":"voided" if line.voided_at else "active","kot":line.kitchen_ticket.ticket_number if line.kitchen_ticket_id else None,"kitchen_note":line.order_note} for line in lines]})

class POSCashiersReport(FinancialBase):
    def get(self,request):
        branch=self.scope(request)["branch_id"]
        form=Filters(data=request.query_params);form.is_valid(raise_exception=True);f=form.validated_data
        sessions=CashierSession.objects.filter(branch_id=branch,outlet__branch_id=branch,opened_at__date__range=(f["start"],f["end"])).select_related("outlet","cashier__user")
        if f.get("outlet"):sessions=sessions.filter(outlet_id=f["outlet"])
        if f.get("cashier"):sessions=sessions.filter(cashier_id=f["cashier"])
        rows=[]
        for session in limited(sessions.order_by("-opened_at","pk")):
            values=till_summary(session)
            rows.append({"id":str(session.pk),"cashier":employee_name(session.cashier),"pos":session.outlet.name,
                "opened_at":session.opened_at.isoformat(),"closed_at":session.closed_at.isoformat() if session.closed_at else None,
                **{key:values[key] for key in ("status","opening_float","cash_sales","cash_refunds","cash_deposits","expected_cash","counted_cash","variance","receipt_count","note")}})
        return response({"pos_cashier_report":rows,**options(branch),"notices":[{"label":"Whole till sessions opened during the date range, not daily cash movement or posted-ledger totals. Native receipts, refunds and deposits only. Opening float and physical count are separate from sales. Order/bill filters do not apply to till sessions."}]})
