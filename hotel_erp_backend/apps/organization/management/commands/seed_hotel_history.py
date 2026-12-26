"""Isolated synthetic hotel purchasing, stores and GL history; never live books."""
import json
import random
import uuid
from collections import defaultdict
from datetime import datetime, time, timedelta
from decimal import Decimal as D
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q, Sum
from django.test import override_settings
from django.utils import timezone

from apps.audit_logs.models import AuditLog
from apps.audit_logs.services import record_audit
from apps.departments.models import Branch, Department
from apps.employees.models import Employee
from apps.finance.ledger_models import LedgerAccount, LedgerJournal, LedgerLine, OperationalAccountMapping
from apps.finance.ledger_service import approve_journal, post_journal, prepare_journal
from apps.finance.models import CashFlow, Expense, SupplierInvoice, SupplierInvoiceItem
from apps.inventory.models import (Category, InventoryBalance, InventoryBatch, Item, RetailOffer,
    StockLedger, StoreLocation, StoreRequisition, StoreRequisitionItem, StockIssue, StockIssueItem,
    StockCount, StockAdjustment, StockTransfer, StoreReturn, SupplierItemPrice, UnitOfMeasure)
from apps.materials_control.models import FiscalPeriod
from apps.organization.management.commands.bootstrap_tenant import lock_database
from apps.organization.tenant_binding import verified
from apps.procurement.models import (GoodsInspection, GoodsInspectionItem, GoodsReceiptItem,
    GoodsReceiptNote, PurchaseOrder, PurchaseOrderItem, PurchaseRequisition, RequisitionItem,
    VendorQuotation, VendorQuotationItem)
from apps.sales.models import Sale, RetailTill
from apps.hospitality.models import Reservation, POSCheck, GuestFolio, HotelNightAudit, Room, RoomType, PropertyGuest, HousekeepingTask, MaintenanceWorkOrder, LaundryBatch, FacilityBooking, MinibarObservation
from apps.vendors.models import Supplier
from core.combined_workspace import branch_sector
from core.constants.choices import (GoodsInspectionStatus, ItemBusinessType, LedgerReferenceType,
    POStatus, PRStatus, ProcurementSource, RequisitionType, StoreRequisitionStatus)

