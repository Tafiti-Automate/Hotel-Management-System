"""Role-aware synthetic queue enrichment. Never use on actual hotel books."""
import json
from datetime import date,timedelta
from decimal import Decimal as D
from django.core.management.base import BaseCommand,CommandError
from django.db import transaction
from django.utils import timezone
from apps.organization.models import Hotel
from apps.departments.models import Branch
from apps.employees.models import Employee,LeaveRequest,SalaryAdvance
from apps.audit_logs.models import AuditLog
from apps.audit_logs.services import record_audit
from apps.inventory.models import StoreLocation,InventoryBalance,StoreRequisition,StoreRequisitionItem,StoreKeeperAssignment
from apps.procurement.models import PurchaseRequisition,RequisitionItem,VendorQuotation,VendorQuotationItem,PurchaseOrder,PurchaseOrderItem,GoodsReceiptNote,GoodsReceiptItem,GoodsInspection,GoodsInspectionItem,SupplierReturnRequest
from apps.procurement.views import scope_purchase_orders_for_user,scope_grn_evidence_for_user,current_lpo_approval_queue
from apps.finance.models import SupplierInvoice
from apps.hospitality.models import POSCheck,POSOrderLine,Room,Reservation
from apps.hospitality.services import dispatch_kitchen_order_ticket,transition_kitchen_order_ticket,change_room_condition
from apps.materials_control.models import OutletAssignment
from apps.notifications.models import Notification
from apps.vendors.models import Supplier
from core.constants.choices import PRStatus,POStatus,GoodsReceiptStatus,GoodsInspectionStatus

KEY="demo_role_queues_v1"
PREFIX="SYNTHETIC ROLE DEMO:"
ROLES=("System Administrator","HR Manager","Payroll Officer","Department Supervisor","Department Head","Cost Controller","Store Keeper","Procurement Manager","Financial Manager","Accounts Payable Clerk","General Manager","Receiving Clerk","Receptionist","Reservations Agent","Front Office Manager","Housekeeper","Housekeeping Supervisor","Bartender","Waiter","Cashier","Bar Supervisor","F&B Manager","Chef")

