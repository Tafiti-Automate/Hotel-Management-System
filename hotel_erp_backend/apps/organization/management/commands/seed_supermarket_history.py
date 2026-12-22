"""Populate an isolated combined tenant with synthetic, persistent retail history.

Never import this history into a live accounting database. No external orders,
payments, fiscal invoices or credentials are created.
"""
import json
import random
import uuid
from collections import defaultdict
from datetime import datetime, time, timedelta
from decimal import Decimal as D, ROUND_CEILING
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Sum
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.audit_logs.models import AuditLog
from apps.audit_logs.services import record_audit
from apps.departments.models import Branch
from apps.finance.ledger_models import LedgerAccount, LedgerJournal, LedgerLine, OperationalAccountMapping
from apps.finance.ledger_service import approve_journal, post_journal, prepare_journal
from apps.finance.models import CashFlow, PaymentMethod, SupplierInvoice, SupplierInvoiceItem
from apps.inventory.models import (
    Category, InventoryBalance, InventoryBatch, Item, RetailBarcode, RetailOffer,
    RetailPrice, StockLedger, StoreLocation, SupplierItemPrice, UnitOfMeasure,
)
from apps.materials_control.models import FiscalPeriod, OutletAssignment
from apps.organization.management.commands.bootstrap_tenant import lock_database
from apps.organization.tenant_binding import verified
from apps.procurement.models import (
    GoodsInspection, GoodsInspectionItem, GoodsReceiptItem, GoodsReceiptNote,
    PurchaseOrder, PurchaseOrderItem, PurchaseRequisition, RequisitionItem,
)
from apps.sales.models import RetailCashSale, RetailTill, Sale
from apps.sales.retail_checkout import RetailBasketQuote, RetailCashCheckout, RetailTillClose, RetailTills
from apps.vendors.models import Supplier
from core.combined_workspace import branch_sector, effective_modules
from core.constants.choices import GoodsInspectionStatus, LedgerReferenceType, POStatus, PRStatus, ProcurementSource, RequisitionType