ACTION = 'hotel_inventory_history_seeded'
PREFIX = 'HTL-H-'
EVIDENCE = 'Synthetic historical operating records for isolated evaluation; no physical goods, money, tax invoice or supplier authorization.'
ZERO = D('0.00')
# Each entry is a distinct purchasable presentation with its own base unit and
# illustrative constant UGX acquisition cost (not a current market quotation).
CATALOGUE = {
    'Hotel Main Store': ('General stores', [
        ('A4 office paper ream', 'ream', 24000), ('Ballpoint pen', 'piece', 800),
        ('Receipt paper 80mm roll', 'roll', 4500), ('Packing tape roll', 'roll', 5500),
        ('Hand wash 5L', 'can', 27000), ('Disinfectant 5L', 'can', 36000),
        ('Garbage bags 20 pack', 'pack', 12500), ('Disposable gloves 100 pack', 'box', 28000),
        ('Paper napkins 100 pack', 'pack', 4500), ('Broom', 'piece', 12000),
        ('Mop head', 'piece', 15000), ('Microfibre cloth', 'piece', 5000),
    ]),
    'Hotel Kitchen Store': ('Kitchen supplies', [
        ('Rice 1kg', 'kg', 4200), ('Wheat flour 1kg', 'kg', 3200),
        ('Maize flour 1kg', 'kg', 2600), ('Cooking oil 1L', 'litre', 6500),
        ('Sugar 1kg', 'kg', 4200), ('Dry beans 1kg', 'kg', 4300),
        ('Salt 1kg', 'kg', 1700), ('Tomato paste 400g', 'tin', 5200),
        ('Spaghetti 500g', 'pack', 3200), ('Black pepper 100g', 'pack', 8500),
        ('Tea leaves 500g', 'pack', 12000), ('Instant coffee 200g', 'jar', 22000),
        ('Oats 500g', 'pack', 7000), ('Canned chickpeas 400g', 'tin', 6500),
    ]),
    'Hotel Bar Store': ('Bar supplies', [
        ('Mineral water 500ml', 'bottle', 750), ('Mineral water 1.5L', 'bottle', 1800),
        ('Cola 330ml', 'bottle', 1500), ('Orange soda 330ml', 'bottle', 1500),
        ('Tonic water 300ml', 'bottle', 2100), ('Ginger ale 300ml', 'bottle', 2100),
        ('Mango juice 1L', 'carton', 4500), ('Pineapple juice 1L', 'carton', 4500),
        ('Sparkling water 750ml', 'bottle', 5500), ('Cocktail syrup 750ml', 'bottle', 21000),
        ('Drinking straws 100 pack', 'pack', 7000), ('Coasters 50 pack', 'pack', 9000),
    ]),
    'Hotel Housekeeping Store': ('Housekeeping supplies', [
        ('Guest bath soap 30g', 'piece', 450), ('Guest shampoo 30ml', 'bottle', 600),
        ('Guest shower gel 30ml', 'bottle', 600), ('Toilet tissue roll', 'roll', 1800),
        ('Facial tissue box', 'box', 4200), ('Toothbrush guest kit', 'piece', 2200),
        ('Shower cap', 'piece', 350), ('Shoe polish sponge', 'piece', 1500),
        ('Laundry bag', 'piece', 1200), ('Room fragrance 300ml', 'can', 11000),
        ('Bathroom cleaner 1L', 'bottle', 9500), ('Glass cleaner 1L', 'bottle', 8500),
    ]),
    'Hotel Laundry Store': ('Laundry supplies', [
        ('Laundry detergent 1kg', 'kg', 8000), ('Fabric conditioner 1L', 'litre', 7000),
        ('Oxygen bleach 1kg', 'kg', 14500), ('Stain remover 1L', 'litre', 16000),
        ('Laundry starch 1kg', 'kg', 12000), ('Pressing cloth', 'piece', 10000),
        ('Laundry tag 100 pack', 'pack', 8000), ('Ironing spray 500ml', 'bottle', 12000),
        ('Laundry mesh bag', 'piece', 18000), ('Clothes hanger', 'piece', 2000),
    ]),
    'Hotel Engineering Store': ('Engineering supplies', [
        ('LED bulb 9W', 'piece', 12000), ('Electrical insulation tape', 'roll', 3500),
        ('PVC elbow 25mm', 'piece', 2000), ('PTFE thread seal tape', 'roll', 2000),
        ('Rubber tap washer', 'piece', 1000), ('Silicone sealant 280ml', 'tube', 18000),
        ('Cable ties 100 pack', 'pack', 12000), ('Wall plug 50 pack', 'pack', 8000),
        ('Door stop', 'piece', 6500), ('AA batteries 4 pack', 'pack', 8500),
        ('Lubricant spray 400ml', 'can', 22000), ('Paint brush 2 inch', 'piece', 10000),
    ]),
}
SUPPLIER_STEMS = ('Acacia Ridge', 'Kavule Valley', 'Mirembe Grove')
ACCOUNTS = (('cash', 'Cash on hand', 'asset', True, 'Current assets'),
    ('inventory', 'Hotel supplies inventory', 'asset', False, 'Current assets'),
    ('payable', 'Trade payables', 'liability', False, 'Current liabilities'),
    ('equity', 'Opening capital', 'equity', False, 'Equity'),
    ('consumption', 'Department supplies consumed', 'expense', False, 'Operating expenses'))


def instant(day, hour):
    return timezone.make_aware(datetime.combine(day, time(hour)))


