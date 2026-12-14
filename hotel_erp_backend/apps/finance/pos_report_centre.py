"""Read-only property-scoped POS reports. No report creates financial transactions."""
from collections import defaultdict
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Q, F
from django.http import HttpResponse
from rest_framework import serializers
from rest_framework.exceptions import ValidationError, PermissionDenied, NotFound
from rest_framework.response import Response

from apps.hospitality.models import (
    POSCheck, POSOrderLine, POSElectronicEvidence, POSBillOperation, POSCashReversal,
    POSDayClosure, POSMembership, POSReservation, CashierSession,
)
from apps.materials_control.models import Recipe, RecipeIngredient, WasteRecord
from apps.inventory.models import StoreLocation, InventoryBalance
from apps.materials_control.recipe_costing import expand_recipe_demand
from .financial_reports import FinancialBase, DateInput
from .pos_sales_reports import scoped_checks, settlement, employee_name
from apps.hospitality.till_reconciliation import till_summary

ZERO=Decimal('0.00')
LIMIT=5000
INTERNAL=('house_use','complimentary')
# Columns are (key, label, type); numeric values retain Decimal precision on export.
def cols(*spec):
    return [(x.split(':')[0],x.split(':')[1],x.split(':')[2] if x.count(':')>1 else 'text') for x in spec]

SALE=cols('date:Business date','outlet:Outlet','check:Check','reference:Settlement ref','customer:Customer','method:Method','cashier:Cashier','waiter:Assigned waiter','gross:Gross UGX:money','tax:Tax UGX:money','net:Net UGX:money','journal:GL status')
GROUP=cols('group:Group','bills:Bills:integer','gross:Gross UGX:money','tax:Tax UGX:money','net:Net UGX:money','cogs:Recorded cost UGX:money')
CATALOG={}
def add(key,title,group,columns,notice='',available=True,current=False):
    CATALOG[key]={'id':key,'title':title,'group':group,'columns':columns,'notice':notice,'available':available,'current':current}
def blocked(key,title,group,notice):
    add(key,title,group,[],notice,False)
sales_note='Native posted receipts and charges only; excludes house use and complimentary from revenue reports. Before refunds; use the separate refund payout report for posted refunds by business date. External imports and unsettled electronic evidence excluded.'
for key,title in [('sales-summary','POS Sales Summary Report'),('payment-mode','POS Payment Mode'),('cashier-analysis','Cashier Analysis Report'),('waiter-analysis','Waiters Analysis Report'),('table-analysis','Table Sales Analysis Report'),('cashier-daily','POS Cashier Daily Sales Summary'),('waiter-daily','POS Waiter Daily Sales Summary')]:
    add(key,title,'Sales & performance',GROUP,sales_note+' Grouping uses recorded current assignment; not an attribution of historical staff changes.')
add('tender-breakdown','POS Tender Breakdown','Payments & settlement',cols('group:Payment method','bills:Receipts or charges:integer','gross:Allocated amount UGX:money'),'Posted settlements only. Mixed receipts count in each actual tender used; receipt counts must not be added as unique bill counts. Before refunds.')
for key,title,group in [
    ('cash','Cash Sales Report','Payments & settlement'),('credit_sale','Credit Sales','Payments & settlement'),
    ('room_charge','Charge to Room Report','Hotel & reservations'),('event_charge','Charge to Event Report','Hotel & reservations'),
    ('meal_plan','POS Accommodation Meal Plan Charges','Hotel & reservations'),
    ('house_use','POS House Use Report','Exceptions & audit'),('complimentary','POS Complimentary Report','Exceptions & audit')]:
    add(key,title,group,SALE,'Native recorded settlements with posted GL only, before refunds. '+('Internal consumption value is not revenue.' if key in INTERNAL else 'Gross includes tax; this is not a debtor balance or proof of cash collection for account charges.'))
for key,title,channel in [('phone','POS Phone / Mobile Money Evidence','mobile_money'),('card','POS Card Payment Evidence','card')]:
    add(key,title,'Payments & settlement',cols('date:Business date','outlet:Outlet','check:Check','reference:External reference','amount:Evidence UGX:money','status:Review status'),'External payment evidence only. Matched evidence alone is not a settled sale; settled status indicates a recorded electronic receipt.')
for key,title in [('item-sales','Item Sales Report'),('item-analysis','Item Sales Analysis Report')]:
    add(key,title,'Sales & performance',cols('outlet:Outlet','item:Menu item','quantity:Quantity:quantity','value:Recorded line value UGX:money','discount:Line discount UGX:money'),'Non-void lines on posted native sales; line values before refunds, excluding extra bill charges. Not a tax-exclusive revenue total.')
