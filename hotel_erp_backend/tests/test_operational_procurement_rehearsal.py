"""Unattended synthetic API rehearsal; no supplier email or external payment."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.employees.models import Employee
from apps.finance.models import PaymentMethod, SupplierInvoice, SupplierPayment
from apps.inventory.models import InventoryBalance, StockLedger, StoreRequisition, StoreRequisitionItem
from apps.procurement.models import PurchaseOrder, RequisitionItem, VendorQuotation, VendorQuotationItem
from apps.vendors.models import Supplier
from core.constants.choices import LedgerReferenceType, POStatus, StoreRequisitionStatus
from .test_department_head_requisitions import _create_supervisor_draft, workflow


@pytest.mark.django_db
@override_settings(PROCUREMENT_QUOTATION_THRESHOLD=Decimal("100.00"), PROCUREMENT_MIN_QUOTATIONS=3)
def test_supervisor_shortage_to_released_payment_via_printed_lpo_api(workflow):
    ctx = workflow
    def operator(role, suffix):
        user = get_user_model().objects.create_user(username="pilot-"+suffix, employee_code="PILOT-"+suffix,
                                                     password="test-pass-123")
        user.groups.add(Group.objects.get_or_create(name=role)[0])
        employee = Employee.objects.create(user=user, department=ctx["department"], branch=ctx["branch"],
                                           designation=role, is_active=True)
        api = APIClient()
        api.force_authenticate(user)
        return api, employee

    supervisor, head, keeper = (ctx[k][2] for k in ("supervisor", "head", "keeper"))
    buyer, buyer_employee = operator("Procurement Manager", "buyer")
    finance, _ = operator("Financial Manager", "finance")
    gm, _ = operator("General Manager", "gm")
    receiver, _ = operator("Receiving Clerk", "receiving")
    ap, _ = operator("Accounts Payable Clerk", "ap")
    checker, _ = operator("Accounts Payable Clerk", "checker")
    # The actual role's action-level policy additionally needs the corresponding
    # Django model permissions on these two previously unexercised endpoints.
    buyer_employee.user.groups.get(name="Procurement Manager").permissions.add(
        *Permission.objects.filter(content_type__app_label="procurement",
                                    codename__in=("change_purchaserequisition", "change_purchaseorder"))
    )

    request_id, line_id = _create_supervisor_draft(ctx, "28.0000")
    req_url = f"/api/v1/store-requisitions/{request_id}/"
    def post(api, endpoint, data=None, status=200):
        response = api.post(endpoint, data or {}, format="json")
        assert response.status_code == status, (endpoint, response.status_code, getattr(response, "data", None))
        return response.data
    post(supervisor, req_url+"submit/")
    approval = {"items":[{"id":line_id,"approved_quantity":"28.0000"}]}
    post(head, req_url+"department-approve/", approval)
    post(keeper, req_url+"send-to-procurement/", {**approval, "reason":"Only eight bottles unavailable"})
    req = StoreRequisition.objects.get(pk=request_id)
    pr_line = RequisitionItem.objects.get(requisition=req.procurement_requisition)
    assert pr_line.quantity == Decimal("8.0000")
    first_issue = post(keeper, req_url+"dispatch-transfer/", {"quantities":{line_id:"20.0000"}}, 201)
    post(supervisor, f"/api/v1/stock-issues/{first_issue['id']}/acknowledge/")

    # RFQ supplier quotations are synthetic observations, not external emails.
    quotes = []
    for i, price in enumerate(("2500", "3000", "4000")):
        supplier = Supplier.objects.create(name=f"Synthetic vendor {i}", email=f"vendor{i}@example.invalid",
                                           phone="000", address="Test", tin_number=f"PILOT-TIN-{i}",
                                           registration_number=f"PILOT-REG-{i}")
        quote = VendorQuotation.objects.create(requisition=req.procurement_requisition, supplier=supplier,
                                               valid_until=timezone.localdate()+timedelta(days=14), payment_terms="Net 30")
        VendorQuotationItem.objects.create(quotation=quote, requisition_item=pr_line, quantity=Decimal("8"),
                                           unit=ctx["unit"], unit_price=Decimal(price))
        quotes.append(quote)
    post(buyer, f"/api/v1/quotations/{quotes[0].pk}/award/", {"selection_reason":"Lowest compliant offer"})
    lpo = post(buyer, f"/api/v1/requisitions/{req.procurement_requisition_id}/create-purchase-order/",
               {"store":str(ctx["store"].pk)}, 201)
    order = PurchaseOrder.objects.get(pk=lpo["id"])
    line = order.items.get()
    assert order.supplier_id == quotes[0].supplier_id
    assert line.quantity == Decimal("8") and line.unit_cost == Decimal("2500")
    po_url = f"/api/v1/purchase-orders/{order.pk}/"
    post(buyer, po_url+"submit-for-approval/")
    for api, comment in ((buyer, "Procurement reviewed"), (finance, "Finance confirmed budget"), (gm, "GM authorized")):
        post(api, po_url+"approve/", {"comments":comment})
    assert buyer.post(po_url+"release-for-receiving/", {}, format="json").status_code == 400
    pdf = buyer.post(po_url+"controlled-document/", HTTP_ACCEPT="application/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert pdf["X-LPO-Print-Classification"] == "ORIGINAL"
    post(buyer, po_url+"release-for-receiving/")
    order.refresh_from_db()
    assert order.status == POStatus.ISSUED and order.sent_by_id == buyer_employee.pk
    assert not order.sent_to_email and order.email_status == "not_sent"
    assert buyer.post(po_url+"release-for-receiving/", {}, format="json").status_code == 400

    # Each physical delivery is booked only once, then signed out by Stores.
    for i, amount in enumerate(("3.0000", "5.0000")):
        grn = post(receiver, po_url+"receive-delivery/",
                   {"delivery_note_no":f"PILOT-GRN-{i}", "supplier_invoice_no":f"PILOT-INV-{i}",
                    "lines":[{"purchase_order_item":str(line.pk),"quantity_received":amount}]}, 201)
        assert grn["status"] == "posted"
        assert StockLedger.objects.filter(reference_id=grn["id"], reference_type=LedgerReferenceType.GRN_RECEIPT).count() == 1
        assert keeper.post(f"/api/v1/grns/{grn['id']}/post-to-inventory/", {}, format="json").status_code == 400
        issue = post(keeper, req_url+"dispatch-transfer/", {"quantities":{line_id:amount}}, 201)
        post(supervisor, f"/api/v1/stock-issues/{issue['id']}/acknowledge/")
    req.refresh_from_db()
    assert req.status == StoreRequisitionStatus.COMPLETED
    assert StoreRequisitionItem.objects.get(pk=line_id).quantity_issued == Decimal("28")
    assert InventoryBalance.objects.get(item=ctx["item"], store=ctx["store"]).quantity_in_stock == 0

    invoice = post(ap, "/api/v1/supplier-invoices/", {"supplier":str(order.supplier_id),
        "purchase_order":str(order.pk),"invoice_number":"PILOT-FIN-001","subtotal":"20000",
        "due_date":str(timezone.localdate())}, 201)
    invoice_url = f"/api/v1/supplier-invoices/{invoice['id']}/"
    post(ap, invoice_url+"match/")
    matched = SupplierInvoice.objects.get(pk=invoice["id"])
    assert matched.status == SupplierInvoice.STATUS_MATCHED and matched.amount_variance == 0
    assert ap.post(invoice_url+"approve-for-payment/", {}, format="json").status_code == 400
    post(checker, invoice_url+"approve-for-payment/")
    method = PaymentMethod.objects.create(name="Synthetic external release only")
    payment = post(ap, "/api/v1/supplier-payments/", {"invoice":invoice["id"],"amount":"20000",
        "payment_method":str(method.pk),"reference":"PILOT-PAY-001"}, 201)
    payment_url = f"/api/v1/supplier-payments/{payment['id']}/"
    assert ap.post(payment_url+"post/", {}, format="json").status_code == 400
    post(ap, payment_url+"submit/")
    post(finance, payment_url+"authorize/")
    post(gm, payment_url+"release/")
    matched.refresh_from_db()
    assert SupplierPayment.objects.get(pk=payment["id"]).status == SupplierPayment.STATUS_RELEASED
    assert matched.balance_due == Decimal("20000") and matched.paid_amount == 0
