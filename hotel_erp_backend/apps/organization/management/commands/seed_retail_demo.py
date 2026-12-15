"""Seed a newly bound fictional retail workspace only. Never use real client data."""
import getpass
from datetime import timedelta
from decimal import Decimal as D
import json
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand,CommandError
from django.db import transaction
from django.utils import timezone
from apps.organization.tenant_binding import verified
from apps.organization.management.commands.bootstrap_tenant import lock_database
from apps.organization.models import Hotel
from apps.departments.models import Branch,Department
from apps.employees.models import Employee
from apps.inventory.models import Category,UnitOfMeasure,Item,StoreLocation,InventoryBalance,InventoryBatch,StockLedger,RetailOffer,RetailBarcode,RetailPrice
from apps.materials_control.models import OutletAssignment,FiscalPeriod
from apps.finance.ledger_models import LedgerAccount,LedgerJournal,OperationalAccountMapping
from apps.finance.ledger_service import prepare_journal,approve_journal,post_journal
from apps.finance.models import PaymentMethod
from apps.sales.models import RetailCashSale,RetailTill
from apps.audit_logs.models import AuditLog
from apps.audit_logs.services import record_audit
from core.constants.choices import LedgerReferenceType

COMPANY='Tafiti Retail Demo — FICTIONAL'
CASHIER='retail.cashier'
METHOD='Fictional demo cash'
ACTION='fictional_retail_demo_seeded'
PRODUCTS={
 'Grocery':[
    ('Rice 1kg',4500,3200),('Sugar 1kg',5000,3600),('Maize flour 2kg',7000,5100),
    ('Wheat flour 1kg',4800,3400),('Cooking oil 1L',8500,6500),('Salt 500g',1500,950),
    ('Dry beans 1kg',6000,4200),('Spaghetti 500g',3800,2700),('Tea leaves 100g',3500,2300),
    ('Instant coffee 100g',14500,10000),('Peanut butter 400g',9000,6500),('Oats 500g',7500,5200)],
 'Beverages':[
    ('Drinking water 500ml',1000,600),('Drinking water 1.5L',2500,1700),('Orange soda 330ml',2000,1300),
    ('Cola 500ml',2500,1600),('Mango juice 1L',6500,4500),('Pineapple juice 1L',6500,4500),
    ('Ginger drink 300ml',2500,1600),('Apple juice 250ml',3000,2000)],
 'Household':[
    ('Laundry soap 600g',4500,3000),('Washing powder 1kg',9500,7000),('Dishwashing liquid 500ml',5500,3700),
    ('Toilet tissue 4 rolls',6000,4200),('Kitchen paper 2 rolls',8500,6000),('Floor cleaner 1L',8500,6000),
    ('Scrubbing sponge 2 pack',2500,1500),('Garbage bags 10 pack',4500,3000)],
 'Personal care':[
    ('Bath soap 100g',2500,1600),('Toothpaste 100g',5500,3600),('Toothbrush medium',3000,1800),
    ('Shampoo 250ml',9500,6500),('Petroleum jelly 100g',4000,2600),('Hand wash 500ml',6500,4400),
    ('Sanitary pads 8 pack',4500,3000),('Cotton buds 100 pack',3000,1800)],
 'Snacks':[
    ('Plain biscuits 200g',3500,2200),('Crackers 150g',3000,1800),('Chocolate bar 45g',3500,2300),
    ('Potato crisps 50g',2500,1500),('Roasted peanuts 100g',3000,1900),('Popcorn 100g',2500,1500),
    ('Fruit sweets 100g',2000,1200),('Wafer biscuits 120g',2500,1600)]
}

def staff(admin,branch,department,username,role,code,password=None):
    user=get_user_model()(username=username,employee_code=code,first_name='Demo',last_name=role,is_active=True,is_staff=False,is_superuser=False)
    if password:
        validate_password(password,user=user)
        user.set_password(password)
        user.must_change_password=True
        user.temporary_password_expires_at=timezone.now()+timedelta(hours=24)
    else:user.set_unusable_password()
    user.save()
    user.groups.set([Group.objects.get(name=role)])
    emp=Employee.objects.create(user=user,branch=branch,department=department,designation=role,created_by=admin)
    return user,emp