add('sales-costing','Sales Costing Report','Menu & cost control',cols('date:Business date','outlet:Outlet','check:Check','method:Method','net:Net sales UGX:money','cogs:Recorded COGS UGX:money','contribution:Contribution UGX:money'),'Historical settlement cost, not current recipe cost. Excludes internal use and complimentary. Before refunds; contribution excludes overhead.')
add('bill-transfers','POS Bill Transfers','Payments & settlement',cols('date:Recorded at','outlet:Outlet','check:Source check','destination:Destination check','action:Action','actor:Employee','reason:Reason'),'Recorded split, merge, table and waiter transfer events.')
add('discounts','POS Discounts','Exceptions & audit',cols('date:Recorded at','outlet:Outlet','check:Check','item:Item','discount:Current line discount UGX:money','status:Check status'),'Current recorded non-void line discounts by order-line creation date. Includes provisional checks, not a posted-ledger discount total.')
add('cancelled','Cancelled Orders and Items','Exceptions & audit',cols('date:Cancelled at','outlet:Outlet','check:Check','item:Item / bill','actor:Employee','reason:Reason'),'Recorded line voids and bill cancellation events; separate audit events may refer to the same bill.')
add('returns','Returned Items / Cash Refund Evidence','Exceptions & audit',cols('date:Request date','payout:Payout date','outlet:Outlet','check:Check','reference:Refund reference','amount:Refund UGX:money','status:Status','reason:Reason'),'Full native cash refund requests by request date; not item-level returns or restocked goods.')
add('refund-payouts','POS Cash Refund Payouts','Payments & settlement',cols('date:Refund business date','outlet:Outlet','check:Original check','reference:Refund reference','amount:Refund UGX:money','tax:Refund tax UGX:money','net:Refund net UGX:money'),'Paid native cash refunds with posted GL only, grouped by refund journal business date, including original-line refunds.')
add('close-day','POS Close Day Report','Payments & settlement',cols('date:Business date','outlet:Outlet','closed:Closed at','cash:Cash sales UGX:money','electronic:Electronic sales UGX:money','refunds:Cash refunds UGX:money','account:Account sales UGX:money','variance:Cash variance UGX:money','note:Sign-off'),'Immutable saved close-day snapshots only. Not a hotel night audit.')
add('till-custody','Cashier Session Reconciliation','Payments & settlement',cols('outlet:Outlet','cashier:Cashier','opened:Opened at','status:Status','opening:Opening float UGX:money','sales:Cash sales UGX:money','refunds:Refunds UGX:money','expected:Expected cash UGX:money','counted:Counted cash UGX:money','variance:Variance UGX:money'),'Sessions opened within the selected dates; not a daily sales report.')
add('menus','POS Menus / Item Report','Menu & cost control',cols('outlet:Outlet','code:Code','name:Menu item','category:Category','price:Selling price UGX:money','status:Recipe status','hidden:Hidden'),'Current catalogue; date filters do not apply.',current=True)
add('menu-input','Menu Input Report','Menu & cost control',cols('outlet:Outlet','recipe:Recipe','ingredient:Ingredient / subrecipe','quantity:Recipe quantity:quantity','unit:Unit','base:Gross base quantity:quantity'),'Current recipe ingredient definitions; quantities are per recipe yield.',current=True)
add('menu-cost','Menu Cost Report','Menu & cost control',cols('outlet:Outlet','recipe:Recipe','yield:Yield:quantity','price:Selling price UGX:money','cost:Current cost per yield unit UGX:money','status:Cost coverage'),'Current weighted-average stock estimates only. Missing or zero stock costs are unavailable, not zero. Not historical COGS.',current=True)
add('production-damage','Production Damaged Items / Waste Evidence','Exceptions & audit',cols('date:Recorded at','outlet:Outlet','item:Article','quantity:Base quantity:quantity','reason:Reason','status:Status','posted:Inventory posted'),'Recorded breakage and kitchen spoilage only; not a dedicated finished-product damage workflow.')
for key,title in [('reservations','POS Reservation Register'),('reservation-seated','POS Seated Reservations'),('reservation-exceptions','POS Cancelled / No-show Reservations')]:
    add(key,title,'Hotel & reservations',cols('date:Booked for','outlet:Outlet','reference:Reservation','guest:Guest','table:Table','party:Party size:integer','status:Status','member:Member number'),'Proposed reservation report titles because reference screenshot labels are cropped. Based on current booking status and booked-for date.')
