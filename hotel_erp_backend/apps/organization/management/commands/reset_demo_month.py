"""Explicit, transactional reset for a disposable demonstration database only."""
import calendar
import json
import os
from datetime import datetime, time, timedelta
from decimal import Decimal
from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from apps.accounts.provisioning import OUTLET_ROLES
from apps.audit_logs.models import AuditLog
from apps.audit_logs.services import record_audit
from apps.customers.models import Customer
from apps.departments.models import Branch
from apps.employees.models import Employee, AttendanceRecord, PayrollProfile, PayrollPeriod, ShiftTemplate
from apps.hospitality.models import RoomType, Room, Reservation, PropertyGuest, GuestFolio, POSTable, POSCheck, POSOrderLine, POSMenuProfile
from apps.inventory.models import Item, InventoryBalance, StockLedger, StoreLocation, StockTransfer, StockTransferItem, SupplierItemPrice
from apps.materials_control.models import Recipe, RecipeIngredient, OutletAssignment, FiscalPeriod, CostCenterBudget
from apps.notifications.models import Notification
from apps.organization.models import Hotel
from apps.vendors.models import Supplier
from .reseed_operational_data import Command as BaselineCommand, CONFIRMATION_PHRASE

class Command(BaselineCommand):
    help = "Replace a disposable demo database with 21–31 days of linked synthetic operations; preserve existing users and hotel name."

    def add_arguments(self, parser):
        super().add_arguments(parser)
        parser.add_argument("--days",type=int,default=30)
        parser.add_argument("--accept-permanent-data-loss",action="store_true",help="Explicitly authorize no-backup reset of disposable demo records.")
        parser.add_argument("--target-hotel",default="",help="Exact current hotel name (required for execution).")

    def handle(self,*args,**options):
        if not 21<=options["days"]<=31:
            raise CommandError("Choose 21 to 31 days.")
        hotels=list(Hotel.objects.values_list("name",flat=True)[:2])
        if len(hotels)!=1:
            raise CommandError("Exactly one existing hotel is required. Refusing an ambiguous reset.")
        options["hotel_name"]=hotels[0]
        if options["execute"]:
            if options["target_hotel"]!=hotels[0] or options["confirm"]!="RESET-DEMO-MONTH":
                raise CommandError("Execution requires the exact --target-hotel and --confirm RESET-DEMO-MONTH.")
            if not options["once_key"].strip():
                raise CommandError("A unique --once-key is required.")
            if self._reset_marker_exists(options["once_key"].strip()):
                self.stdout.write("This demo reset key has already completed; nothing changed.")
                return
            if Branch.objects.count()>1:
                raise CommandError("Refusing to flatten multiple properties; use a separate single-property demo copy.")
            if self._is_production_database() and os.environ.get("TAFITI_DEMO_RESET_ALLOWED")!="YES":
                raise CommandError("Refusing destructive execution unless TAFITI_DEMO_RESET_ALLOWED=YES on an isolated demo database.")
            if not get_user_model().objects.filter(is_superuser=True,is_active=True).exists():
                raise CommandError("An active recovery superuser is required.")
            self.employee_states=dict(Employee.objects.values_list("user_id","is_active"))
            self.old_permissions={u.pk: set(u.user_permissions.values_list("content_type__app_label","codename")) for u in get_user_model().objects.all()}
            options["confirm"]=CONFIRMATION_PHRASE
        self.stdout.write(f"DEMO ONLY: {options['days']} days, preserving {hotels[0]!r}. Original operational and audit records will be deleted; without a backup they cannot be recovered.")
        super().handle(*args,**options)

    def _prepare_backup(self, is_production, options):
        if options["accept_permanent_data_loss"]:
            if options["backup"] or options["external_backup_confirmed"] or options["skip_backup"]:
                raise CommandError("Do not combine permanent-data-loss consent with backup flags.")
            self.stdout.write(self.style.WARNING("NO BACKUP: operator explicitly accepted permanent loss of existing demo records."))
            return
        super()._prepare_backup(is_production, options)

    def _after_verified_baseline(self, seeded, options):
        branch, hotel, admin = seeded["branch"], seeded["hotel"], seeded["created_by"]
        for uid, active in self.employee_states.items():
            Employee.objects.filter(user_id=uid).update(is_active=active)
        for uid, expected in self.old_permissions.items():
            actual=set(get_user_model().objects.get(pk=uid).user_permissions.values_list("content_type__app_label","codename"))
            if actual!=expected:
                raise CommandError("Direct user permissions changed; rolling back.")
        employees=list(Employee.objects.filter(branch=branch,is_active=True,user__is_active=True).select_related("user","department").order_by("pk"))
        if len(employees)<3:
            raise CommandError("At least three active employee-linked accounts are required for distinct demo actors. Nothing committed.")
        end=timezone.localdate()
        start=end-timedelta(days=options["days"]-1)
        call_command("seed_historical_operations",hotel=hotel.name,branch=branch.branch_code,days=options["days"],
                     batch_key="DEMO-MONTH",commit=True,verbosity=0)
        # The legacy baseline uses contact examples; replace every supplier and
        # customer addressable contact with reserved, non-deliverable demo data.
        for i, supplier in enumerate(Supplier.objects.order_by("pk"),1):
            Supplier.objects.filter(pk=supplier.pk).update(email=f"supplier-{i}@example.invalid",phone="",notes="Synthetic demonstration supplier. Do not contact.")
        for i, customer in enumerate(Customer.objects.order_by("pk"),1):
            Customer.objects.filter(pk=customer.pk).update(email=f"guest-{i}@example.invalid",phone="",notes="Synthetic demonstration customer. Do not contact.")
        self._seed_front_office(branch,employees,admin,start,end)
        self._seed_people(branch,employees,admin,start,end)
        self._seed_outlet(seeded,employees,admin,start,end)
        self._seed_controls(branch,employees,admin,start,end)
        # Financial evidence remains marked as sample; don't manufacture auth,
        # external payment confirmations, backup evidence or bank credentials.
        record_audit(actor=admin,action="demo_month_seeded",entity_type="DemoDataset",entity_id=str(hotel.pk),
                     metadata={"synthetic":True,"start":start.isoformat(),"end":end.isoformat(),"days":options["days"],"no_backup_authorized":bool(options["accept_permanent_data_loss"])})
        self._verify_stock()
        labels={a.label for a in apps.get_app_configs() if a.name.startswith("apps.")}
        coverage={m._meta.label:m._default_manager.count() for m in apps.get_models() if m._meta.app_label in labels and m._meta.managed and not m._meta.proxy}
        self.stdout.write(json.dumps({"synthetic":True,"days":options["days"],"populated_models":sum(n>0 for n in coverage.values()),"empty_models":[k for k,v in sorted(coverage.items()) if not v],"counts":coverage},sort_keys=True))

    def _seed_front_office(self,branch,employees,admin,start,end):
        receptionist=next((e for e in employees if e.user.groups.filter(name__in=["Receptionist","Front Office Manager"]).exists()),employees[0])
        types=[RoomType.objects.create(branch=branch,code=code,name=name,capacity=cap,created_by=admin) for code,name,cap in [("STD","Standard",2),("DLX","Deluxe",2),("SUI","Suite",4)]]
        rooms=[Room.objects.create(branch=branch,room_type=types[i%3],number=str(101+i),floor="1" if i<12 else "2",housekeeping_status="clean",created_by=admin) for i in range(24)]
        for i in range(36):
            guest=Customer.objects.create(name=f"Demo Guest {i+1:02d}",email=f"stay-{i+1}@example.invalid",notes="Fictional guest for demonstration.",created_by=admin)
            PropertyGuest.objects.create(branch=branch,customer=guest,registered_by=receptionist,created_by=admin)
            room=rooms[i%24]
            if i<24:
                arrival=start+timedelta(days=i%max(1,(end-start).days-4))
                departure=arrival+timedelta(days=2+i%3)
                status=Reservation.STATUS_CHECKED_OUT
            elif i<32:
                arrival=end-timedelta(days=1)
                departure=end+timedelta(days=2)
                status=Reservation.STATUS_CHECKED_IN
                room.status=Room.STATUS_OCCUPIED
                room.save(update_fields=["status","updated_at"])
            else:
                arrival=end+timedelta(days=2+i%3)
                departure=arrival+timedelta(days=3)
                status=Reservation.STATUS_RESERVED
            checked=status in (Reservation.STATUS_CHECKED_IN,Reservation.STATUS_CHECKED_OUT)
            res=Reservation(branch=branch,customer=guest,room=room,reference=f"DEMO-RES-{i+1:04d}",arrival_date=arrival,departure_date=departure,
                 adults=1+i%2,status=status,checked_in_by=receptionist if checked else None,
                 checked_in_at=timezone.make_aware(datetime.combine(arrival,time(14))) if checked else None,
                 notes="DEMO: simulated guest stay.",created_by=admin)
            res.full_clean()
            res.save()
            if status==Reservation.STATUS_CHECKED_IN:
                folio=GuestFolio(branch=branch,reservation=res,opened_by=receptionist,created_by=admin)
                folio.full_clean()
                folio.save()

    def _seed_people(self,branch,employees,admin,start,end):
        shift=ShiftTemplate.objects.create(branch=branch,name="Demo morning shift",starts_at=time(7),ends_at=time(16),unpaid_break_minutes=60,created_by=admin)
        for i,emp in enumerate(employees):
            PayrollProfile.objects.create(employee=emp,basic_salary=Decimal(650000+i%6*175000),created_by=admin)
            for offset in range((end-start).days+1):
                day=start+timedelta(days=offset)
                if emp.date_joined and day<emp.date_joined:continue
                rest=(offset+i)%7==6
                row=AttendanceRecord(employee=emp,work_date=day,shift=shift,status=AttendanceRecord.STATUS_REST if rest else AttendanceRecord.STATUS_PRESENT,
                                     worked_hours=Decimal(0 if rest else 8),note="Synthetic attendance; not approved for real payroll.",created_by=admin)
                row.full_clean()
                row.save()
        PayrollPeriod.objects.create(branch=branch,year=end.year,month=end.month,note="DEMO draft; not calculated, approved or posted.",created_by=admin)

    def _seed_outlet(self,seeded,employees,admin,start,end):
        branch=seeded["branch"]
        main=seeded["store"]
        outlet=StoreLocation.objects.create(branch=branch,name="Restaurant & Bar",enable_menu_planning=True,created_by=admin)
        for employee in employees:
            if employee.user.groups.filter(name__in=OUTLET_ROLES).exists():
                OutletAssignment.objects.create(employee=employee,outlet=outlet,is_primary=True,created_by=admin)
        tables=[POSTable.objects.create(branch=branch,outlet=outlet,code=f"T{i:02d}",name=f"Table {i}",seats=4,sort_order=i,created_by=admin) for i in range(1,13)]
        recipes=[]
        actor=employees[0]
        items=list(Item.objects.filter(sku__in=["HIST-WATER-500","HIST-SODA-300","HIST-BEER-500"]).order_by("sku"))
        for i,item in enumerate(items):
            recipe=Recipe.objects.create(code=f"DEMO-MENU-{i+1}",name=item.name,outlet=outlet,production_department=actor.department,
                            yield_quantity=Decimal(1),target_food_cost_percent=Decimal(62),selling_price=Decimal([6000,2500,1500][i]),note="Synthetic menu item.",created_by=admin)
            RecipeIngredient.objects.create(recipe=recipe,item=item,unit=item.base_unit,quantity=Decimal(1),created_by=admin)
            recipe.publish(admin)
            POSMenuProfile.objects.create(recipe=recipe,category="Beverages",description="Demo beverage")
            recipes.append(recipe)
        if items:
            transfer=StockTransfer.objects.create(from_store=main,to_store=outlet,requested_by=actor,required_date=end,note="DEMO replenishment for restaurant.",created_by=admin)
            for item in items:
                StockTransferItem.objects.create(stock_transfer=transfer,item=item,unit=item.base_unit,quantity=Decimal(24),created_by=admin)
            transfer.approve(approved_by=employees[2])
            transfer.dispatch(dispatched_by=employees[1])
            transfer.receive(received_by=actor)
        for i,table in enumerate(tables[:4]):
            check=POSCheck.objects.create(branch=branch,outlet=outlet,table=table,reference=f"DEMO-POS-OPEN-{i+1}",opened_by=actor,pax=2,notes="DEMO open check; no payment or posting.",created_by=admin)
            for j,recipe in enumerate(recipes):
                POSOrderLine.objects.create(pos_check=check,recipe=recipe,client_reference=f"DEMO-{i}-{j}",item_name_snapshot=recipe.name,quantity=Decimal(1),unit_price_snapshot=recipe.selling_price,line_total=recipe.selling_price,entered_by=actor,created_by=admin)
        suppliers=list(Supplier.objects.order_by("pk")[:3])
        for item in Item.objects.filter(sku__startswith="HIST-"):
            balance=InventoryBalance.objects.get(store=main,item=item)
            for i,supplier in enumerate(suppliers):
                cost=(balance.weighted_average_cost*Decimal(100+i*5)/100).quantize(Decimal("0.01"))
                if cost>0:
                    SupplierItemPrice.objects.get_or_create(supplier=supplier,item=item,defaults={"unit":item.base_unit,"unit_price":cost,"last_quoted_at":start,"effective_from":start,"quotation_valid_until":end+timedelta(days=30),"lead_time_days":i+1,"quotation_reference":f"DEMO-Q-{item.sku}-{i+1}","created_by":admin})

    def _seed_controls(self,branch,employees,admin,start,end):
        month=start.replace(day=1)
        while month<=end:
            last=month.replace(day=calendar.monthrange(month.year,month.month)[1])
            FiscalPeriod.objects.create(branch=branch,name=month.strftime("Demo %B %Y"),start_date=month,end_date=last,created_by=admin)
            for dept in {e.department for e in employees}:
                CostCenterBudget.objects.create(branch=branch,department=dept,period_month=month,spending_cap=Decimal("6000000"),note="Synthetic demonstration budget.",created_by=admin)
            month=last+timedelta(days=1)
        for employee in employees:
            Notification.objects.create(employee=employee,title="Demo dataset ready",message="All generated transactions and guest records are fictional.",created_by=admin)

    def _verify_stock(self):
        for balance in InventoryBalance.objects.all():
            totals=StockLedger.objects.filter(item=balance.item,store=balance.store).aggregate(inbound=Sum("quantity_in"),outbound=Sum("quantity_out"))
            net=(totals["inbound"] or Decimal(0))-(totals["outbound"] or Decimal(0))
            if net!=balance.quantity_in_stock or net<0:
                raise CommandError("Demo stock ledger does not reconcile; rolling back the reset.")
