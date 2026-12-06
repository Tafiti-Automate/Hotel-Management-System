"""Add busy hotel activity and balanced demo GL entries to the reset dataset.

Never run on real books. Uses existing finance role actors, no role changes,
external transactions or provider calls. All new records are synthetic.
"""
import calendar
import random
from collections import defaultdict
from datetime import date,timedelta
from decimal import Decimal, ROUND_HALF_UP
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand,CommandError
from django.db import transaction
from django.utils import timezone
from apps.audit_logs.models import AuditLog
from apps.audit_logs.services import record_audit
from apps.departments.models import Branch
from apps.organization.models import Hotel
from apps.customers.models import Customer
from apps.finance.models import CashFlow, Expense, PaymentMethod, SupplierInvoice, SupplierPayment
from apps.finance.ledger_models import LedgerAccount, LedgerJournal
from apps.finance.ledger_service import create_account, prepare_journal, approve_journal, post_journal, posted_statements
from apps.hospitality.models import Reservation
from apps.inventory.models import InventoryBalance, StockLedger, Item, StoreLocation
from apps.materials_control.models import FiscalPeriod
from apps.sales.models import Sale, SaleItem
from core.constants.choices import CashFlowType

D=Decimal
ZERO=D("0.00")
KEY="demo_month_enriched_v1"
PRICES={"HIST-WATER-500":1500,"HIST-SODA-300":2500,"HIST-BEER-500":6000,"HIST-BREAKFAST":25000,"HIST-DINNER":45000}
ACCOUNTS=[
 ("1000","Demo cash and bank","asset","Cash and cash equivalents",True),
 ("1100","Demo trade receivables","asset","Trade receivables",False),
 ("1200","Demo inventory","asset","Inventory",False),
 ("2000","Demo supplier payables","liability","Trade payables",False),
 ("3000","Demo opening capital","equity","Capital",False),
 ("4000","Food sales","revenue","Food revenue",False),
 ("4010","Beverage sales","revenue","Beverage revenue",False),
 ("4020","Accommodation","revenue","Room revenue",False),
 ("5000","Food and beverage cost","expense","Cost of sales (simulated)",False),
 ("5010","Departmental consumption","expense","Departmental consumption (simulated)",False),
 ("5100","Operating expenses","expense","Operating expenses",False),
]
def money(v):
    return D(v).quantize(D(".01"),rounding=ROUND_HALF_UP)