add('members','Membership List','Membership',cols('number:Membership number','name:Member','active:Active','created:Created at'),'Current property membership master; date and outlet filters do not apply.',current=True)
add('member-attendance','Membership Attendance','Membership',cols('member:Member','outlet:Outlet','in:Check-in','out:Check-out','status:Status'),'Actual visits by check-in date; not inferred from reservations.')
add('member-payments','Membership Payments','Membership',cols('member:Member','reference:Reference','date:Business date','method:Channel','amount:Posted payment UGX:money'),'Verified external membership receipts with posted GL only; date basis is payment business date.')
add('member-debtors','Membership Debtors','Membership',cols('member:Member','plan:Plan','due:Due date','amount:Invoice UGX:money','paid:Paid UGX:money','balance:Outstanding UGX:money','overdue_days:Days overdue:integer'),'As of the To date, includes posted invoices and posted receipts through that date; From date and outlet do not apply.')
add('delivery-client','Delivery Client','Delivery operations',cols('name:Client','phone:Phone','address:Address','created:Registered at'),'Current property delivery clients; dates and outlet do not apply.',current=True)
add('delivery-sales','Delivery Sales','Delivery operations',cols('date:Settlement date','outlet:Outlet','check:Check','client:Client','status:Delivery status','method:Method','gross:Gross UGX:money','tax:Tax UGX:money','net:Net UGX:money'),'Delivered orders with native posted POS settlement; before refunds; not additional revenue.')
add('member-transactions','Membership Client Transactions','Membership',SALE,'Posted native POS settlements linked to a member, including internal-use charges if recorded. Not subscription payments or a complete member account statement.')
add('item-returns','Item-level Returns','Exceptions & audit',cols('date:Request date','outlet:Outlet','check:Check','reference:Return reference','item:Menu item','quantity:Quantity:quantity','amount:Refund UGX:money','status:Status','disposition:Disposition','journal:Journal status'),'Whole original cash-sale lines; no stock recovery. Request date filter; actual payouts separately reported.')

def bounded(query):
    rows=list(query[:LIMIT+1])
    if len(rows)>LIMIT:
        raise ValidationError('More than 5,000 records match. Narrow the filters; no partial totals returned.')
    return rows

class ReportFilters(DateInput):
    outlet=serializers.UUIDField(required=False)
    output_format=serializers.ChoiceField(choices=('json','xlsx','pdf'),default='json')
    def validate(self,attrs):
        if not 0<=(attrs['end']-attrs['start']).days<=366:
            raise ValidationError('Choose a date range of at most 367 days.')
        return attrs

def outlet_filter(query,field,outlet):
    return query.filter(**{field:outlet}) if outlet else query

def native_sales(branch,dates,outlet):
    checks=outlet_filter(scoped_checks(branch).filter(status='settled').filter(
        Q(cash_receipt__business_date__range=dates,cash_receipt__journal__status='posted')|
        Q(account_charge__business_date__range=dates,account_charge__journal__status='posted')|Q(electronic_receipt__business_date__range=dates,electronic_receipt__journal__status='posted')),
        'outlet_id',outlet).select_related('assigned_waiter__user').order_by('created_at','pk')
    rows=[]
    for check in bounded(checks):
        cash,charge=settlement(check)
        electronic=getattr(check,'electronic_receipt',None)
        s=cash or charge or electronic
        if not s or s.journal.status!='posted' or not dates[0]<=s.business_date<=dates[1]:
            continue
        method='cash' if cash else charge.method if charge else 'mixed' if electronic.cash_amount else electronic.evidence.channel
        rows.append(dict(id=str(check.pk),date=s.business_date.isoformat(),outlet=check.outlet.name,
            check=check.reference,reference=cash.receipt_number if cash else charge.reference if charge else electronic.receipt_number,customer=check.customer_name,
            method=method,cashier=employee_name(s.session.cashier)+' ('+s.session.cashier.user.get_username()+')',waiter=employee_name(check.assigned_waiter)+' ('+check.assigned_waiter.user.get_username()+')' if check.assigned_waiter_id else 'Unassigned',
            table=check.table_name,member=bool(check.membership_id),cash_portion=electronic.cash_amount if electronic else cash.gross if cash else ZERO,electronic_channel=electronic.evidence.channel if electronic else '',electronic_portion=electronic.gross-electronic.cash_amount if electronic else ZERO,gross=s.gross,tax=s.tax,net=s.net,cogs=s.cogs,journal=s.journal.status))
    return rows

