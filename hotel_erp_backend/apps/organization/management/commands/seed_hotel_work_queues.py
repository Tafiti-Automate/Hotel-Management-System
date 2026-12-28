"""Populate current, role-owned work queues only in an isolated evaluation tenant."""
import json
import uuid
from collections import Counter
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Sum
from django.test import override_settings
from django.urls import resolve
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.management.commands.provision_hotel_staff import ACTION as STAFF_ACTION, PREFIX as STAFF_PREFIX, ROLES
from apps.audit_logs.models import AuditLog
from apps.audit_logs.services import record_audit
from apps.departments.models import Branch
from apps.finance.ledger_models import LedgerAccount, LedgerJournal, LedgerLine
from apps.finance.ledger_service import approve_journal, post_journal, prepare_journal
from apps.finance.models import SupplierInvoice
from apps.inventory.models import InventoryBalance, StoreKeeperAssignment, StockLedger, StoreLocation, StoreRequisition, SupplierItemPrice, SupplierPriceQuoteProposal
from apps.materials_control.models import FiscalPeriod
from apps.organization.management.commands.bootstrap_tenant import lock_database
from apps.organization.management.commands.seed_hotel_history import ACTION as HISTORY_ACTION, PREFIX as HISTORY_PREFIX
from apps.organization.tenant_binding import verified
from apps.procurement.models import GoodsReceiptNote, PurchaseOrder, PurchaseRequisition
from core.combined_workspace import branch_sector
from core.constants.choices import ApprovalStatus, GoodsReceiptStatus, LedgerReferenceType, POStatus, PRStatus, StoreRequisitionStatus

ACTION = "hotel_operational_queues_created"
TAG = "Hotel operational evaluation"
EVIDENCE = "Synthetic isolated evaluation transaction; no external supplier delivery, tax invoice or payment."
ZERO = Decimal("0")
REQUIRED = ("supervisor", "hod", "storekeeper", "procurement", "costcontroller", "finance", "manager", "receiving", "payables")
STAGES = ("sourcing", "allocation", "draft", "purchasing", "finance", "management", "approved", "receiving", "receiving", "invoice_draft", "invoice_matched")


def post(user, path, data=None, expected=200, pdf=False):
    url = "/api/v1/" + path.strip("/") + "/"
    match = resolve(url)
    request = APIRequestFactory().post(url, data or {}, format="json",
        HTTP_ACCEPT="application/pdf" if pdf else "application/json")
    force_authenticate(request, user=user)
    response = match.func(request, *match.args, **match.kwargs)
    if response.status_code != expected:
        raise CommandError(f"{path}: expected {expected}, received {response.status_code}: {getattr(response, 'data', '')}")
    return getattr(response, "data", None)