class Command(BaseCommand):
    help="Add linked demo sales and financial statements to an existing reset_demo_month dataset. Dry run by default."
    def add_arguments(self,p):
        p.add_argument("--execute",action="store_true")
        p.add_argument("--confirm",default="")
        p.add_argument("--target-hotel",default="")
    @transaction.atomic
    def handle(self,*args,**o):
        hotels=list(Hotel.objects.all()[:2])
        if len(hotels)!=1:
            raise CommandError("Exactly one demo hotel is required.")
        hotel=hotels[0]
        branch=Branch.objects.select_for_update().get(hotel=hotel)
        marker=AuditLog.objects.filter(action="demo_month_seeded",entity_type="DemoDataset",entity_id=str(hotel.pk)).order_by("-created_at").first()
        if marker is None or marker.metadata.get("synthetic") is not True:
            raise CommandError("No matching synthetic reset marker. Refusing to add simulated accounting to an unverified database.")
        if AuditLog.objects.filter(action=KEY,entity_id=str(hotel.pk)).exists():
            self.stdout.write("Demo enrichment already complete. No duplicate records.")
            return
        if LedgerJournal.objects.filter(branch=branch).exists() or LedgerAccount.objects.filter(branch=branch).exists():
            raise CommandError("Existing accounting data found; refusing to overwrite or mix journals.")
        start=date.fromisoformat(marker.metadata["start"])
        end=date.fromisoformat(marker.metadata["end"])
        if not 21<=(end-start).days+1<=31 or end>timezone.localdate():
            raise CommandError("Invalid demo dates.")
        users=get_user_model().objects.filter(is_active=True,employee_profile__is_active=True,employee_profile__branch=branch)
        actors={role:users.filter(groups__name=role).order_by("pk").first() for role in ("Cost Controller","Financial Manager","General Manager")}
        if any(u is None for u in actors.values()) or len({u.pk for u in actors.values()})!=3:
            raise CommandError("Three distinct active assigned users required: Cost Controller, Financial Manager and General Manager.")
        cc,fm,gm=(actors[x] for x in ("Cost Controller","Financial Manager","General Manager"))
        store=StoreLocation.objects.get(branch=branch,name="Main Store")
        sales=Sale.objects.filter(store__branch=branch)
        expenses=Expense.objects.filter(store__branch=branch)
        invoices=SupplierInvoice.objects.filter(purchase_order__requisition__branch=branch)
        if sales.exclude(receipt_no__startswith="HIST-").exists() or expenses.exclude(reference__startswith="HIST-").exists() or invoices.exclude(invoice_number__startswith="HIST-").exists():
            raise CommandError("Non-demo operations detected. Refusing to mix demonstration accounting with new operational records.")
        opening_rows=list(StockLedger.objects.filter(store=store,note="DEMO: simulated opening inventory.").select_related("item"))
        if {r.item.sku for r in opening_rows}!=set(PRICES):
            raise CommandError("Required simulated opening stock evidence missing.")
        costs={r.item_id:r.unit_cost_snapshot for r in opening_rows}
        items=list(Item.objects.filter(sku__in=PRICES).order_by("sku"))
        if len(items)!=5 or any(v is None or v<=0 for v in costs.values()):
            raise CommandError("Demo item cost evidence incomplete.")
        self.stdout.write(f"Demo hotel {hotel.name}: {start} to {end}; existing sales={sales.count()}; add 12 sales per day, posted internal GL and simulated room revenue.")
        if not o["execute"]:
            self.stdout.write("PREVIEW ONLY. No records changed.")
            return
        if o["confirm"]!="ENRICH-SYNTHETIC-DEMO" or o["target_hotel"]!=hotel.name:
            raise CommandError("Exact hotel name and --confirm ENRICH-SYNTHETIC-DEMO required.")
        opening=start-timedelta(days=1)
        period_start=opening.replace(day=1)
        if not FiscalPeriod.objects.filter(branch=branch,start_date__lte=opening,end_date__gte=opening).exists():
            period=FiscalPeriod(branch=branch,name=period_start.strftime("Demo %B %Y"),start_date=period_start,end_date=period_start.replace(day=calendar.monthrange(period_start.year,period_start.month)[1]),created_by=fm)
            period.full_clean();period.save()
        for code,name,kind,group,cash in ACCOUNTS:
            create_account(actor=fm,branch_id=branch.pk,code=code,name=name,kind=kind,report_group=group,is_cash=cash)
        def post(key,day,rows,activity="",is_opening=False,evidence=""):
            rows=[(code,money(debit),money(credit)) for code,debit,credit in rows if debit or credit]
            if not rows:return
            journal=prepare_journal(actor=cc,branch_id=branch.pk,source_key="DEMO:"+key,business_date=day,
                evidence="SYNTHETIC DEMONSTRATION ONLY. "+evidence,lines=rows,is_opening=is_opening,cash_activity=activity)
            approve_journal(actor=gm,branch_id=branch.pk,journal_id=journal.pk)
            post_journal(actor=fm,branch_id=branch.pk,journal_id=journal.pk)
        opening_stock=money(sum((r.total_cost_snapshot for r in opening_rows),ZERO))
        opening_cash=D("50000000.00")
        post("OPENING",opening,[("1000",opening_cash,ZERO),("1200",opening_stock,ZERO),("3000",ZERO,opening_cash+opening_stock)],is_opening=True,evidence="Scenario opening cash UGX 50m and seeded opening inventory. Not a verified real bank balance.")
        rng=random.Random(20261206)
        guests=list(Customer.objects.filter(email__endswith="@example.invalid").order_by("pk"))
        methods=list(PaymentMethod.objects.filter(is_active=True,name__in=["Cash","MTN Mobile Money","Visa/Mastercard"]).order_by("pk"))
        if not guests or not methods:raise CommandError("Demo guests or payment methods missing.")
        for offset in range((end-start).days+1):
            day=start+timedelta(days=offset)
            for seq in range(12):
                sale=Sale.objects.create(receipt_no=f"DEMO-BUSY-{day:%Y%m%d}-{seq+1:02d}",customer=rng.choice(guests),store=store,sale_date=day,
                    payment_method=rng.choice(methods),recorded_by=cc.employee_profile,note="SYNTHETIC demonstration counter sale; no external payment.",created_by=cc)
                for item in rng.sample(items,2):
                    SaleItem.objects.create(sale=sale,item=item,unit=item.base_unit,quantity=D(rng.choice([1,1,2])),unit_price=D(PRICES[item.sku]),created_by=cc)
                sale.refresh_from_db()
                sale.amount_paid=money(sale.total_amount*(D(".6") if seq==11 else D("1")))
                sale.save()
                sale.complete_sale()
                CashFlow.objects.filter(reference=sale.receipt_no,store=store).update(date=day)
        # Aggregate real synthetic source records by business day, not insertion timestamp.
        for offset in range((end-start).days+1):
            day=start+timedelta(days=offset)
            totals=defaultdict(lambda:ZERO)
            day_sales=Sale.objects.filter(store=store,sale_date=day,inventory_changes_applied=True,is_cancelled=False).prefetch_related("items__item")
            for sale in day_sales:
                totals["cash"]+=sale.amount_paid
                totals["ar"]+=sale.balance
                for line in sale.items.all():
                    totals["food" if line.item.sku in ("HIST-BREAKFAST","HIST-DINNER") else "beverage"]+=money(line.line_total)
                    totals["cost"]+=money(line.base_quantity*costs[line.item_id])
            if totals["cash"] or totals["ar"]:
                post("SALES:"+str(day),day,[("1000",totals["cash"],ZERO),("1100",totals["ar"],ZERO),("4000",ZERO,totals["food"]),("4010",ZERO,totals["beverage"])],"operating" if totals["cash"] else "",evidence=f"{day_sales.count()} completed synthetic Sale records; paid amounts are simulated.")
                post("COGS:"+str(day),day,[("5000",totals["cost"],ZERO),("1200",ZERO,totals["cost"])],evidence="Synthetic cost using original scenario acquisition cost; legacy sales have no transaction cost snapshot.")
            stays=Reservation.objects.filter(branch=branch,status__in=[Reservation.STATUS_CHECKED_IN,Reservation.STATUS_CHECKED_OUT],arrival_date__lte=day,departure_date__gt=day).select_related("room__room_type")
            room_revenue=sum((D({"STD":180000,"DLX":250000,"SUI":350000}.get(r.room.room_type.code,180000)) for r in stays if r.room_id),ZERO)
            if room_revenue:
                ref="DEMO-ROOM-"+day.isoformat()
                flow=CashFlow.objects.create(store=store,amount=room_revenue,transaction_type=CashFlowType.INFLOW,reference=ref,payment_method=methods[0],note="Synthetic room-night scenario receipt; not a real guest payment.",created_by=cc)
                CashFlow.objects.filter(pk=flow.pk).update(date=day)
                post("ROOM:"+str(day),day,[("1000",room_revenue,ZERO),("4020",ZERO,room_revenue)],"operating",evidence="Simulated daily room receipts based on seeded occupied nights; no native folio settlement.")
            for expense in expenses.filter(date=day):
                post("EXP:"+str(expense.pk),day,[("5100",expense.amount,ZERO),("1000",ZERO,expense.amount)],"operating",evidence=f"Demo expense {expense.reference}.")
            for inv in invoices.filter(invoice_date=day,status__in=[SupplierInvoice.STATUS_APPROVED,SupplierInvoice.STATUS_PARTIALLY_PAID,SupplierInvoice.STATUS_PAID]):
                post("INV:"+str(inv.pk),day,[("1200",inv.total_amount,ZERO),("2000",ZERO,inv.total_amount)],evidence=f"Demo supplier invoice {inv.invoice_number}; gross purchase value.")
            for pay in SupplierPayment.objects.filter(invoice__in=invoices,payment_date=day,status=SupplierPayment.STATUS_POSTED):
                post("PAY:"+str(pay.pk),day,[("2000",pay.amount,ZERO),("1000",ZERO,pay.amount)],"operating",evidence=f"Simulated supplier settlement {pay.reference}; no bank execution.")
        # Remaining stock issues, returns and positive/negative adjustments are
        # period-end demo cost entries, not independently reconciled GL valuation.
        for movement in StockLedger.objects.filter(store__branch=branch,reference_type__in=["stock_issue","store_return","stock_adjustment","stock_count"]).exclude(pk__in=[r.pk for r in opening_rows]):
            unit=movement.unit_cost_snapshot or costs.get(movement.item_id)
            if not unit:continue
            amount=money((movement.quantity_in or movement.quantity_out)*unit)
            if amount<=0:continue
            rows=[("1200",amount,ZERO),("5010",ZERO,amount)] if movement.quantity_in else [("5010",amount,ZERO),("1200",ZERO,amount)]
            post("STOCK:"+str(movement.pk),end,rows,evidence="Demo period-end stock movement; valuation from recorded snapshot or original scenario cost.")
        for day in (start,end.replace(day=1)):
            if day<start:continue
            result=posted_statements(actor=cc,branch_id=branch.pk,start=day,end=end)
            if result["balance_sheet"]["difference"] or result["cash_flow_direct"]["difference"] or result["cash_flow_indirect"]["cash_reconciliation_difference"]:
                raise CommandError("Demo accounting statements failed arithmetic reconciliation. Transaction rolled back.")
        record_audit(actor=cc,action=KEY,entity_type="DemoDataset",entity_id=str(hotel.pk),metadata={"synthetic":True,"start":str(start),"end":str(end)})
        self.stdout.write(self.style.SUCCESS(f"Demo enrichment completed: {Sale.objects.filter(store=store).count()} sales; {LedgerJournal.objects.filter(branch=branch,status='posted').count()} posted journals. Statements reconcile arithmetically; external and stock valuation reconciliation are not certified."))