def aggregate_sales(rows,key):
    grouped=defaultdict(lambda:dict(bills=0,gross=ZERO,tax=ZERO,net=ZERO,cogs=ZERO))
    for row in rows:
        name=key(row)
        target=grouped[name]
        target['bills']+=1
        for field in ('gross','tax','net','cogs'):target[field]+=row[field]
    return [dict(group=name,**values) for name,values in sorted(grouped.items())]

def build_rows(report,branch,dates,outlet):
    sale_groups={'sales-summary':lambda r:r['outlet']+' / '+r['date'],'payment-mode':lambda r:r['method'],
        'cashier-analysis':lambda r:r['cashier'],'waiter-analysis':lambda r:r['waiter'],
        'table-analysis':lambda r:r['outlet']+' / '+r['table'],
        'cashier-daily':lambda r:r['date']+' / '+r['cashier'],'waiter-daily':lambda r:r['date']+' / '+r['waiter']}
    methods=('cash','credit_sale','room_charge','event_charge','meal_plan','house_use','complimentary')
    if report in sale_groups or report in methods or report in ('sales-costing','item-sales','item-analysis','member-transactions','tender-breakdown'):
        all_rows=native_sales(branch,dates,outlet)
        sales=[r for r in all_rows if r['method'] not in INTERNAL]
        if report=='tender-breakdown':
            buckets=defaultdict(lambda:dict(bills=0,gross=ZERO))
            for row in sales:
                parts=[('cash',row['cash_portion']),(row['electronic_channel'],row['electronic_portion'])] if row['electronic_channel'] else [(row['method'],row['gross'])]
                for key,value in parts:
                    if value>0:buckets[key]['bills']+=1;buckets[key]['gross']+=value
            return [dict(group=k,**val) for k,val in sorted(buckets.items())]
        if report in sale_groups:
            # Payment modes retain internal value as separate detail reports, not sales.
            return aggregate_sales(sales,sale_groups[report])
        if report in methods:return [r for r in all_rows if r['method']==report]
        if report=='member-transactions':return [r for r in all_rows if r['member']]
        if report=='sales-costing':return [dict(r,contribution=r['net']-r['cogs']) for r in sales]
        ids=[r['id'] for r in sales]
        q=POSOrderLine.objects.filter(pos_check_id__in=ids,voided_at__isnull=True).select_related('pos_check__outlet').order_by('pk')
        grouped=defaultdict(lambda:dict(quantity=ZERO,value=ZERO,discount=ZERO))
        for line in bounded(q):
            name=(line.pos_check.outlet.name,line.item_name_snapshot)
            g=grouped[name];g['quantity']+=line.quantity;g['value']+=line.line_total;g['discount']+=line.discount_amount
        rows=[dict(outlet=k[0],item=k[1],**v) for k,v in grouped.items()]
        return sorted(rows,key=lambda r:(-r['value'],r['item']) if report=='item-analysis' else (r['outlet'],r['item']))
    checks=outlet_filter(POSCheck.objects.filter(branch_id=branch,outlet__branch_id=branch),'outlet_id',outlet)
    if report in ('phone','card'):
        q=POSElectronicEvidence.objects.filter(pos_check__in=checks,session__branch_id=branch,session__outlet_id=F('pos_check__outlet_id'),business_date__range=dates,channel='mobile_money' if report=='phone' else 'card').select_related('pos_check__outlet').order_by('-business_date','pk')
        return [dict(date=r.business_date.isoformat(),outlet=r.pos_check.outlet.name,check=r.pos_check.reference,reference=r.reference,amount=r.amount,status=r.status) for r in bounded(q)]
    if report in ('bill-transfers','cancelled'):
        actions=('split','merge','transfer_table','transfer_waiter') if report=='bill-transfers' else ('cancel',)
        q=POSBillOperation.objects.filter(source__in=checks,created_at__date__range=dates,action__in=actions).select_related('source__outlet','destination','actor__user').order_by('-created_at','pk')
        rows=[dict(date=r.created_at.isoformat(),outlet=r.source.outlet.name,check=r.source.reference,destination=r.destination.reference if r.destination_id and r.destination.branch_id==branch else '',action=r.action,actor=employee_name(r.actor),reason=r.reason,item='Whole bill') for r in bounded(q)]
        if report=='cancelled':
            q=POSOrderLine.objects.filter(pos_check__in=checks,voided_at__date__range=dates).select_related('pos_check__outlet','voided_by__user').order_by('-voided_at','pk')
            rows.extend(dict(date=r.voided_at.isoformat(),outlet=r.pos_check.outlet.name,check=r.pos_check.reference,item=r.item_name_snapshot,actor=employee_name(r.voided_by) if r.voided_by_id else '',reason=r.void_reason) for r in bounded(q))
        return rows
    if report=='discounts':
        q=POSOrderLine.objects.filter(pos_check__in=checks,created_at__date__range=dates,discount_amount__gt=0,voided_at__isnull=True).select_related('pos_check__outlet').order_by('-created_at','pk')
        return [dict(date=r.created_at.isoformat(),outlet=r.pos_check.outlet.name,check=r.pos_check.reference,item=r.item_name_snapshot,discount=r.discount_amount,status=r.pos_check.status) for r in bounded(q)]
    from apps.hospitality.models import POSItemReturn
    if report=='item-returns':
        q=POSItemReturn.objects.filter(snapshot__receipt__pos_check__in=checks,requested_at__date__range=dates).select_related('snapshot__receipt__pos_check__outlet','journal').order_by('-requested_at','pk')
        return [dict(date=r.requested_at.isoformat(),outlet=r.snapshot.receipt.pos_check.outlet.name,check=r.snapshot.receipt.pos_check.reference,reference=r.reference,item=r.snapshot.name,quantity=r.snapshot.quantity,amount=r.snapshot.gross,status=r.status,disposition=r.disposition,journal=r.journal.status if r.journal_id else '') for r in bounded(q)]
    if report=='refund-payouts':
        q=POSCashReversal.objects.filter(receipt__pos_check__in=checks,status='paid',journal__status='posted',journal__branch_id=branch,journal__business_date__range=dates).select_related('receipt__pos_check__outlet','journal').order_by('journal__business_date','pk')
        rows=[dict(date=r.journal.business_date.isoformat(),outlet=r.receipt.pos_check.outlet.name,check=r.receipt.pos_check.reference,reference=r.reference,amount=r.amount,tax=r.receipt.tax,net=r.receipt.net) for r in bounded(q)]
        q=POSItemReturn.objects.filter(snapshot__receipt__pos_check__in=checks,status='paid',journal__status='posted',journal__branch_id=branch,journal__business_date__range=dates).select_related('snapshot__receipt__pos_check__outlet','journal').order_by('journal__business_date','pk')
        rows.extend(dict(date=r.journal.business_date.isoformat(),outlet=r.snapshot.receipt.pos_check.outlet.name,check=r.snapshot.receipt.pos_check.reference,reference=r.reference,amount=r.snapshot.gross,tax=r.snapshot.tax,net=r.snapshot.gross-r.snapshot.tax) for r in bounded(q))
        if len(rows)>LIMIT:raise ValidationError('More than 5,000 refund payouts match. Narrow the filters.')
        return rows
    if report=='returns':
        q=POSCashReversal.objects.filter(receipt__pos_check__in=checks,requested_at__date__range=dates).select_related('receipt__pos_check__outlet').order_by('-requested_at','pk')
        return [dict(date=r.requested_at.isoformat(),payout=r.paid_at.isoformat() if r.paid_at else '',outlet=r.receipt.pos_check.outlet.name,check=r.receipt.pos_check.reference,reference=r.reference,amount=r.amount,status=r.status,reason=r.reason) for r in bounded(q)]
    if report=='close-day':
        q=outlet_filter(POSDayClosure.objects.filter(outlet__branch_id=branch,business_date__range=dates),'outlet_id',outlet).select_related('outlet').order_by('-business_date','pk')
        return [dict(date=r.business_date.isoformat(),outlet=r.outlet.name,closed=r.closed_at.isoformat(),cash=r.snapshot.get('cash_sales'),electronic=r.snapshot.get('electronic_sales','0.00'),refunds=r.snapshot.get('cash_refunds'),account=r.snapshot.get('account_sales'),variance=r.snapshot.get('cash_variance'),note=r.note) for r in bounded(q)]
    if report=='till-custody':
        q=outlet_filter(CashierSession.objects.filter(branch_id=branch,outlet__branch_id=branch,opened_at__date__range=dates),'outlet_id',outlet).select_related('outlet','cashier__user').order_by('-opened_at','pk')
        rows=[]
        for r in bounded(q):
            v=till_summary(r)
            rows.append(dict(outlet=r.outlet.name,cashier=employee_name(r.cashier),opened=r.opened_at.isoformat(),status=r.status,opening=r.opening_float,sales=v['cash_sales'],refunds=v['cash_refunds'],expected=v['expected_cash'],counted=v['counted_cash'],variance=v['variance']))
        return rows
    recipes=outlet_filter(Recipe.objects.filter(outlet__branch_id=branch),'outlet_id',outlet)
    if report=='menus':
        return [dict(outlet=r.outlet.name,code=r.code,name=r.name,category=getattr(getattr(r,'pos_menu_profile',None),'category',''),price=r.selling_price,status=r.status,hidden='Yes' if getattr(getattr(r,'pos_menu_profile',None),'hidden',False) else 'No') for r in bounded(recipes.select_related('outlet','pos_menu_profile').order_by('outlet__name','name'))]
    if report=='menu-input':
        q=RecipeIngredient.objects.filter(recipe__in=recipes).select_related('recipe__outlet','item','sub_recipe','unit').order_by('recipe__name','pk')
        return [dict(outlet=r.recipe.outlet.name,recipe=r.recipe.name,ingredient=r.item.name if r.item_id else r.sub_recipe.name,quantity=r.quantity,unit=r.unit.name if r.unit_id else 'Yield / base unit',base=r.gross_base_quantity) for r in bounded(q)]
    if report=='menu-cost':
        rows=[]
        for r in bounded(recipes.filter(status='published').select_related('outlet').order_by('outlet__name','name')):
            cost=None;status='Missing cost'
            try:
                demand=expand_recipe_demand(r,Decimal('1'))
                prices=dict(InventoryBalance.objects.filter(store=r.outlet,item_id__in=demand).values_list('item_id','weighted_average_cost'))
                if demand and all(prices.get(i,ZERO)>0 for i in demand):
                    cost=sum((qty*prices[i] for i,qty in demand.items()),ZERO).quantize(Decimal('.01'));status='Complete current WAC'
            except DjangoValidationError:
                status='Invalid recipe configuration'
            rows.append(dict(outlet=r.outlet.name,recipe=r.name,yield_quantity=r.yield_quantity,price=r.selling_price,cost=cost,status=status))
            rows[-1]['yield']=r.yield_quantity
        return rows
    if report=='production-damage':
        q=outlet_filter(WasteRecord.objects.filter(outlet__branch_id=branch,created_at__date__range=dates,reason_code__in=('broken_service','prep_spoilage')),'outlet_id',outlet).select_related('outlet','item').order_by('-created_at','pk')
        return [dict(date=r.created_at.isoformat(),outlet=r.outlet.name,item=r.item.name,quantity=r.base_quantity,reason=r.get_reason_code_display(),status=r.status,posted='Yes' if r.inventory_changes_applied else 'No') for r in bounded(q)]
    if report.startswith('reservation'):
        q=outlet_filter(POSReservation.objects.filter(branch_id=branch,outlet__branch_id=branch,booked_for__date__range=dates),'outlet_id',outlet)
        if report=='reservation-seated':q=q.filter(status='seated')
        if report=='reservation-exceptions':q=q.filter(status__in=('cancelled','no_show'))
        return [dict(date=r.booked_for.isoformat(),outlet=r.outlet.name,reference=r.reference,guest=r.guest_name,table=r.table.code if r.table_id else '',party=r.party_size,status=r.status,member=r.membership.membership_number if r.membership_id and r.membership.branch_id==branch else '') for r in bounded(q.select_related('outlet','table','membership').order_by('booked_for','pk'))]
    if report in ('member-attendance','member-payments','member-debtors','delivery-client','delivery-sales'):
        from apps.hospitality.models import MemberVisit, MembershipInvoice, MembershipReceipt, DeliveryClient, DeliveryOrder
        from apps.hospitality.member_delivery import member_label,paid_amount
        if report=='member-attendance':
            q=outlet_filter(MemberVisit.objects.filter(member__branch_id=branch,outlet__branch_id=branch,checked_in__date__range=dates),'outlet_id',outlet).select_related('member__customer','outlet').order_by('-checked_in','pk')
            return [dict(member=member_label(r.member),outlet=r.outlet.name,**{'in':r.checked_in.isoformat(),'out':r.checked_out.isoformat() if r.checked_out else None},status='Checked out' if r.checked_out else 'Present') for r in bounded(q)]
        if report=='member-payments':
            q=MembershipReceipt.objects.filter(branch_id=branch,invoice__member__branch_id=branch,journal__branch_id=branch,journal__status='posted',journal__business_date__range=dates).select_related('invoice__member__customer','journal').order_by('journal__business_date','pk')
            return [dict(member=member_label(r.invoice.member),reference=r.reference,date=r.journal.business_date.isoformat(),method=r.method,amount=r.amount) for r in bounded(q)]
        if report=='member-debtors':
            q=MembershipInvoice.objects.filter(member__branch_id=branch,journal__branch_id=branch,journal__status='posted',journal__business_date__lte=dates[1]).select_related('member__customer').order_by('due','pk')
            rows=[]
            for r in bounded(q):
                paid=paid_amount(r,dates[1]);balance=r.amount-paid
                if balance>0:rows.append(dict(member=member_label(r.member),plan=r.plan_name,due=r.due.isoformat(),amount=r.amount,paid=paid,balance=balance,overdue_days=max(0,(dates[1]-r.due).days)))
            return rows
        if report=='delivery-client':
            return [dict(name=r.name,phone=r.phone,address=r.address,created=r.created_at.isoformat()) for r in bounded(DeliveryClient.objects.filter(branch_id=branch).order_by('name','pk'))]
        sales={r['id']:r for r in native_sales(branch,dates,outlet) if r['method'] in ('cash','credit_sale')}
        q=DeliveryOrder.objects.filter(pos_check_id__in=sales.keys(),client__branch_id=branch,status='delivered').select_related('client').order_by('created_at','pk')
        return [dict(sales[str(r.pos_check_id)],client=r.client.name,status=r.status) for r in bounded(q)]
    if report=='members':
        return [dict(number=r.membership_number,name=r.customer.name,active='Yes' if r.is_active else 'No',created=r.created_at.isoformat()) for r in bounded(POSMembership.objects.filter(branch_id=branch).select_related('customer').order_by('membership_number'))]
    raise NotFound('Unknown report.')