class Command(BaseCommand):
    help = "Preview, rehearse or create active Hotel staff work queues after the historical import."

    def add_arguments(self, parser):
        parser.add_argument("--tenant-id", required=True)
        parser.add_argument("--branch-id", required=True)
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument("--apply", action="store_true")
        mode.add_argument("--rehearse", action="store_true")
        parser.add_argument("--confirm-isolated", action="store_true")
        parser.add_argument("--confirm-synthetic", action="store_true")

    def handle(self, *args, **options):
        try:
            tenant, branch_id = uuid.UUID(options["tenant_id"]), uuid.UUID(options["branch_id"])
        except (TypeError, ValueError) as exc:
            raise CommandError("Valid tenant and branch UUIDs required.") from exc
        writing = options["apply"] or options["rehearse"]
        if writing and not (options["confirm_isolated"] and options["confirm_synthetic"]):
            raise CommandError("Both isolated and synthetic confirmations are required.")
        if getattr(settings, "AXIS_DEPLOYMENT_PROFILE", "") != "combined":
            raise CommandError("Requires a combined deployment.")
        with transaction.atomic():
            if writing:
                lock_database()
            marker = verified()
            if marker.tenant_id != tenant or branch_sector(branch_id) != "hospitality":
                raise CommandError("Tenant mismatch or wrong workspace.")
            candidates = Branch.objects.filter(pk=branch_id, hotel_id=marker.initial_company_id, is_active=True, name="Hotel")
            branch = (candidates.select_for_update() if writing else candidates).first()
            if not branch or branch.hotel.currency != "UGX":
                raise CommandError("Expected the bound active UGX Hotel branch.")
            scope = AuditLog.objects.filter(entity_id=str(branch.pk), metadata__synthetic=True)
            if scope.filter(action=ACTION).exists():
                self.stdout.write("Hotel current work queues already exist; no changes.")
                return
            if not scope.filter(action=HISTORY_ACTION).exists():
                raise CommandError("Complete the reconciled synthetic Hotel inventory history first.")
            users = self.staff(branch)
            today = timezone.localdate()
            if FiscalPeriod.objects.filter(branch=branch, status=FiscalPeriod.STATUS_OPEN,
                    start_date__lte=today, end_date__gte=today).count() != 1:
                raise CommandError("Exactly one open Hotel fiscal period covering today is required.")
            if LedgerAccount.objects.filter(branch=branch, code__in=("inventory", "payable"), is_active=True).count() != 2:
                raise CommandError("The imported inventory and payable ledger accounts are required.")
            stores = {}
            for key, name in (("main", "Hotel Main Store"), ("kitchen", "Hotel Kitchen Store")):
                stores[key] = StoreLocation.objects.filter(branch=branch, name=name, is_active=True, is_virtual_transit=False).first()
                if not stores[key] or not StoreKeeperAssignment.objects.filter(store=stores[key], employee=users["storekeeper"].employee_profile, is_active=True).exists():
                    raise CommandError(f"Assign {name} to the provisioned Store Keeper first.")
            if users["supervisor"].employee_profile.department_id != users["hod"].employee_profile.department_id:
                raise CommandError("Department Supervisor and Head must belong to the same department.")
            # Only the catalogue previously generated for this isolated Hotel is eligible.
            balances = InventoryBalance.objects.filter(store=stores["main"], item__sku__startswith=HISTORY_PREFIX,
                item__is_active=True, item__batch_tracking=False, item__expiry_tracking=False,
                quantity_in_stock__gt=0).select_related("item", "item__base_unit").order_by("item__sku")
            products = [b.item for b in balances if b.item.base_unit_id and SupplierItemPrice.objects.filter(
                item=b.item, supplier__supplier_code__startswith=HISTORY_PREFIX, supplier__is_active=True,
                is_active=True, effective_from__lte=today, currency="UGX", quotation_valid_until__isnull=True).exists()]
            kitchen = InventoryBalance.objects.filter(store=stores["kitchen"], item__sku__startswith=HISTORY_PREFIX,
                item__is_active=True, quantity_in_stock__gt=0).select_related("item", "item__base_unit").order_by("item__sku").first()
            if not products or not kitchen or not kitchen.item.base_unit_id:
                raise CommandError("Expected imported main-store and kitchen articles with base units and valid prices.")
            plan = {"branch": branch.name, "business_date": str(today), "synthetic": True,
                "department_requests": {"draft": 2, "pending_department_approval": 2, "submitted": 2},
                "purchase_pipeline": dict(Counter(STAGES)), "supplier_price_proposals": 2,
                "new_receipts": 2, "new_supplier_invoices": 2, "external_payments": 0}
            if not writing:
                self.stdout.write(json.dumps({"preview_only": True, **plan}, indent=2))
                return
            original_save = AuditLog.save
            def marked(entry, *a, **kw):
                entry.metadata = {**(entry.metadata or {}), "synthetic": True, "source": ACTION}
                return original_save(entry, *a, **kw)
            with patch.object(AuditLog, "save", marked), override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"):
                totals = self.populate(branch, users, stores, products, kitchen.item, today)
                result = {**plan, **totals}
                record_audit(action=ACTION, entity_type="departments.Branch", entity_id=str(branch.pk), metadata=result, actor=users["manager"])
            if options["rehearse"]:
                transaction.set_rollback(True)
        self.stdout.write(self.style.SUCCESS("HOTEL WORK QUEUE REHEARSAL PASSED (ROLLED BACK)" if options["rehearse"] else "HOTEL ROLE WORK QUEUES CREATED AND RECONCILED"))
        self.stdout.write(json.dumps(result, indent=2))

    def staff(self, branch):
        actors = {}
        for key in REQUIRED:
            user = get_user_model().objects.filter(username=STAFF_PREFIX+key, is_active=True, is_superuser=False, is_staff=False).first()
            employee = getattr(user, "employee_profile", None)
            if (not employee or not employee.is_active or employee.branch_id != branch.pk
                or not user.groups.filter(name=ROLES[key][0]).exists()
                or not AuditLog.objects.filter(action=STAFF_ACTION, entity_id=str(user.pk), metadata__branch=str(branch.pk)).exists()):
                raise CommandError("Provision the managed Hotel staff account "+STAFF_PREFIX+key+" first.")
            actors[key] = user
        return actors

    def populate(self, branch, users, stores, products, kitchen, today):
        supervisor, head, keeper = (users[k] for k in ("supervisor", "hod", "storekeeper"))
        buyer, finance, gm, receiver, ap = (users[k] for k in ("procurement", "finance", "manager", "receiving", "payables"))
        department_ids = []
        for index, stage in enumerate(("draft", "draft", "head", "head", "stores", "stores"), 1):
            row = post(supervisor, "store-requisitions", {"purpose": f"{TAG} · Kitchen shift supplies {index}", "store": str(stores["kitchen"].pk)}, 201)
            pk = row["id"]; department_ids.append(pk)
            line = post(supervisor, "store-requisition-items", {"requisition": pk, "item": str(kitchen.pk),
                "unit": str(kitchen.base_unit_id), "quantity_requested": str(index+2)}, 201)
            if stage != "draft":
                post(supervisor, f"store-requisitions/{pk}/submit")
            if stage == "stores":
                post(head, f"store-requisitions/{pk}/department-approve", {"items": [{"id": line["id"], "approved_quantity": str(index+2)}], "comments": EVIDENCE})
        counts = Counter(StoreRequisition.objects.filter(pk__in=department_ids).values_list("status", flat=True))
        if counts != Counter({StoreRequisitionStatus.DRAFT:2, StoreRequisitionStatus.PENDING_DEPARTMENT_APPROVAL:2, StoreRequisitionStatus.SUBMITTED:2}):
            raise CommandError("Department work queues failed to reconcile.")

        order_ids, receipt_ids, invoice_ids, quote_ids = [], [], [], []
        purchase_ids = []
        receipt_value = ZERO
        for index, stage in enumerate(STAGES, 1):
            item = products[(index-1)%len(products)]
            qty = Decimal(4+index)
            price = SupplierItemPrice.objects.filter(item=item, supplier__supplier_code__startswith=HISTORY_PREFIX,
                supplier__is_active=True, is_active=True, effective_from__lte=today, currency="UGX",
                quotation_valid_until__isnull=True).order_by("unit_price", "pk").first()
            request = post(keeper, "requisitions/store-purchase-requests", {"store": str(stores["main"].pk),
                "reason": f"{TAG} · Scheduled replenishment {index}", "lines": [{"item": str(item.pk), "quantity": str(qty), "note": EVIDENCE}]}, 201)
            req = PurchaseRequisition.objects.get(pk=request["id"], branch=branch); purchase_ids.append(req.pk)
            if stage == "sourcing":
                continue
            line = req.items.get()
            post(buyer, f"requisitions/{req.pk}/allocate-line", {"line_id": str(line.pk), "supplier_price": str(price.pk), "quantity": str(qty), "note": EVIDENCE})
            if stage == "allocation":
                continue
            made = post(buyer, "purchase-orders/consolidate-approved", {"requisition_item_ids": [str(line.pk)]}, 201)
            order = PurchaseOrder.objects.get(pk=made[0]["id"], requisition__branch=branch)
            order_ids.append(order.pk)
            if stage == "draft":
                continue
            url = f"purchase-orders/{order.pk}"
            post(buyer, url+"/submit-for-approval")
            if stage == "purchasing":
                continue
            post(buyer, url+"/approve", {"comments": EVIDENCE})
            if stage == "finance":
                continue
            post(finance, url+"/approve", {"comments": EVIDENCE})
            if stage == "management":
                continue
            post(gm, url+"/approve", {"comments": EVIDENCE})
            if stage == "approved":
                continue
            post(buyer, url+"/controlled-document", pdf=True)
            post(buyer, url+"/release-for-receiving")
            if stage == "receiving":
                continue
            # New posted receipt attributed to the provisioned clerk, never modifying
            # the receiver on the original sixty-day operating history.
            order_line = order.items.get()
            ref = f"HTL-Q-{index:03d}"
            receipt = post(receiver, url+"/receive-delivery", {"delivery_note_no": ref+"-DN",
                "supplier_invoice_no": ref+"-INV", "lines": [{"purchase_order_item": str(order_line.pk), "quantity_received": str(qty)}]}, 201)
            grn = GoodsReceiptNote.objects.get(pk=receipt["id"], received_by=receiver.employee_profile, status=GoodsReceiptStatus.POSTED)
            receipt_ids.append(grn.pk)
            value = StockLedger.objects.filter(reference_id=grn.pk, reference_type=LedgerReferenceType.GRN_RECEIPT,
                store__branch=branch).aggregate(total=Sum("total_cost_snapshot"))["total"]
            if not value or value <= ZERO:
                raise CommandError("The new receipt has no reconciled stock valuation.")
            amount = (qty*order_line.unit_cost).quantize(Decimal(".01"))
            if value != amount:
                raise CommandError("New receipt valuation differs from its approved order.")
            journal = prepare_journal(actor=finance, branch_id=branch.pk, source_key="hotel-role-queue-receipt:"+str(grn.pk),
                business_date=today, evidence=EVIDENCE, lines=[("inventory", amount, ZERO), ("payable", ZERO, amount)])
            approve_journal(actor=gm, branch_id=branch.pk, journal_id=journal.pk)
            post_journal(actor=finance, branch_id=branch.pk, journal_id=journal.pk)
            receipt_value += amount
            invoice = post(ap, "supplier-invoices", {"supplier": str(order.supplier_id), "purchase_order": str(order.pk),
                "invoice_number": ref+"-INV", "subtotal": str(amount), "tax_amount": "0", "due_date": str(today+timedelta(days=30))}, 201)
            invoice_ids.append(invoice["id"])
            post(ap, "supplier-invoice-items", {"invoice": invoice["id"], "purchase_order_item": str(order_line.pk),
                "unit": str(order_line.unit_id), "quantity": str(qty), "unit_price": str(order_line.unit_cost), "tax_amount": "0"}, 201)
            if stage == "invoice_matched":
                post(ap, f"supplier-invoices/{invoice['id']}/match")

        for index in range(2):
            item = products[index%len(products)]
            price = SupplierItemPrice.objects.filter(item=item, supplier__supplier_code__startswith=HISTORY_PREFIX,
                is_active=True, currency="UGX").order_by("unit_price", "pk").first()
            quote = post(buyer, "supplier-price-quotes", {"supplier": str(price.supplier_id), "item": str(item.pk), "unit": str(item.base_unit_id),
                "quotation_reference": f"HTL-Q-RATE-{index+1:02d}", "currency": "UGX", "unit_price": str(price.unit_price),
                "valid_from": str(today), "valid_to": str(today+timedelta(days=30))}, 201)
            post(buyer, f"supplier-price-quotes/{quote['id']}/submit");quote_ids.append(quote["id"])

        orders = PurchaseOrder.objects.filter(pk__in=order_ids)
        actual = Counter(orders.values_list("status", flat=True))
        if actual != Counter({POStatus.DRAFT:1, POStatus.PENDING_APPROVAL:3, POStatus.APPROVED:1, POStatus.ISSUED:2, POStatus.RECEIVED:2}):
            raise CommandError(f"Purchase pipeline did not reconcile: {actual}")
        pending = []
        for order in orders.filter(status=POStatus.PENDING_APPROVAL):
            step = order.approval_workflow.filter(status=ApprovalStatus.PENDING).order_by("stage").first()
            pending.append(step.approver_role.name if step and step.approver_role_id else "")
        if sorted(pending) != sorted(["Procurement Manager","Financial Manager","General Manager"]):
            raise CommandError("Independent approval queues did not reconcile.")
        if (SupplierPriceQuoteProposal.objects.filter(pk__in=quote_ids, branch=branch, status="submitted").count()!=2
            or SupplierInvoice.objects.filter(pk__in=invoice_ids, status=SupplierInvoice.STATUS_DRAFT).count()!=1
            or SupplierInvoice.objects.filter(pk__in=invoice_ids, status=SupplierInvoice.STATUS_MATCHED).count()!=1
            or GoodsReceiptNote.objects.filter(pk__in=receipt_ids, status=GoodsReceiptStatus.POSTED, received_by=receiver.employee_profile).count()!=2):
            raise CommandError("Receiving, Cost Control or Payables queues failed reconciliation.")
        journals = LedgerJournal.objects.filter(branch=branch, source_key__in=["hotel-role-queue-receipt:"+str(pk) for pk in receipt_ids], status="posted")
        debits = LedgerLine.objects.filter(journal__in=journals, account__code="inventory").aggregate(v=Sum("debit"))["v"]
        credits = LedgerLine.objects.filter(journal__in=journals, account__code="payable").aggregate(v=Sum("credit"))["v"]
        if journals.count()!=2 or debits!=receipt_value or credits!=receipt_value:
            raise CommandError("New receipt accounting journals did not reconcile.")
        return {"role_owned_department_requests": len(department_ids), "purchase_requests": len(purchase_ids),
            "lpos": len(order_ids), "receiving_clerk_history": len(receipt_ids),
            "additional_inventory_and_payables_ugx": str(receipt_value),
            "posted_receipt_journals": journals.count()}