ACTION = 'supermarket_history_seeded'
EVIDENCE = 'Synthetic historical operating records; no physical goods, money or fiscal transaction.'
METHOD = 'Cash - historical records'
ZERO = D('0.00')
# Selling prices include a modelled 18% tax for exercising the tax ledger, not
# a legal classification or current market quotation. Cost remains constant.
PRODUCTS = {
    'Groceries': [
        ('Rice 1kg', 5000, 3200), ('Sugar 1kg', 5000, 3400),
        ('Maize flour 2kg', 7000, 4500), ('Wheat flour 1kg', 5000, 3200),
        ('Cooking oil 1L', 8500, 5300), ('Salt 500g', 1500, 850),
        ('Dry beans 1kg', 6500, 4000), ('Spaghetti 500g', 4000, 2500),
        ('Tea leaves 100g', 4000, 2400), ('Instant coffee 100g', 15000, 9500),
        ('Peanut butter 400g', 10000, 6200), ('Oats 500g', 8000, 5000),
    ],
    'Beverages': [
        ('Drinking water 500ml', 1000, 490), ('Drinking water 1.5L', 2500, 1400),
        ('Orange soda 330ml', 2000, 1100), ('Cola 500ml', 2500, 1400),
        ('Mango juice 1L', 6500, 4100), ('Pineapple juice 1L', 6500, 4100),
        ('Ginger drink 300ml', 2500, 1400), ('Apple juice 250ml', 3000, 1800),
    ],
    'Household': [
        ('Laundry soap 600g', 4500, 2700), ('Washing powder 1kg', 9500, 6000),
        ('Dishwashing liquid 500ml', 5500, 3300), ('Toilet tissue 4 rolls', 6000, 3600),
        ('Kitchen paper 2 rolls', 8500, 5200), ('Floor cleaner 1L', 8500, 5100),
        ('Scrubbing sponge 2 pack', 2500, 1300), ('Garbage bags 10 pack', 4500, 2600),
    ],
    'Personal care': [
        ('Bath soap 100g', 2500, 1400), ('Toothpaste 100g', 5500, 3200),
        ('Toothbrush medium', 3000, 1600), ('Shampoo 250ml', 9500, 5800),
        ('Petroleum jelly 100g', 4000, 2300), ('Hand wash 500ml', 6500, 3900),
        ('Sanitary pads 8 pack', 4500, 2700), ('Cotton buds 100 pack', 3000, 1700),
    ],
    'Snacks': [
        ('Plain biscuits 200g', 3500, 2000), ('Crackers 150g', 3000, 1700),
        ('Chocolate bar 45g', 3500, 2100), ('Potato crisps 50g', 2500, 1400),
        ('Roasted peanuts 100g', 3000, 1700), ('Popcorn 100g', 2500, 1300),
        ('Fruit sweets 100g', 2000, 1050), ('Wafer biscuits 120g', 2500, 1400),
    ],
    'Packaged dairy and pantry': [
        ('UHT milk 1L', 5000, 3100), ('UHT milk 500ml', 2800, 1600),
        ('Milk powder 400g', 18000, 11500), ('Tomato paste 400g', 7000, 4300),
        ('Canned beans 400g', 6500, 3900), ('Canned peas 400g', 6000, 3600),
        ('Mixed fruit jam 450g', 10000, 6200), ('Breakfast cereal 500g', 15000, 9400),
    ],
}
SUPPLIERS = (
    'Kawera Grocery Wholesale', 'Nambala Beverage Distribution',
    'Kisera Household Supplies', 'Mavuno Personal Care Wholesale',
    'Luwera Snack Distributors', 'Kavuma Packaged Foods',
)
ROLES = {
    'manager': ('retail.manager', 'General Manager'),
    'cashier': ('retail.cashier', 'Cashier'),
    'storekeeper': ('retail.storekeeper', 'Store Keeper'),
    'receiving': ('retail.receiving', 'Receiving Clerk'),
    'procurement': ('retail.procurement', 'Procurement Manager'),
    'finance': ('retail.finance', 'Financial Manager'),
    'cost': ('retail.costcontroller', 'Cost Controller'),
}
ACCOUNTS = (
    ('cash', 'Cash on hand', 'asset', True, 'Current assets'),
    ('inventory', 'Merchandise inventory', 'asset', False, 'Current assets'),
    ('payable', 'Trade payables', 'liability', False, 'Current liabilities'),
    ('tax', 'Output tax liability', 'liability', False, 'Current liabilities'),
    ('equity', 'Opening capital', 'equity', False, 'Equity'),
    ('revenue', 'Retail sales', 'revenue', False, 'Revenue'),
    ('cogs', 'Cost of merchandise sold', 'expense', False, 'Cost of sales'),
)


def instant(day, hour=10, minute=0):
    return timezone.make_aware(datetime.combine(day, time(hour, minute)))


def call(view, user, payload, **kwargs):
    request = APIRequestFactory().post('/internal-history/', payload, format='json')
    force_authenticate(request, user=user)
    result = view.as_view()(request, **kwargs)
    if not 200 <= result.status_code < 300:
        raise CommandError(f'{view.__name__} rejected historical record ({result.status_code}): {result.data}')
    return result.data