def present(meta,rows):
    result=[{key:(str(row.get(key)) if isinstance(row.get(key),Decimal) else row.get(key)) for key,_,_ in meta['columns']} for row in rows]
    for source,target in zip(rows,result):
        if source.get('id'):target['check_id']=source['id']
    return result

def report_totals(meta,rows):
    # Do not add quantities across different items or current catalogue prices.
    keys={'sales-summary','payment-mode','tender-breakdown','cashier-analysis','waiter-analysis','table-analysis','cashier-daily','waiter-daily','cash','credit_sale','room_charge','event_charge','meal_plan','house_use','complimentary','sales-costing','refund-payouts','item-sales','item-analysis','member-transactions','member-payments','member-debtors','delivery-sales'}
    if not rows or meta['id'] not in keys:return {}
    return {key:str(sum((Decimal(str(r[key])) for r in rows),ZERO)) for key,_,kind in meta['columns'] if (kind=='money' or key=='bills') and all(r.get(key) is not None for r in rows)}

def export_report(meta,rows,scope,fmt):
    output=BytesIO()
    columns=meta['columns']
    heading=meta['title']
    totals=report_totals(meta,rows)
    if fmt=='xlsx':
        from openpyxl import Workbook
        from openpyxl.styles import Font,PatternFill,Alignment
        from openpyxl.utils import get_column_letter
        book=Workbook();sheet=book.active;sheet.title='POS report'
        for value in (heading,scope,meta['notice']):
            sheet.append([value]);sheet.cell(sheet.max_row,1).data_type='s'
        sheet.append([label for _,label,_ in columns])
        for cell in sheet[4]:
            cell.font=Font(bold=True,color='FFFFFF');cell.fill=PatternFill('solid',fgColor='173B32')
        for row in rows:
            row_index=sheet.max_row+1
            for i,(key,_,kind) in enumerate(columns,1):
                cell=sheet.cell(row_index,i);value=row.get(key)
                if value is not None and kind!='text':
                    cell.value=Decimal(str(value))
                    cell.number_format='#,##0.0000' if kind=='quantity' else '#,##0' if kind=='integer' else '#,##0.00'
                elif value is not None:
                    cell.value=str(value);cell.data_type='s'
        if totals:
            row_index=sheet.max_row+1
            sheet.cell(row_index,1,'TOTAL').font=Font(bold=True)
            for i,(key,_,kind) in enumerate(columns,1):
                if key in totals:
                    cell=sheet.cell(row_index,i,Decimal(totals[key]));cell.font=Font(bold=True);cell.number_format='#,##0' if kind=='integer' else '#,##0.00'
        for i,(_,label,kind) in enumerate(columns,1):
            sheet.column_dimensions[get_column_letter(i)].width=max(16,min(36,len(label)+5 if kind!='text' else 27))
        sheet.freeze_panes='A5';sheet.auto_filter.ref=f'A4:{get_column_letter(len(columns))}{sheet.max_row}'
        book.save(output);mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    else:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4,landscape
        from reportlab.lib.styles import getSampleStyleSheet,ParagraphStyle
        from reportlab.platypus import SimpleDocTemplate,Paragraph,Table,TableStyle,Spacer
        styles=getSampleStyleSheet();doc=SimpleDocTemplate(output,pagesize=landscape(A4),leftMargin=24,rightMargin=24,topMargin=24,bottomMargin=24)
        normal=ParagraphStyle('cell',fontSize=7,leading=9,wordWrap='CJK')
        head=ParagraphStyle('head',parent=normal,textColor=colors.white,fontName='Helvetica-Bold')
        numeric=ParagraphStyle('numeric',parent=normal,alignment=2)
        story=[Paragraph(escape(heading),styles['Title']),Paragraph(escape(scope),styles['Normal']),Paragraph(escape(meta['notice']),styles['Normal']),Spacer(1,10)]
        data=[[Paragraph(escape(label),head) for _,label,_ in columns]]
        for row in rows:
            line=[]
            for key,_,kind in columns:
                value=row.get(key)
                rendered='—' if value is None else str(value) if kind=='text' else format(Decimal(str(value)),',.4f' if kind=='quantity' else ',.0f' if kind=='integer' else ',.2f')
                line.append(Paragraph(escape(rendered),normal if kind=='text' else numeric))
            data.append(line)
        if totals:
            data.append([Paragraph('TOTAL' if i==0 else escape(format(Decimal(totals[key]),',.0f' if kind=='integer' else ',.2f')) if key in totals else '',numeric if key in totals else normal) for i,(key,_,kind) in enumerate(columns)])
        if not rows:data.append([Paragraph('No matching records',normal)]+['']*(len(columns)-1))
        table=Table(data,colWidths=[doc.width/len(columns)]*len(columns),repeatRows=1)
        table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#173B32')),('GRID',(0,0),(-1,-1),.25,colors.lightgrey),('VALIGN',(0,0),(-1,-1),'TOP'),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#F1F5F3')])]))
        story.append(table);doc.build(story);mime='application/pdf'
    response=HttpResponse(output.getvalue(),content_type=mime)
    response['Content-Disposition']=f'attachment; filename="pos-{meta["id"]}.{fmt}"'
    response['Cache-Control']='no-store'
    return response