class Command(BaseCommand):
    help = 'Preview or generate reconciled synthetic hotel procurement and inventory history in an isolated combined tenant.'

    def add_arguments(self, parser):
        parser.add_argument('--tenant-id', required=True)
        parser.add_argument('--branch-id', required=True)
        parser.add_argument('--days', type=int, default=60)
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument('--apply', action='store_true')
        mode.add_argument('--rehearse', action='store_true', help='Run complete import then roll it back.')
        parser.add_argument('--confirm-synthetic', action='store_true')
        parser.add_argument('--confirm-isolated', action='store_true', help='Confirm backed-up evaluation installation, with application activity paused and no genuine books.')

    def handle(self, *args, **options):
        days = options['days']
        if not 1 <= days <= 90:
            raise CommandError('Choose 1–90 completed business days.')
        if getattr(settings, 'AXIS_DEPLOYMENT_PROFILE', '') != 'combined':
            raise CommandError('Requires a combined deployment.')
        try:
            tenant_id, branch_id = uuid.UUID(options['tenant_id']), uuid.UUID(options['branch_id'])
        except (ValueError, TypeError) as error:
            raise CommandError('Valid tenant and branch UUIDs required.') from error
        write = options['apply'] or options['rehearse']
        if write and not (options['confirm_synthetic'] and options['confirm_isolated']):
            raise CommandError('Both --confirm-synthetic and --confirm-isolated required for evaluation history.')
        end = timezone.localdate() - timedelta(days=1)
        start = end - timedelta(days=days-1)
        real_now = timezone.now
        original_save = AuditLog.save

        def audited_save(entry, *args, **kwargs):
            entry.metadata = {**entry.metadata, 'synthetic': True,
                              'historical_business_time': timezone.now().isoformat()}
            with patch('django.utils.timezone.now', real_now):
                return original_save(entry, *args, **kwargs)

        with transaction.atomic():
            if write:
                lock_database()
            marker = verified()
            if marker.tenant_id != tenant_id or branch_sector(branch_id) != 'hospitality':
                raise CommandError('Tenant mismatch or target is not a registered hospitality branch.')
            branches = Branch.objects.filter(pk=branch_id, hotel_id=marker.initial_company_id, is_active=True)
            branch = (branches.select_for_update() if write else branches).first()
            if not branch or branch.name != 'Hotel' or branch.hotel.currency != 'UGX':
                raise CommandError('Expected the active UGX Hotel branch in the bound company.')
            if AuditLog.objects.filter(action=ACTION, entity_id=str(branch.pk), metadata__synthetic=True).exists():
                self.stdout.write('Hotel inventory history already exists; no changes.')
                return
            self.check_empty(branch)
            plan = {'branch': branch.name, 'start': str(start), 'end': str(end), 'days': days,
                'products': sum(len(spec[1]) for spec in CATALOGUE.values()),
                'stores': len(CATALOGUE), 'suppliers': len(CATALOGUE)*len(SUPPLIER_STEMS),
                'deliveries': len(CATALOGUE)+2*(days-1), 'synthetic': True,
                'scope': 'inventory, procurement, departmental issues, matched unpaid invoices and GL'}
            if not write:
                self.stdout.write(json.dumps({'preview_only': True, **plan}, indent=2))
                return
            with patch.object(AuditLog, 'save', audited_save), override_settings(
                EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'):
                data = self.populate(branch, marker, start, end, plan)
            record_audit(action=ACTION, entity_type='departments.Branch', entity_id=str(branch.pk),
                         metadata=data)
            if options['rehearse']:
                transaction.set_rollback(True)
        self.stdout.write(self.style.SUCCESS('HOTEL HISTORY REHEARSAL PASSED (ROLLED BACK)' if options['rehearse']
                                             else 'HOTEL INVENTORY HISTORY CREATED AND RECONCILED'))
        self.stdout.write(json.dumps(data, indent=2))

    def check_empty(self, branch):
        stores = StoreLocation.objects.filter(branch=branch)
        queries = [InventoryBalance.objects.filter(store__in=stores), InventoryBatch.objects.filter(store__in=stores),
            StockLedger.objects.filter(store__in=stores), StoreRequisition.objects.filter(Q(store__in=stores)|Q(requested_by__branch=branch)),
            StockIssue.objects.filter(store__in=stores), StockCount.objects.filter(store__in=stores),
            StockAdjustment.objects.filter(store__in=stores), StockTransfer.objects.filter(Q(from_store__in=stores)|Q(to_store__in=stores)),
            StoreReturn.objects.filter(store__in=stores), CashFlow.objects.filter(store__in=stores), Expense.objects.filter(store__in=stores),
            RetailOffer.objects.filter(store__in=stores), RetailTill.objects.filter(store__in=stores), Sale.objects.filter(store__in=stores),
            PurchaseRequisition.objects.filter(branch=branch), PurchaseOrder.objects.filter(store__in=stores),
            LedgerAccount.objects.filter(branch=branch), LedgerJournal.objects.filter(branch=branch),
            FiscalPeriod.objects.filter(branch=branch), OperationalAccountMapping.objects.filter(branch=branch),
            Reservation.objects.filter(branch=branch), POSCheck.objects.filter(branch=branch), GuestFolio.objects.filter(branch=branch),
            HotelNightAudit.objects.filter(branch=branch), Room.objects.filter(branch=branch),
            RoomType.objects.filter(branch=branch), PropertyGuest.objects.filter(branch=branch),
            HousekeepingTask.objects.filter(room__branch=branch), MaintenanceWorkOrder.objects.filter(branch=branch),
            LaundryBatch.objects.filter(branch=branch), FacilityBooking.objects.filter(branch=branch),
            MinibarObservation.objects.filter(branch=branch), Item.objects.filter(sku__startswith=PREFIX),
            Category.objects.filter(Q(code__startswith=PREFIX)|Q(name__in=['Hotel operating supplies', *('Hotel '+v[0] for v in CATALOGUE.values())])),
            Supplier.objects.filter(supplier_code__startswith=PREFIX), get_user_model().objects.filter(username__startswith='hotel.history.'),
            UnitOfMeasure.objects.filter(name__startswith='Hotel history ') ]
        blockers = sorted({q.model._meta.label for q in queries if q.exists()})
        if blockers:
            raise CommandError('Existing operations or reserved historical identifiers detected; nothing changed: '+', '.join(blockers))
        retail = [str(b.pk) for b in Branch.objects.filter(hotel=branch.hotel) if branch_sector(b.pk)=='retail']
        if not retail or not AuditLog.objects.filter(action='supermarket_history_seeded', entity_id__in=retail,
                                                       metadata__synthetic=True).exists():
            raise CommandError('Expected the existing synthetic supermarket evaluation marker in this combined tenant.')
        for name in CATALOGUE:
            existing = stores.filter(name=name)
            if existing.count()>1 or existing.filter(Q(is_active=False)|Q(is_virtual_transit=True)).exists():
                raise CommandError('Incompatible hotel store: '+name)
        missing = [role for role in ('General Manager','Financial Manager','Procurement Manager','Receiving Clerk','Store Keeper','Cost Controller','Department Head','Department Supervisor')
                   if not Group.objects.filter(name=role).exists()]
        if missing:
            raise CommandError('Required role groups are missing: '+', '.join(missing))

    def actor(self, branch, key, role, department, opening):
        # Dedicated, non-login historical identities; never impersonate real employees.
        user = get_user_model().objects.create_user(username='hotel.history.'+key, employee_code=PREFIX+key,
            password=None, first_name='Hotel history', last_name=role, is_active=True, is_staff=False, is_superuser=False)
        if user.has_usable_password():
            raise CommandError('Historical account must not have usable credentials.')
        user.groups.add(Group.objects.get(name=role))
        Employee.objects.create(user=user, branch=branch, department=department,
                                designation=role, date_joined=opening, is_active=True)
        return user

    def journal(self, branch, users, source, day, rows, opening=False):
        entry = prepare_journal(actor=users['finance'], branch_id=branch.pk, source_key=source,
            business_date=day, evidence=EVIDENCE, lines=rows, is_opening=opening)
        approve_journal(actor=users['manager'], branch_id=branch.pk, journal_id=entry.pk)
        post_journal(actor=users['finance'], branch_id=branch.pk, journal_id=entry.pk)

    def populate(self, branch, marker, start, end, plan):
        rng = random.Random(20261226)
        opening = start-timedelta(days=1)
        with patch('django.utils.timezone.now', return_value=instant(opening, 8)):
            department, _ = Department.objects.get_or_create(name='Hotel Historical Stores', defaults={'description': EVIDENCE})
            users = {key:self.actor(branch, key, role, department, opening) for key,role in (
                ('manager','General Manager'), ('finance','Financial Manager'), ('buyer','Procurement Manager'),
                ('receiver','Receiving Clerk'), ('keeper','Store Keeper'), ('cost','Cost Controller'))}
            admin = users['manager']
            FiscalPeriod.objects.create(branch=branch, name=f'Hotel operating history {start} to {end}',
                start_date=opening, end_date=end+timedelta(days=31), created_by=admin)
            parent = Category.objects.create(name='Hotel operating supplies', code=PREFIX+'CAT', description=EVIDENCE, created_by=admin)
            units, groups = {}, []
            index = 0
            for group_no, (store_name, (category_name, rows)) in enumerate(CATALOGUE.items(), 1):
                store, _ = StoreLocation.objects.get_or_create(branch=branch, name=store_name, defaults={'is_active':True, 'created_by':admin})
                category = Category.objects.create(name='Hotel '+category_name, code=PREFIX+f'C{group_no:02d}',
                    parent=parent, description=EVIDENCE, created_by=admin)
                suppliers = [Supplier.objects.create(name=f'{stem} {category_name} Distribution',
                    supplier_code=PREFIX+f'S{group_no:02d}-{n}', email=f'htl-history-{group_no}-{n}@example.invalid',
                    phone='', address='Kampala, Uganda (illustrative)', tin_number=PREFIX+f'TIN-{group_no}-{n}',
                    payment_terms='Net 30', notes=EVIDENCE, created_by=users['buyer']) for n,stem in enumerate(SUPPLIER_STEMS,1)]
                entries=[]
                for name, unit_name, price in rows:
                    index+=1
                    if unit_name not in units:
                        units[unit_name] = UnitOfMeasure.objects.create(name='Hotel history '+unit_name,
                            abbreviation='HH'+str(len(units)+1), created_by=admin)
                    unit=units[unit_name]; cost=D(price).quantize(D('.01'))
                    tracked=group_no in (2,3)
                    item=Item.objects.create(category=category,name=name,sku=PREFIX+f'{index:04d}',description=EVIDENCE,
                        unit=unit.abbreviation,base_unit=unit,business_type=ItemBusinessType.CONSUMABLE_EXPENSE,reorder_level=10,
                        vat_applicable=False,batch_tracking=tracked,expiry_tracking=tracked,created_by=users['cost'])
                    for n,supplier in enumerate(suppliers):
                        SupplierItemPrice.objects.create(supplier=supplier,item=item,unit=unit,unit_price=cost+D(n*250),
                            effective_from=opening,lead_time_days=2,is_preferred=n==0,created_by=users['buyer'])
                    entries.append((item,unit,cost))
                dept, _ = Department.objects.get_or_create(name='Hotel '+category_name, defaults={'description':EVIDENCE})
                users[f'requester{group_no}']=self.actor(branch,f'requester{group_no}','Department Supervisor',dept,opening)
                users[f'head{group_no}']=self.actor(branch,f'head{group_no}','Department Head',dept,opening)
                groups.append((store,suppliers,entries,group_no))
            for code,name,kind,cash,report in ACCOUNTS:
                LedgerAccount.objects.create(branch=branch,code=code,name=name,kind=kind,is_cash=cash,report_group=report)
            self.journal(branch,users,'hotel-history-opening',opening,[('cash',D('5000000'),ZERO),('equity',ZERO,D('5000000'))],opening=True)
        received=issued=ZERO; count=0
        for offset in range(plan['days']):
            day=start+timedelta(days=offset)
            indexes=range(len(groups)) if offset==0 else ((offset*2)%len(groups),(offset*2+1)%len(groups))
            for i in indexes:
                count+=1
                store,suppliers,entries,group_no=groups[i]
                with patch('django.utils.timezone.now',return_value=instant(day,9)):
                    received+=self.delivery(branch,store,suppliers,entries,users,day,end,count,rng)
                with patch('django.utils.timezone.now',return_value=instant(day,15)):
                    issued+=self.issue(branch,store,entries,users,day,count,rng,group_no)
            if (offset+1)%10==0:
                self.stdout.write(f'Prepared {offset+1} days ({count} receipts); not yet committed.')
        data=self.reconcile(branch,plan,count,received,issued)
        # Retain actor attribution but prevent login, token creation or future use.
        get_user_model().objects.filter(pk__in=[u.pk for u in users.values()]).update(is_active=False)
        return data

    def delivery(self,branch,store,suppliers,entries,users,day,end,number,rng):
        requester=users['keeper'].employee_profile; buyer=users['buyer'].employee_profile; receiver=users['receiver'].employee_profile
        req=PurchaseRequisition.objects.create(hotel=branch.hotel,branch=branch,request_type=RequisitionType.DEPARTMENT,
            procurement_source=ProcurementSource.MANUAL,requester=requester,department=requester.department,preferred_supplier=suppliers[0],
            status=PRStatus.APPROVED,reason='Routine hotel supplies replenishment',submitted_at=timezone.now(),approved_at=timezone.now(),
            expected_date=day,control_notes=EVIDENCE,created_by=users['keeper'])
        request_lines=[]
        for item,unit,cost in entries:
            qty=D(rng.randint(20,45))
            line=RequisitionItem.objects.create(requisition=req,item=item,unit=unit,quantity=qty,approved_quantity=qty,
                estimated_unit_cost=cost,destination_store=store,created_by=users['keeper'])
            request_lines.append((line,item,unit,qty,cost))
        for n,supplier in enumerate(suppliers):
            quote=VendorQuotation.objects.create(requisition=req,supplier=supplier,payment_terms='Net 30',delivery_date=day,
                valid_until=day+timedelta(days=14),evaluation_notes=EVIDENCE,created_by=users['buyer'])
            for line,item,unit,qty,cost in request_lines:
                VendorQuotationItem.objects.create(quotation=quote,requisition_item=line,item=item,unit=unit,quantity=qty,
                    unit_price=cost+D(n*250),selected=n==0,selection_reason='Lowest modelled compliant offer' if n==0 else '',created_by=users['buyer'])
        po=PurchaseOrder.objects.create(requisition=req,supplier=suppliers[0],ordered_by=buyer,store=store,
            expected_date=day,note=EVIDENCE,created_by=users['buyer'])
        lines=[]; subtotal=ZERO
        for line,item,unit,qty,cost in request_lines:
            po_line=PurchaseOrderItem.objects.create(purchase_order=po,requisition_item=line,item=item,unit=unit,
                quantity=qty,unit_cost=cost,destination_store=store,created_by=users['buyer'])
            lines.append((po_line,item,unit,qty,cost)); subtotal+=qty*cost
        po.status=POStatus.ISSUED;po.save(update_fields=('status','updated_at'))
        grn=GoodsReceiptNote.objects.create(purchase_order=po,received_by=receiver,received_date=day,
            delivery_note_no=PREFIX+f'DN-{number:04d}',supplier_invoice_no=PREFIX+f'INV-{number:04d}',note=EVIDENCE,created_by=users['receiver'])
        receipt_lines=[]
        for po_line,item,unit,qty,cost in lines:
            receipt_lines.append(GoodsReceiptItem.objects.create(goods_receipt=grn,purchase_order_item=po_line,item=item,store=store,
                quantity_received=qty,unit_cost=cost,batch_number=PREFIX+f'{number:04d}-{item.sku[-4:]}' if item.batch_tracking else '',
                expiry_date=end+timedelta(days=60) if item.expiry_tracking else None,created_by=users['receiver']))
        inspection=GoodsInspection.objects.create(goods_receipt=grn,inspected_by=receiver,inspection_date=day,status=GoodsInspectionStatus.ACCEPTED,
            delivery_note_no=grn.delivery_note_no,remarks=EVIDENCE,created_by=users['receiver'])
        for line in receipt_lines:
            GoodsInspectionItem.objects.create(inspection=inspection,goods_receipt_item=line,item=line.item,quantity_received=line.base_quantity,
                quantity_accepted=line.base_quantity,quantity_rejected=ZERO,created_by=users['receiver'])
        grn.refresh_from_db();grn.post_to_inventory(posted_by=requester)
        InventoryBatch.objects.filter(purchase_order_item__purchase_order=po).update(received_date=day)
        invoice=SupplierInvoice.objects.create(supplier=suppliers[0],purchase_order=po,invoice_number=grn.supplier_invoice_no,
            invoice_date=day,due_date=day+timedelta(days=30),subtotal=subtotal,tax_amount=ZERO,match_notes=EVIDENCE,created_by=users['finance'])
        for po_line,item,unit,qty,cost in lines:
            SupplierInvoiceItem.objects.create(invoice=invoice,purchase_order_item=po_line,item=item,unit=unit,quantity=qty,unit_price=cost,
                tax_amount=ZERO,created_by=users['finance'])
        invoice.perform_three_way_match()
        if invoice.status!=SupplierInvoice.STATUS_MATCHED:
            raise CommandError('Historical invoice did not pass three-way matching.')
        invoice.match_notes+=' '+EVIDENCE;invoice.save(update_fields=('match_notes','updated_at'))
        self.journal(branch,users,'hotel-history-receipt:'+str(grn.pk),day,[('inventory',subtotal,ZERO),('payable',ZERO,subtotal)])
        return subtotal

    def issue(self,branch,store,entries,users,day,number,rng,group_no):
        requester=users[f'requester{group_no}'].employee_profile; head=users[f'head{group_no}'].employee_profile; keeper=users['keeper'].employee_profile
        req=StoreRequisition.objects.create(store=store,department=requester.department,requested_by=requester,approved_by=keeper,
            department_approved_by=head,department_approved_at=timezone.now(),approved_at=timezone.now(),
            purpose='Routine department stock consumption. '+EVIDENCE,status=StoreRequisitionStatus.APPROVED,created_by=requester.user)
        issue=StockIssue.objects.create(requisition=req,store=store,issued_by=keeper,received_by=requester,
            fulfillment_status=StockIssue.STATUS_COMPLETED,dispatched_at=timezone.now(),signed_at=timezone.now(),note=EVIDENCE,created_by=users['keeper'])
        for item,unit,cost in entries:
            qty=D(rng.randint(2,12))
            line=StoreRequisitionItem.objects.create(requisition=req,item=item,unit=unit,quantity_requested=qty,
                hod_approved_quantity=qty,quantity_approved=qty,created_by=requester.user)
            StockIssueItem.objects.create(issue=issue,requisition_item=line,item=item,unit=unit,quantity=qty,created_by=users['keeper'])
        issue.apply_inventory_changes()
        value=StockLedger.objects.filter(store=store,reference_id=issue.pk,reference_type=LedgerReferenceType.STOCK_ISSUE).aggregate(v=Sum('total_cost_snapshot'))['v']
        if not value or value<=ZERO:
            raise CommandError('Missing stock issue valuation.')
        self.journal(branch,users,'hotel-history-issue:'+str(issue.pk),day,[('consumption',value,ZERO),('inventory',ZERO,value)])
        return value

    def reconcile(self,branch,plan,count,received,issued):
        stores=StoreLocation.objects.filter(branch=branch)
        stock_value=ZERO
        balances=InventoryBalance.objects.filter(store__in=stores)
        for balance in balances:
            totals=StockLedger.objects.filter(store=balance.store,item=balance.item).aggregate(i=Sum('quantity_in'),o=Sum('quantity_out'))
            batch=InventoryBatch.objects.filter(store=balance.store,item=balance.item).aggregate(q=Sum('remaining_quantity'))['q']
            if (totals['i'] or ZERO)-(totals['o'] or ZERO)!=balance.quantity_in_stock or batch!=balance.quantity_in_stock:
                raise CommandError('Hotel inventory quantity reconciliation failed.')
            stock_value+=balance.quantity_in_stock*balance.weighted_average_cost
        if balances.count()!=plan['products'] or stock_value!=received-issued:
            raise CommandError('Hotel stock valuation reconciliation failed.')
        gl=defaultdict(lambda:ZERO)
        for row in LedgerLine.objects.filter(journal__branch=branch,journal__status='posted').values('account__code').annotate(d=Sum('debit'),c=Sum('credit')):
            gl[row['account__code']]=row['d']-row['c']
        if sum(gl.values(),ZERO)!=ZERO or gl['inventory']!=stock_value or gl['payable']!=-received or gl['consumption']!=issued:
            raise CommandError('Hotel ledger reconciliation failed.')
        if GoodsReceiptNote.objects.filter(purchase_order__requisition__branch=branch,status='posted').count()!=count or SupplierInvoice.objects.filter(purchase_order__requisition__branch=branch,status=SupplierInvoice.STATUS_MATCHED).count()!=count:
            raise CommandError('Hotel receipt/invoice reconciliation failed.')
        return {**plan,'deliveries':count,'quotations':count*3,'stock_issues':count,'matched_unpaid_invoices':count,
                'stock_movements':StockLedger.objects.filter(store__in=stores).count(),'received_ugx':str(received),
                'consumption_ugx':str(issued),'stock_value_ugx':str(stock_value),'trade_payables_ugx':str(received),
                'scope_excludes':'front office, food and beverage sales, payroll, VAT returns, maintenance and genuine supplier payments'}