class Command(BaseCommand):
    help='Create fictional retail catalogue, balanced opening stock/GL and one cashier in a fresh demo tenant.'
    def add_arguments(self,p):
        p.add_argument('--confirm-fictional',action='store_true')
        p.add_argument('--tenant-id',required=True)
    def handle(self,*args,**opts):
        if not opts['confirm_fictional'] or getattr(settings,'AXIS_DEPLOYMENT_PROFILE','')!='retail_preview' or not getattr(settings,'AXIS_INDUSTRY_MODULES',None) or 'retail_checkout' not in settings.AXIS_INDUSTRY_MODULES:
            raise CommandError('Requires explicit fictional confirmation and a bound retail checkout tenant.')
        marker=verified()
        if str(marker.tenant_id)!=opts['tenant_id']:raise CommandError('Tenant UUID mismatch.')
        if not Hotel.objects.filter(pk=marker.initial_company_id,name=COMPANY,is_active=True).exists() or Hotel.objects.count()!=1:
            raise CommandError('Requires the exact fictional demo company name; no changes.')
        if AuditLog.objects.filter(action=ACTION,entity_id=str(marker.tenant_id)).exists():
            self.stdout.write('Fictional demo already initialized. Existing passwords and records unchanged.');return
        password=getpass.getpass('Temporary retail.cashier password: ')
        if password!=getpass.getpass('Repeat temporary cashier password: ') or not 16<=len(password)<=256:raise CommandError('Use a matching unique password of 16–256 characters.')
        try:
            with transaction.atomic():
                lock_database()
                marker=verified()
                if AuditLog.objects.filter(action=ACTION,entity_id=str(marker.tenant_id)).exists():raise CommandError('Demo already initialized; no password reset.')
                company=Hotel.objects.get(pk=marker.initial_company_id,name=COMPANY,is_active=True)
                branches=Branch.objects.filter(hotel=company,is_active=True)
                if Branch.objects.count()!=1 or branches.count()!=1:raise CommandError('A single fresh demo branch is required.')
                branch=branches.select_for_update().get()
                User=get_user_model()
                admin=User.objects.get(username=marker.initial_admin_username,is_active=True,is_superuser=False)
                if User.objects.count()!=1 or Employee.objects.count()!=1 or not Employee.objects.filter(user=admin,branch=branch,is_active=True).exists():
                    raise CommandError('Fresh bootstrap administrator only. Existing employee accounts detected.')
                if any(q.exists() for q in (Item.objects.all(),StoreLocation.objects.all(),InventoryBalance.objects.all(),StockLedger.objects.all(),LedgerJournal.objects.all(),LedgerAccount.objects.all(),OperationalAccountMapping.objects.all(),FiscalPeriod.objects.all(),RetailOffer.objects.all(),RetailTill.objects.all(),RetailCashSale.objects.all())):
                    raise CommandError('Operational data already exists. Refusing to initialize.')
                department=Department.objects.create(name='Demo Retail Operations',created_by=admin)
                cashier,employee=staff(admin,branch,department,CASHIER,'Cashier','DEMO-CASHIER',password)
                finance,_=staff(admin,branch,department,'demo.finance','Financial Manager','DEMO-FINANCE')
                gm,_=staff(admin,branch,department,'demo.manager','General Manager','DEMO-MANAGER')
                cost,_=staff(admin,branch,department,'demo.cost','Cost Controller','DEMO-COST')
                store=StoreLocation.objects.create(branch=branch,name='Fictional Supermarket — Counter 01',is_default=True,created_by=admin)
                OutletAssignment.objects.create(employee=employee,outlet=store,is_primary=True,created_by=admin)
                parent=Category.objects.create(name='Fictional Retail',code='DEMO-RTL',created_by=admin)
                unit=UnitOfMeasure.objects.create(name='Demo piece',abbreviation='DPC',created_by=admin)
                day=timezone.localdate();opening=day-timedelta(days=1)
                FiscalPeriod.objects.create(branch=branch,name='Fictional training period',start_date=opening,end_date=day+timedelta(days=365),created_by=admin)
                total=D('0.00');count=0
                for group,products in PRODUCTS.items():
                    category=Category.objects.create(name='Demo '+group,code='DEMO-G'+str(len(Category.objects.filter(parent=parent))+1),parent=parent,created_by=admin)
                    for name,price,cost_value in products:
                        count+=1;sku=f'DEMO-{count:04d}';barcode=f'1000{count:04d}';qty=D('100');value=D(cost_value).quantize(D('.01'));extended=qty*value
                        item=Item.objects.create(category=category,name=name,sku=sku,barcode=barcode,unit='piece',base_unit=unit,business_type='resale_revenue',reorder_level=10,created_by=cost)
                        offer=RetailOffer.objects.create(store=store,item=item,unit=unit,conversion_factor=D('1'),created_by=cost)
                        RetailBarcode.objects.create(store=store,offer=offer,code=barcode)
                        RetailPrice.objects.create(offer=offer,effective_date=day,retail_price=D(price),tax_category='standard',tax_rate=D('18'),evidence='FICTIONAL training price/tax only; not a fiscal classification',created_by=cost)
                        InventoryBalance.objects.create(item=item,store=store,quantity_in_stock=qty,weighted_average_cost=value,reorder_level=10,created_by=admin)
                        InventoryBatch.objects.create(item=item,store=store,quantity=qty,remaining_quantity=qty,unit_cost=value,created_by=admin)
                        StockLedger.objects.create(item=item,store=store,quantity_in=qty,reference_type=LedgerReferenceType.STOCK_ADJUSTMENT,reference_id=marker.tenant_id,business_date=opening,unit_cost_snapshot=value,total_cost_snapshot=extended,wac_before=D('0'),wac_after=value,note='FICTIONAL opening stock; no physical inventory received',created_by=admin)
                        total+=extended
                for code,name,kind,cash in [('cash','Fictional till cash','asset',True),('inventory','Fictional inventory','asset',False),('equity','Fictional opening capital','equity',False),('revenue','Fictional retail sales','revenue',False),('tax','Fictional tax liability','liability',False),('cogs','Fictional cost of sales','expense',False)]:
                    LedgerAccount.objects.create(branch=branch,code=code,name=name,kind=kind,is_cash=cash,report_group='Fictional demo')
                z=D('0.00');cash=D('1000000.00')
                j=prepare_journal(actor=finance,branch_id=branch.pk,source_key='fictional-retail-opening-v1',business_date=opening,evidence='FICTIONAL opening assets and capital; no real money or stock',lines=[('cash',cash,z),('inventory',total,z),('equity',z,cash+total)],is_opening=True)
                approve_journal(actor=gm,branch_id=branch.pk,journal_id=j.pk)
                post_journal(actor=finance,branch_id=branch.pk,journal_id=j.pk)
                OperationalAccountMapping.objects.create(branch=branch,outlet=store,profile='pos_cash',accounts={k:k for k in ('cash','inventory','revenue','tax','cogs')},status='approved',prepared_by=finance,reviewed_by=gm,reviewed_at=timezone.now(),evidence='FICTIONAL internal-test mapping only',review_note='Synthetic independent role fixture')
                PaymentMethod.objects.get_or_create(name=METHOD,defaults={'description':'Fictional tender; no actual cash accepted','is_active':True,'created_by':admin})
                record_audit(action=ACTION,entity_type='organization.TenantInstallation',entity_id=str(marker.tenant_id),actor=admin,metadata={'fictional':True,'products':count,'units':count*100,'opening_stock_ugx':str(total),'cashier':CASHIER})
        except ValidationError as exc:raise CommandError('Demo initialization validation failed; transaction rolled back.') from exc
        self.stdout.write(json.dumps({'company':COMPANY,'cashier':CASHIER,'products':count,'units':count*100,'stock_value_ugx':str(total),'sample_barcode':'10000001','password_setup_required':True,'cash_payment_method':METHOD,'fictional':True}))