class Command(BaseCommand):
    help = 'Create persistent synthetic supermarket operating history in an empty, isolated combined tenant.'

    def add_arguments(self, parser):
        parser.add_argument('--tenant-id', required=True)
        parser.add_argument('--branch-id', required=True)
        parser.add_argument('--confirm-synthetic', action='store_true')
        parser.add_argument('--days', type=int, default=60)
        parser.add_argument('--receipts-per-day', type=int, default=8)

    def handle(self, *args, **options):
        if not options['confirm_synthetic']:
            raise CommandError('Explicit --confirm-synthetic is required. Never run on live business books.')
        days, daily = options['days'], options['receipts_per_day']
        if not 1 <= days <= 90 or not 1 <= daily <= 15:
            raise CommandError('Choose 1–90 days and 1–15 base receipts per day.')
        if getattr(settings, 'AXIS_DEPLOYMENT_PROFILE', '') != 'combined':
            raise CommandError('Requires a combined deployment.')
        if any(getattr(settings, x, False) for x in (
            'AXIS_RETAIL_CASH_PILOT', 'AXIS_RETAIL_FEFO_PILOT',
            'AXIS_RETAIL_REFUND_PILOT', 'AXIS_RETAIL_STOCK_RECOVERY',
        )):
            raise CommandError('Disable trading and refund pilots before importing synthetic history.')
        marker = verified()
        if str(marker.tenant_id) != options['tenant_id']:
            raise CommandError('Tenant UUID mismatch.')
        try:
            branch_id = uuid.UUID(options['branch_id'])
        except ValueError as error:
            raise CommandError('Invalid branch UUID.') from error
        if branch_sector(branch_id) != 'retail':
            raise CommandError('Target must be a registered retail branch.')
        end = timezone.localdate() - timedelta(days=1)
        start = end - timedelta(days=days-1)
        # Imported business timestamps are historical, while the append-only
        # audit chain must record the true import time and explicit provenance.
        real_now = timezone.now
        original_audit_save = AuditLog.save

        def audited_save(entry, *args, **kwargs):
            entry.metadata = {**entry.metadata, 'synthetic': True,
                              'historical_business_time': timezone.now().isoformat()}
            with patch('django.utils.timezone.now', real_now):
                return original_audit_save(entry, *args, **kwargs)

        with transaction.atomic():
            lock_database()
            marker = verified()
            if str(marker.tenant_id) != options['tenant_id']:
                raise CommandError('Tenant changed during import.')
            branch = Branch.objects.select_for_update().filter(
                pk=branch_id, hotel_id=marker.initial_company_id, is_active=True,
            ).first()
            if not branch or branch.name != 'Supermarket':
                raise CommandError('Expected an active Supermarket branch in the bound company.')
            if AuditLog.objects.filter(action=ACTION, entity_id=str(branch.pk)).exists():
                self.stdout.write('Supermarket history already exists. No records or passwords changed.')
                return
            stores = StoreLocation.objects.filter(branch=branch)
            store = stores.filter(name='Supermarket Sales Floor', is_active=True, is_virtual_transit=False).first()
            if not store or stores.filter(is_active=True, is_virtual_transit=False).count()!=1:
                raise CommandError('Expected one active Supermarket Sales Floor outlet.')
            self.check_empty(branch, stores)
            users = self.users(branch, store)
            # The pilot flags are enabled ONLY inside this CLI process. They are
            # never persisted or enabled for the web service. No mail is sent.
            with patch.object(AuditLog, 'save', audited_save), override_settings(
                AXIS_RETAIL_CASH_PILOT=True, AXIS_RETAIL_FEFO_PILOT=True,
                AXIS_RETAIL_CASH_PAYMENT_METHOD=METHOD,
                EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
            ):
                summary = self.populate(marker, branch, store, users, start, end, daily)
            record_audit(action=ACTION, entity_type='departments.Branch', entity_id=str(branch.pk),
                         actor=users['manager'], metadata={'synthetic': True, **summary})
        self.stdout.write(self.style.SUCCESS('SUPERMARKET HISTORY CREATED AND RECONCILED'))
        self.stdout.write(json.dumps(summary, indent=2))

    def check_empty(self, branch, stores):
        queries = [
            InventoryBalance.objects.filter(store__in=stores),
            InventoryBatch.objects.filter(store__in=stores),
            StockLedger.objects.filter(store__in=stores),
            RetailOffer.objects.filter(store__in=stores),
            RetailTill.objects.filter(store__in=stores),
            CashFlow.objects.filter(store__in=stores),
            Sale.objects.filter(store__in=stores),
            PurchaseRequisition.objects.filter(branch=branch),
            LedgerJournal.objects.filter(branch=branch),
            LedgerAccount.objects.filter(branch=branch),
            OperationalAccountMapping.objects.filter(branch=branch),
            FiscalPeriod.objects.filter(branch=branch),
            Item.objects.filter(sku__startswith='SMK-H-'),
            Supplier.objects.filter(supplier_code__startswith='SMK-H-'),
            Category.objects.filter(code__startswith='SMK-H-'),
            Category.objects.filter(name__in=['Supermarket Merchandise', *('Supermarket '+k for k in PRODUCTS)]),
            UnitOfMeasure.objects.filter(abbreviation='SMKEA'),
            UnitOfMeasure.objects.filter(name='Supermarket each'),
            PaymentMethod.objects.filter(name=METHOD),
        ]
        if any(q.exists() for q in queries):
            raise CommandError('Existing operational records or reserved catalogue identifiers detected. Nothing changed.')

    def users(self, branch, store):
        result = {}
        for key, (username, role) in ROLES.items():
            user = get_user_model().objects.filter(username=username, is_active=True, is_superuser=False).first()
            employee = getattr(user, 'employee_profile', None)
            if not employee or not employee.is_active or employee.branch_id != branch.pk or not user.groups.filter(name=role).exists():
                raise CommandError(f'Create active {username} with {role} assigned to Supermarket first.')
            result[key] = user
        if not OutletAssignment.objects.filter(employee=result['cashier'].employee_profile, outlet=store, is_active=True).exists():
            raise CommandError('Cashier requires an explicit active sales floor assignment.')
        if 'retail_catalogue' not in (effective_modules(result['cashier']) or ()):
            raise CommandError('Supermarket cashier lacks retail catalogue entitlement.')
        return result

    def journal(self, branch, users, source, day, rows, opening=False):
        journal = prepare_journal(actor=users['finance'], branch_id=branch.pk, source_key=source,
                                  business_date=day, evidence=EVIDENCE, lines=rows, is_opening=opening)
        self.post(branch, users, journal.pk)

    def post(self, branch, users, journal_id):
        approve_journal(actor=users['manager'], branch_id=branch.pk, journal_id=journal_id)
        post_journal(actor=users['finance'], branch_id=branch.pk, journal_id=journal_id)

    def populate(self, marker, branch, store, users, start, end, daily):
        rng = random.Random(20261222)
        opening = start - timedelta(days=1)
        products, groups, suppliers = [], [], []
        stock_value = ZERO
        admin = users['manager']
        with patch('django.utils.timezone.now', return_value=instant(opening)):
            FiscalPeriod.objects.create(branch=branch, name=f'Operating period {opening} to {end}',
                                        start_date=opening, end_date=end+timedelta(days=31), created_by=admin)
            parent = Category.objects.create(name='Supermarket Merchandise', code='SMK-H-MERCH', created_by=admin)
            unit = UnitOfMeasure.objects.create(name='Supermarket each', abbreviation='SMKEA', created_by=admin)
            PaymentMethod.objects.get_or_create(name=METHOD, defaults={
                'description': EVIDENCE, 'is_active': True, 'created_by': admin,
            })
            for group_no, (group, rows) in enumerate(PRODUCTS.items(), 1):
                supplier = Supplier.objects.create(name=SUPPLIERS[group_no-1], supplier_code=f'SMK-H-{group_no:02d}',
                    email=f'smk-history-{group_no}@example.com', phone='', address='Kampala, Uganda',
                    tin_number=f'SYN-SMK-{group_no:02d}', payment_terms='Net 30', notes=EVIDENCE, created_by=users['procurement'])
                suppliers.append(supplier)
                category = Category.objects.create(name='Supermarket '+group, code=f'SMK-H-G{group_no:02d}', parent=parent, created_by=admin)
                group_items = []
                for name, price, cost in rows:
                    index = len(products)+1
                    sku, barcode = f'SMK-H-{index:04d}', f'290000{index:06d}'
                    tracked = group in ('Beverages', 'Snacks', 'Packaged dairy and pantry')
                    qty, cost = D(rng.randint(65, 95)), D(cost).quantize(D('.01'))
                    item = Item.objects.create(category=category, name=name, sku=sku, barcode=barcode, unit='piece',
                        base_unit=unit, business_type='resale_revenue', reorder_level=12, vat_applicable=False,
                        batch_tracking=tracked, expiry_tracking=tracked, created_by=users['cost'])
                    offer = RetailOffer.objects.create(store=store, item=item, unit=unit, conversion_factor=D('1'), created_by=users['cost'])
                    RetailBarcode.objects.create(store=store, offer=offer, code=barcode)
                    RetailPrice.objects.create(offer=offer, effective_date=opening, retail_price=D(price),
                        tax_category='standard', tax_rate=D('18'), evidence=EVIDENCE+' Modelled tax only.', created_by=users['cost'])
                    SupplierItemPrice.objects.create(supplier=supplier, item=item, unit=unit, unit_price=cost,
                        effective_from=opening, lead_time_days=2, is_preferred=True, created_by=users['procurement'])
                    InventoryBalance.objects.create(item=item, store=store, quantity_in_stock=qty, weighted_average_cost=cost,
                                                    reorder_level=12, created_by=users['storekeeper'])
                    batch = InventoryBatch.objects.create(item=item, store=store, quantity=qty, remaining_quantity=qty,
                        unit_cost=cost, batch_number=f'SMK-OPEN-{index:04d}' if tracked else '',
                        expiry_date=end+timedelta(days=rng.randint(8,100)) if tracked else None, created_by=users['storekeeper'])
                    InventoryBatch.objects.filter(pk=batch.pk).update(received_date=opening)
                    StockLedger.objects.create(item=item, store=store, quantity_in=qty, reference_type=LedgerReferenceType.STOCK_ADJUSTMENT,
                        reference_id=marker.tenant_id, business_date=opening, unit_cost_snapshot=cost,
                        total_cost_snapshot=qty*cost, wac_before=ZERO, wac_after=cost, note=EVIDENCE, created_by=users['storekeeper'])
                    stock_value += qty*cost
                    entry = (item, offer, cost)
                    products.append(entry)
                    group_items.append(entry)
                groups.append(group_items)
            for code, name, kind, cash, report in ACCOUNTS:
                LedgerAccount.objects.create(branch=branch, code=code, name=name, kind=kind, is_cash=cash, report_group=report)
            opening_cash = D('500000.00')
            self.journal(branch, users, 'supermarket-history-opening', opening, [
                ('cash', opening_cash, ZERO), ('inventory', stock_value, ZERO),
                ('equity', ZERO, opening_cash+stock_value),
            ], opening=True)
            OperationalAccountMapping.objects.create(branch=branch, outlet=store, profile='pos_cash',
                accounts={k:k for k in ('cash','inventory','revenue','tax','cogs')}, status='approved',
                prepared_by=users['finance'], reviewed_by=admin, reviewed_at=timezone.now(),
                evidence=EVIDENCE, review_note='Independent historical ledger fixture.')
        received = ZERO
        deliveries = receipts = 0
        for offset in range((end-start).days+1):
            day = start+timedelta(days=offset)
            # Each department receives its stock on a rotating schedule.
            if offset % 4 == 0:
                group = deliveries % len(groups)
                with patch('django.utils.timezone.now', return_value=instant(day, 8)):
                    received += self.delivery(branch, store, users, suppliers[group], groups[group], unit, day, end, deliveries+1, rng)
                deliveries += 1
            with patch('django.utils.timezone.now', return_value=instant(day, 9)):
                till = call(RetailTills, users['cashier'], {'store':str(store.pk), 'opening_float':'100000.00'})
            available = dict(InventoryBalance.objects.filter(store=store).values_list('item_id','quantity_in_stock'))
            day_total = ZERO
            count = daily + (2 if day.weekday()>=5 else 0) + rng.choice((-1,0,1))
            for n in range(max(1,count)):
                with patch('django.utils.timezone.now', return_value=instant(day, 9+n//3, (n%3)*20)):
                    candidates = [p for p in products if available[p[0].pk]>=1]
                    if not candidates:
                        raise CommandError('Not enough generated stock to complete the period.')
                    chosen = rng.sample(candidates, min(len(candidates),rng.randint(2,6)))
                    lines = []
                    for item, offer, _ in chosen:
                        qty = min(int(available[item.pk]), rng.choices([1,2,3], weights=[7,3,1])[0])
                        available[item.pk] -= qty
                        lines.append({'offer':str(offer.pk),'quantity':str(qty)})
                    basket = {'store':str(store.pk),'lines':lines}
                    quoted = call(RetailBasketQuote, users['cashier'], basket)
                    gross = D(quoted['gross'])
                    tendered = (gross/D('500')).to_integral_value(rounding=ROUND_CEILING)*D('500')
                    sale = call(RetailCashCheckout, users['cashier'], dict(basket, till=till['id'],
                        request_key=str(uuid.uuid4()), fingerprint=quoted['fingerprint'],
                        tendered=str(max(gross,tendered)), confirmed=True, lots_confirmed=True))
                    receipt = RetailCashSale.objects.get(pk=sale['id'])
                    CashFlow.objects.filter(pk=receipt.cashflow_id).update(date=day, note=EVIDENCE)
                    self.post(branch, users, receipt.journal_id)
                    day_total += gross
                    receipts += 1
            with patch('django.utils.timezone.now', return_value=instant(day, 20)):
                closed = call(RetailTillClose, users['cashier'], {'closing_count':str(D('100000')+day_total)}, till_id=till['id'])
                if D(closed['variance']) != ZERO:
                    raise CommandError('Till reconciliation failed.')
            if (offset+1)%10==0:
                self.stdout.write(f'Prepared {offset+1} days ({receipts} receipts); transaction not yet committed.')
        return self.reconcile(branch, store, start, end, len(products), deliveries, receipts, stock_value, received)

    def delivery(self, branch, store, users, supplier, entries, unit, day, end, number, rng):
        requester = users['storekeeper'].employee_profile
        buyer = users['procurement'].employee_profile
        receiver = users['receiving'].employee_profile
        req = PurchaseRequisition.objects.create(hotel=branch.hotel, branch=branch,
            request_type=RequisitionType.DEPARTMENT, procurement_source=ProcurementSource.MANUAL,
            requester=requester, department=requester.department, preferred_supplier=supplier,
            status=PRStatus.APPROVED, reason='Routine merchandise replenishment', expected_date=day,
            submitted_at=timezone.now(), approved_at=timezone.now(), control_notes=EVIDENCE, created_by=users['storekeeper'])
        po = PurchaseOrder.objects.create(requisition=req, supplier=supplier, ordered_by=buyer, store=store,
                                          expected_date=day, note=EVIDENCE, created_by=users['procurement'])
        lines, subtotal = [], ZERO
        for item, _, cost in entries:
            quantity = D(rng.randint(24,45))
            req_line = RequisitionItem.objects.create(requisition=req, item=item, unit=unit, quantity=quantity,
                approved_quantity=quantity, estimated_unit_cost=cost, destination_store=store, created_by=users['storekeeper'])
            po_line = PurchaseOrderItem.objects.create(purchase_order=po, requisition_item=req_line, item=item,
                unit=unit, quantity=quantity, unit_cost=cost, destination_store=store, created_by=users['procurement'])
            lines.append((po_line, item, quantity, cost))
            subtotal += quantity*cost
        po.status = POStatus.ISSUED
        po.save(update_fields=('status','updated_at'))
        grn = GoodsReceiptNote.objects.create(purchase_order=po, received_by=receiver, received_date=day,
            delivery_note_no=f'SMK-H-DN-{number:04d}', note=EVIDENCE, created_by=users['receiving'])
        receipt_lines = []
        for po_line, item, qty, cost in lines:
            receipt_lines.append(GoodsReceiptItem.objects.create(goods_receipt=grn, purchase_order_item=po_line,
                item=item, store=store, quantity_received=qty, unit_cost=cost,
                batch_number=f'SMK-H-{number:04d}-{item.sku[-4:]}' if item.batch_tracking else '',
                expiry_date=end+timedelta(days=rng.randint(20,130)) if item.expiry_tracking else None, created_by=users['receiving']))
        inspection = GoodsInspection.objects.create(goods_receipt=grn, inspected_by=receiver, inspection_date=day,
            status=GoodsInspectionStatus.ACCEPTED, delivery_note_no=grn.delivery_note_no,
            remarks=EVIDENCE, created_by=users['receiving'])
        for line in receipt_lines:
            GoodsInspectionItem.objects.create(inspection=inspection, goods_receipt_item=line, item=line.item,
                quantity_received=line.base_quantity, quantity_accepted=line.base_quantity, quantity_rejected=ZERO, created_by=users['receiving'])
        grn.refresh_from_db()
        grn.post_to_inventory(posted_by=requester)
        InventoryBatch.objects.filter(purchase_order_item__purchase_order=po).update(received_date=day)
        invoice = SupplierInvoice.objects.create(supplier=supplier, purchase_order=po,
            invoice_number=f'SMK-H-INV-{number:04d}', invoice_date=day, due_date=day+timedelta(days=30),
            subtotal=subtotal, tax_amount=ZERO, match_notes=EVIDENCE, created_by=users['finance'])
        for po_line, item, qty, cost in lines:
            SupplierInvoiceItem.objects.create(invoice=invoice, purchase_order_item=po_line, item=item, unit=unit,
                                               quantity=qty, unit_price=cost, tax_amount=ZERO, created_by=users['finance'])
        invoice.perform_three_way_match()
        if invoice.status!=SupplierInvoice.STATUS_MATCHED:
            raise CommandError('Historical invoice did not pass three-way matching.')
        invoice.match_notes += ' '+EVIDENCE
        invoice.save(update_fields=('match_notes','updated_at'))
        # Do not approve for payment, release or settle a generated invoice.
        self.journal(branch, users, 'supermarket-history-receipt:'+str(grn.pk), day,
                     [('inventory',subtotal,ZERO),('payable',ZERO,subtotal)])
        return subtotal

    def reconcile(self, branch, store, start, end, product_count, deliveries, receipt_count, opening_value, received):
        sales = RetailCashSale.objects.filter(till__store=store)
        totals = sales.aggregate(gross=Sum('gross'),net=Sum('net'),tax=Sum('tax'),cogs=Sum('cogs'))
        if sales.count()!=receipt_count or sales.exclude(journal__status='posted').exists():
            raise CommandError('Receipt posting reconciliation failed.')
        if totals['gross'] != totals['net']+totals['tax'] or CashFlow.objects.filter(store=store).aggregate(v=Sum('amount'))['v']!=totals['gross']:
            raise CommandError('Cash receipt reconciliation failed.')
        stock_value = ZERO
        for balance in InventoryBalance.objects.filter(store=store):
            movement = StockLedger.objects.filter(store=store,item_id=balance.item_id).aggregate(inward=Sum('quantity_in'),outward=Sum('quantity_out'))
            batches = InventoryBatch.objects.filter(store=store,item_id=balance.item_id).aggregate(q=Sum('remaining_quantity'))['q']
            if (movement['inward'] or ZERO)-(movement['outward'] or ZERO)!=balance.quantity_in_stock or batches!=balance.quantity_in_stock:
                raise CommandError('Stock quantity reconciliation failed.')
            stock_value += balance.quantity_in_stock*balance.weighted_average_cost
        if stock_value != opening_value+received-totals['cogs']:
            raise CommandError('Inventory value reconciliation failed.')
        balances = defaultdict(lambda: ZERO)
        for row in LedgerLine.objects.filter(journal__branch=branch,journal__status='posted').values('account__code').annotate(d=Sum('debit'),c=Sum('credit')):
            balances[row['account__code']] = row['d']-row['c']
        if sum(balances.values(),ZERO)!=ZERO or balances['inventory']!=stock_value or balances['payable']!=-received or balances['cash']!=D('500000')+totals['gross'] or balances['revenue']!=-totals['net']:
            raise CommandError('General ledger reconciliation failed.')
        if RetailTill.objects.filter(store=store,status='closed').count()!=(end-start).days+1:
            raise CommandError('Daily till reconciliation failed.')
        return {'start':str(start),'end':str(end),'days':(end-start).days+1,'products':product_count,
                'suppliers':len(SUPPLIERS),'deliveries':deliveries,'matched_unpaid_invoices':deliveries,
                'receipts':receipt_count,'gross_sales_ugx':str(totals['gross']),'net_sales_ugx':str(totals['net']),
                'modelled_tax_ugx':str(totals['tax']),'cogs_ugx':str(totals['cogs']),
                'gross_profit_ugx':str(totals['net']-totals['cogs']),'stock_value_ugx':str(stock_value),
                'trade_payables_ugx':str(received),'synthetic':True}