PRIVATE_REPORTS={'member-payments','member-debtors','delivery-client'}
def report_permitted(user,report_id):
    return report_id not in PRIVATE_REPORTS or user.groups.filter(name__in=('Financial Manager','General Manager')).exists()

class POSReportCatalogue(FinancialBase):
    def get(self,request):
        branch=self.scope(request)['branch_id']
        if request.user.is_superuser:raise PermissionDenied('Operational finance role required.')
        outlets=StoreLocation.objects.filter(branch_id=branch).order_by('name').values('id','name')
        result=Response({'reports':[meta for key,meta in CATALOG.items() if report_permitted(request.user,key)],'outlets':[dict(id=str(x['id']),name=x['name']) for x in outlets]})
        result['Cache-Control']='no-store';return result

class POSReportData(FinancialBase):
    def get(self,request,report_id):
        branch=self.scope(request)['branch_id']
        if request.user.is_superuser:raise PermissionDenied('Operational finance role required.')
        meta=CATALOG.get(report_id)
        if not meta:raise NotFound('Unknown report.')
        if not report_permitted(request.user,report_id):raise PermissionDenied('Finance or management role required for this report.')
        if not meta['available']:raise ValidationError(meta['notice'])
        form=ReportFilters(data=request.query_params);form.is_valid(raise_exception=True);v=form.validated_data
        outlet=v.get('outlet');outlet_name='All property outlets'
        if outlet:
            selected=StoreLocation.objects.filter(pk=outlet,branch_id=branch).first()
            if not selected:raise PermissionDenied('Outlet outside assigned property.')
            outlet_name=selected.name
        if report_id in ('members','member-payments','member-debtors','delivery-client'):
            outlet=None;outlet_name='Whole property'
        dates=(v['start'],v['end'])
        rows=present(meta,build_rows(report_id,branch,dates,outlet))
        scope=f'{request.user.employee_profile.branch} | {outlet_name} | '+('Current records' if meta['current'] else f'As of {dates[1]}' if report_id=='member-debtors' else f'{dates[0]} to {dates[1]}')
        if v['output_format']!='json':return export_report(meta,rows,scope,v['output_format'])
        result=Response({'report':meta,'scope':scope,'rows':rows,'totals':report_totals(meta,rows)})
        result['Cache-Control']='no-store';return result