class Command(BaseCommand):
    help="Populate existing synthetic hotel with role-specific action queues, without a reset. Dry run by default."
    def add_arguments(self,p):
        p.add_argument("--execute",action="store_true")
        p.add_argument("--confirm",default="")
        p.add_argument("--target-hotel",default="")

    @transaction.atomic
    def handle(self,*args,**o):
        hotels=list(Hotel.objects.all()[:2])
        if len(hotels)!=1:raise CommandError("Exactly one hotel required.")
        hotel=hotels[0]
        branch=Branch.objects.select_for_update().get(hotel=hotel)
        marker=AuditLog.objects.filter(action="demo_month_seeded",entity_type="DemoDataset",entity_id=str(hotel.pk),metadata__synthetic=True).first()
        if not marker:raise CommandError("Existing verified synthetic demo dataset required. No changes.")
        if AuditLog.objects.filter(action=KEY,entity_id=str(hotel.pk)).exists():
            self.stdout.write("Role demo already populated. No changes.");return
        emps=list(Employee.objects.filter(branch=branch,is_active=True,user__is_active=True).select_related("user","department").prefetch_related("user__groups").order_by("pk"))
        by_role={r:[e for e in emps if r in {g.name for g in e.user.groups.all()}] for r in ROLES}
        def actor(*roles):
            return next((e for r in roles for e in by_role.get(r,[])),None)
        cc=actor("Cost Controller");pm=actor("Procurement Manager");fm=actor("Financial Manager");gm=actor("General Manager");receivers=by_role["Receiving Clerk"];keepers=by_role["Store Keeper"]
        if not all((cc,pm,fm,gm,receivers,keepers)) or len({cc.pk,pm.pk,fm.pk,gm.pk})!=4:
            raise CommandError("Need active distinct Cost Controller, Procurement Manager, Financial Manager, General Manager, Receiving Clerk and Store Keeper in the demo property.")
        admin=marker.actor or cc.user
        store=StoreLocation.objects.get(branch=branch,name="Main Store")
        if not StoreKeeperAssignment.objects.filter(store=store,employee__in=keepers,is_active=True).exists():
            raise CommandError("Main Store must have an assigned Store Keeper.")
        keeper=StoreKeeperAssignment.objects.filter(store=store,employee__in=keepers,is_active=True).first().employee
        supplier_rows=list(Supplier.objects.filter(is_active=True,email__endswith="@example.invalid").order_by("name"))
        balances=list(InventoryBalance.objects.filter(store=store,item__sku__startswith="HIST-",weighted_average_cost__gt=0).select_related("item__base_unit").order_by("item__sku"))
        if len(supplier_rows)<3 or len(balances)<3:raise CommandError("Existing demo suppliers and valued articles required.")
        old_grns=GoodsReceiptNote.objects.filter(purchase_order__requisition__branch=branch,delivery_note_no__startswith="HIST-",note="Delivery received in good condition.",status=GoodsReceiptStatus.POSTED)
        self.stdout.write(json.dumps({"hotel":hotel.name,"roles":{r:len(v) for r,v in by_role.items()},"historical_grns":old_grns.count(),"new_lpo_queues":19,"planned_rejected_reports":3,"dry_run":not o["execute"]},sort_keys=True))
        if not o["execute"]:return
        if o["confirm"]!="POPULATE-SYNTHETIC-ROLES" or o["target_hotel"]!=hotel.name:raise CommandError("Exact hotel name and confirmation required.")
        today=timezone.localdate()
        # Correct only explicitly generated synthetic records. Never touch real
        # GRNs, quantities, stock movements, accounting journals or payments.
        repaired=[]
        for i,g in enumerate(old_grns.order_by("received_date","pk")):
            if g.received_by_id in {x.pk for x in receivers}:continue
            clerk=receivers[i%len(receivers)]
            repaired.append({"grn":str(g.pk),"before":str(g.received_by_id),"after":str(clerk.pk)})
            GoodsReceiptNote.objects.filter(pk=g.pk).update(received_by=clerk)
            GoodsInspection.objects.filter(goods_receipt=g).update(inspected_by=clerk)
        if repaired:record_audit(actor=admin,action="demo_receiving_attribution_corrected",entity_type="DemoDataset",entity_id=str(hotel.pk),metadata={"synthetic":True,"changes":repaired})
        requester=actor("Department Supervisor","Department Head","Store Keeper") or keeper
        result={"reassigned_grns":len(repaired),"lpos":0,"rejections":0,"unposted_grns":0,"draft_invoices":0,"department_requests":0,"leave_requests":0,"salary_advances":0,"kots":0,"housekeeping_updates":0}
        # 19 separate purchase documents: 2 at each approval stage,
        # 6 outstanding deliveries, 3 partially inspected and 3 rejected,
        # plus one approved order ready for Procurement to release.
        stages=[0,0,1,1,2,2,3]+[4]*6+[5]*3+[6]*3
        for index,stage in enumerate(stages):
            bal=balances[index%len(balances)];item=bal.item;unit=item.base_unit
            qty=D(20+5*(index%3));cost=bal.weighted_average_cost.quantize(D(".01"))
            supplier=supplier_rows[index%len(supplier_rows)]
            req=PurchaseRequisition.objects.create(hotel=hotel,branch=branch,requester=requester,department=requester.department,preferred_supplier=supplier,status=PRStatus.APPROVED,reason=PREFIX+" replenishment for upcoming guest service",control_notes=PREFIX+" simulated approved requisition",approved_at=timezone.now(),created_by=requester.user)
            reqline=RequisitionItem.objects.create(requisition=req,item=item,unit=unit,quantity=qty,approved_quantity=qty,estimated_unit_cost=cost,created_by=requester.user)
            for j,vendor in enumerate([supplier]+[s for s in supplier_rows if s.pk!=supplier.pk][:2]):
                quote=VendorQuotation.objects.create(requisition=req,supplier=vendor,payment_terms="Net 30",delivery_date=today+timedelta(days=j+1),evaluation_notes=PREFIX+" comparative offer",created_by=pm.user)
                VendorQuotationItem.objects.create(quotation=quote,requisition_item=reqline,item=item,unit=unit,quantity=qty,unit_price=cost+D(100*j),delivery_days=j+1,selected=j==0,selection_reason="Synthetic lowest compliant offer" if j==0 else "",created_by=pm.user)
            order=PurchaseOrder.objects.create(requisition=req,supplier=supplier,ordered_by=pm,store=store,expected_date=today+timedelta(days=index%4),note=PREFIX+" no external supplier transmission",created_by=pm.user)
            line=PurchaseOrderItem.objects.create(purchase_order=order,requisition_item=reqline,item=item,unit=unit,quantity=qty,unit_cost=cost,destination_store=store,created_by=pm.user)
            order.refresh_from_db()
            order.submit_for_approval()
            for step,approver in zip(order.approval_workflow.order_by("stage"),(pm,fm,gm)):
                if step.stage>min(stage,3):break
                step.approve(comments=PREFIX+" simulated approval",decided_by=approver.user)
            order.refresh_from_db()
            result["lpos"]+=1
            if stage<4:continue
            # Snapshot of an internally issued synthetic LPO; no email, PDF
            # print evidence, external acknowledgement or bank action.
            if order.status!=POStatus.APPROVED:raise CommandError("Demo approval workflow failed.")
            order.status=POStatus.ISSUED;order.sent_at=timezone.now();order.sent_by=pm;order.sent_to_email="";order.email_status="not_sent"
            order.save(update_fields=["status","sent_at","sent_by","sent_to_email","email_status","updated_at"])
            order.record_activity(action="demo_internal_release",actor=pm.user,comments=PREFIX+" simulated handoff, not a supplier transmission",previous_status=POStatus.APPROVED,new_status=POStatus.ISSUED)
            if stage==4:continue
            clerk=receivers[index%len(receivers)]
            physical=qty if stage==6 else qty/2
            receipt=GoodsReceiptNote.objects.create(purchase_order=order,received_by=clerk,received_date=today,delivery_note_no=f"DEMO-ROLE-DN-{index+1:02d}",note=PREFIX+" physical count scenario",created_by=clerk.user)
            rline=GoodsReceiptItem.objects.create(goods_receipt=receipt,purchase_order_item=line,item=item,store=store,quantity_received=physical,unit_cost=cost,created_by=clerk.user)
            inspect=GoodsInspection.objects.create(goods_receipt=receipt,inspected_by=clerk,inspection_date=today,status=GoodsInspectionStatus.PENDING,delivery_note_no=receipt.delivery_note_no,remarks=PREFIX+" receiving quality scenario",created_by=clerk.user)
            rejected=rline.base_quantity if stage==6 else D("0")
            GoodsInspectionItem.objects.create(inspection=inspect,goods_receipt_item=rline,item=item,quantity_received=rline.base_quantity,quantity_accepted=rline.base_quantity-rejected,quantity_rejected=rejected,rejection_reason="Synthetic damaged packaging" if rejected else "",created_by=clerk.user)
            receipt.refresh_from_db();receipt.blind_count_locked_at=timezone.now();receipt.save(update_fields=["blind_count_locked_at","updated_at"])
            order.update_receipt_status()
            if rejected:
                # All rejected: posting recognizes zero stock and no payable.
                receipt.post_to_inventory(posted_by=keeper)
                request=SupplierReturnRequest(goods_receipt=receipt,goods_receipt_item=rline,store=store,reported_by=clerk,quantity=rejected,source=SupplierReturnRequest.SOURCE_RECEIVING,reason="Synthetic damaged packaging",evidence_note=PREFIX+" rejected before entering stock",created_by=clerk.user)
                request.full_clean();request.save()
                Notification.objects.create(employee=cc,title="Demo rejected goods awaiting review",message=f"{receipt.grn_number}: {item.name}; rejected {rejected} base units.",created_by=clerk.user)
                result["rejections"]+=1
            else:
                # Awaiting Stores posting, intentionally no accepted inventory
                # movement or posted GL. AP may match after receipt posting.
                SupplierInvoice.objects.create(supplier=supplier,purchase_order=order,invoice_number=f"DEMO-ROLE-INV-{index+1:02d}",invoice_date=today,due_date=today+timedelta(days=30),subtotal=physical*cost,tax_amount=D("0"),status=SupplierInvoice.STATUS_DRAFT,match_notes=PREFIX+" awaiting receipt posting and match",created_by=(actor("Accounts Payable Clerk") or fm).user)
                result["unposted_grns"]+=1;result["draft_invoices"]+=1
        for i,emp in enumerate(by_role["Department Supervisor"]):
            head=next((e for e in by_role["Department Head"] if e.department_id==emp.department_id and e.pk!=emp.pk),None)
            for j in range(3):
                item=balances[(i+j)%len(balances)].item
                request=StoreRequisition.objects.create(department=emp.department,store=store,requested_by=emp,purpose=PREFIX+" daily department replenishment",created_by=emp.user)
                StoreRequisitionItem.objects.create(requisition=request,item=item,unit=item.base_unit,quantity_requested=D(2+j),created_by=emp.user)
                request.submit(actor=emp.user)
                if head and j==2:request.approve_department(approved_by=head,comments=PREFIX+" ready for Stores")
                result["department_requests"]+=1
        # Unapproved HR documents are intentionally actionable, not payroll or
        # cash postings. Future dates do not contradict historical attendance.
        for i,emp in enumerate(emps):
            if i%4==0:
                first=today+timedelta(days=7+i)
                leave=LeaveRequest(employee=emp,leave_type="annual",start_date=first,end_date=first+timedelta(days=1),days=D(2),reason=PREFIX+" future annual leave request",created_by=emp.user)
                leave.full_clean();leave.save();result["leave_requests"]+=1
            if i%6==0:
                advance=SalaryAdvance(employee=emp,principal_amount=D("150000"),monthly_installment=D("50000"),balance=D("150000"),reason=PREFIX+" pending staff advance",created_by=emp.user)
                advance.full_clean();advance.save();result["salary_advances"]+=1
        chef=actor("Chef");sender=actor("Waiter","Bartender","Cashier")
        if sender and sender.user.has_perm("hospitality.add_kitchenorderticket"):
            checks=POSCheck.objects.filter(branch=branch,reference__startswith="DEMO-POS-OPEN-",status=POSCheck.STATUS_OPEN).order_by("reference")
            for i,check in enumerate(checks):
                if not OutletAssignment.objects.filter(employee=sender,outlet=check.outlet,is_active=True).exists():continue
                if check.kitchen_tickets.exists():continue
                POSCheck.objects.filter(pk=check.pk).update(opened_by=sender,assigned_waiter=sender if sender in by_role["Waiter"] else None)
                POSOrderLine.objects.filter(pos_check=check,kitchen_ticket__isnull=True).update(entered_by=sender)
                ticket=dispatch_kitchen_order_ticket(sender.user,check)
                if chef and chef.user.has_perm("hospitality.change_kitchenorderticket") and OutletAssignment.objects.filter(employee=chef,outlet=check.outlet,is_active=True).exists():
                    for operation in ("seen","start","ready")[:i%4]:ticket=transition_kitchen_order_ticket(chef.user,ticket,operation)
                result["kots"]+=1
        housekeeping=actor("Housekeeper","Housekeeping Supervisor","Front Office Manager")
        if housekeeping and housekeeping.user.has_perm("hospitality.change_room"):
            rooms=Room.objects.filter(branch=branch,status=Room.STATUS_VACANT,housekeeping_status="clean").exclude(reservations__status__in=[Reservation.STATUS_RESERVED,Reservation.STATUS_CHECKED_IN]).order_by("number")[:4]
            for room in rooms:
                change_room_condition(housekeeping.user,room,"dirty",PREFIX+" departure cleaning required")
                result["housekeeping_updates"]+=1
        # Read-only role visibility checks use the exact production scopes.
        result["receiving_visibility"]={e.user.username:{"issued_orders":scope_purchase_orders_for_user(PurchaseOrder.objects.all(),e.user).count(),"owned_grns":scope_grn_evidence_for_user(GoodsReceiptNote.objects.all(),e.user,branch_path="purchase_order__requisition__branch",receiving_owner_path="received_by").count(),"return_reports":SupplierReturnRequest.objects.filter(reported_by=e).count()} for e in receivers}
        result["approval_queues"]={r:current_lpo_approval_queue(scope_purchase_orders_for_user(PurchaseOrder.objects.all(),e.user),e.user,r).count() for r,e in (("Procurement Manager",pm),("Financial Manager",fm),("General Manager",gm))}
        if sum(v["issued_orders"] for v in result["receiving_visibility"].values())==0 or sum(v["owned_grns"] for v in result["receiving_visibility"].values())==0 or not all(result["approval_queues"].values()):
            raise CommandError("Required role visibility check failed; rolling back.")
        record_audit(actor=admin,action=KEY,entity_type="DemoDataset",entity_id=str(hotel.pk),metadata={"synthetic":True,"counts":result})
        self.stdout.write(json.dumps(result,sort_keys=True));self.stdout.write(self.style.SUCCESS("Role demo populated without resetting operational records or posting new cash transactions."))
