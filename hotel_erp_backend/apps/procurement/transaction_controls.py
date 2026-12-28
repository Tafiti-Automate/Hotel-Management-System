"""Cross-role procurement controls that must hold regardless of the client UI.

This module keeps operational quantity decisions monotonic, aligns Finance / General
Management approval authority with hotel-wide visibility, and keeps the legacy
unposted GRN verification path restricted to assigned Stores. Normal LPO receiving
locks the physical count, inspects and automatically posts accepted stock.
"""

from decimal import Decimal

from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.employees.models import Employee
from apps.procurement.consolidation import consolidate_approved_requisitions
from apps.procurement.models import GoodsReceiptNote, GoodsReceiptItem, PurchaseOrderItem
from apps.inventory.stores_fulfillment import post_grn_to_inventory
from apps.inventory.models import StoreKeeperAssignment
from apps.materials_control.models import FiscalPeriod
from core.constants.choices import GoodsReceiptStatus, POStatus, PRStatus
from apps.procurement.serializers import RequisitionItemSerializer as BaseRequisitionItemSerializer
from apps.procurement.views import (
    GoodsReceiptItemViewSet as BaseGoodsReceiptItemViewSet,
    GoodsReceiptNoteViewSet as BaseGoodsReceiptNoteViewSet,
    PurchaseOrderViewSet as BasePurchaseOrderViewSet,
    RequisitionItemViewSet as BaseRequisitionItemViewSet,
    enforce_readiness,
    raise_drf_validation_error,
    user_has_role,
)
from core.constants.choices import ApprovalStatus


class RequisitionItemSerializer(BaseRequisitionItemSerializer):
    """Never allow an existing requisition line to be increased."""

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if not self.instance:
            return attrs
        if "quantity" not in attrs and "unit" not in attrs:
            return attrs

        item = attrs.get("item", self.instance.item)
        unit = attrs.get("unit", self.instance.unit)
        quantity = attrs.get("quantity", self.instance.quantity)
        candidate_base = item.quantity_in_base_units(quantity, unit)
        current_base = self.instance.requested_base_quantity
        if candidate_base > current_base:
            raise serializers.ValidationError({
                "quantity": (
                    "A requisition quantity can only be retained or reduced after the line is created. "
                    f"The current ceiling is {self.instance.quantity}."
                )
            })
        return attrs


class RequisitionItemViewSet(BaseRequisitionItemViewSet):
    serializer_class = RequisitionItemSerializer
    
    @action(detail=False, methods=["get"], url_path="order-proposals")
    def order_proposals(self, request):
        """Only outstanding PR lines from the buyer's assigned property, one bounded page."""
        if (request.user.is_superuser or user_has_role(request.user, "System Administrator")
                or not user_has_role(request.user, "Procurement Manager", "Procurement Officer")):
            raise PermissionDenied("Only authorised Purchasing staff can view order proposals.")
        buyer = getattr(request.user, "employee_profile", None)
        if not buyer or not buyer.is_active or not buyer.branch_id or not request.user.is_active:
            raise PermissionDenied("An active Purchasing employee assigned to a property is required.")
        commitments = PurchaseOrderItem.objects.filter(
            requisition_item_id=OuterRef("pk"),
        ).exclude(purchase_order__status=POStatus.CANCELLED)
        rows = self.get_queryset().filter(
            requisition__branch_id=buyer.branch_id,
            requisition__status__in=(PRStatus.APPROVED, PRStatus.PARTIALLY_ORDERED),
        ).filter(
            Q(approved_quantity__gt=0) | Q(approved_quantity__isnull=True, quantity__gt=0),
        ).filter(~Exists(commitments)).select_related(
            "requisition__department", "item", "procurement_supplier", "destination_store",
        )
        term = request.query_params.get("search", "").strip()
        if len(term) > 120:
            raise ValidationError({"search": "Enter no more than 120 characters."})
        if term:
            rows = rows.filter(
                Q(requisition__requisition_number__icontains=term)
                | Q(requisition__department__name__icontains=term)
                | Q(item__name__icontains=term) | Q(item__sku__icontains=term)
                | Q(procurement_supplier__name__icontains=term)
                | Q(destination_store__name__icontains=term)
            )
        rows = rows.order_by("-requisition__created_at", "requisition_id", "pk")
        # The standard pagination contract caps page size at 100. Never serialize
        # the complete historical ledger or the associated quote/PO catalogues.
        page = self.paginate_queryset(rows)
        if page is None:
            raise ValidationError("Order proposal pagination is unavailable.")
        result = []
        for line in page:
            req = line.requisition
            result.append({
                "id": str(line.pk),
                "requisition_number": req.requisition_number,
                "department_name": req.department.name if req.department_id else "",
                "currency": req.currency,
                "item_name": line.item.name,
                "approved_quantity": str(line.approved_quantity if line.approved_quantity is not None else line.quantity),
                "procurement_supplier": str(line.procurement_supplier_id) if line.procurement_supplier_id else None,
                "procurement_supplier_name": line.procurement_supplier.name if line.procurement_supplier_id else "",
                "procurement_supplier_price": str(line.procurement_supplier_price_id) if line.procurement_supplier_price_id else None,
                "procurement_unit": str(line.procurement_unit_id) if line.procurement_unit_id else None,
                "procurement_quantity": str(line.procurement_quantity) if line.procurement_quantity is not None else None,
                "procurement_unit_cost": str(line.procurement_unit_cost) if line.procurement_unit_cost is not None else None,
                "destination_store": line.destination_store.name if line.destination_store_id else "",
                "destination_type": line.destination_type,
            })
        return self.get_paginated_response(result)



class PurchaseOrderViewSet(BasePurchaseOrderViewSet):
    """Use hotel-wide management authority while retaining branch controls elsewhere."""

    def _current_approval_step(self, order, request):
        if request.user.is_superuser or user_has_role(request.user, "System Administrator"):
            raise PermissionDenied("IT administrators cannot authorise purchase orders.")
        step = order.approval_workflow.filter(
            status=ApprovalStatus.PENDING,
        ).order_by("stage").first()
        if not step:
            raise ValidationError("This LPO has no pending approval stage.")
        if request.user.is_superuser:
            return step

        employee = getattr(request.user, "employee_profile", None)
        if not employee or not employee.is_active or not request.user.is_active:
            raise PermissionDenied("An active employee profile is required to approve this LPO.")

        order_branch = getattr(order.requisition, "branch", None)
        order_branch_id = getattr(order.requisition, "branch_id", None)
        management_role = user_has_role(request.user, "Financial Manager", "General Manager")
        if order_branch_id:
            if management_role:
                employee_branch = getattr(employee, "branch", None)
                employee_hotel_id = getattr(employee_branch, "hotel_id", None)
                order_hotel_id = getattr(order.requisition, "hotel_id", None) or getattr(order_branch, "hotel_id", None)
                if employee_hotel_id and order_hotel_id:
                    if employee_hotel_id != order_hotel_id:
                        raise PermissionDenied("This LPO belongs to a different hotel.")
                elif employee.branch_id != order_branch_id:
                    raise PermissionDenied("This LPO belongs to a different branch.")
            elif employee.branch_id != order_branch_id:
                raise PermissionDenied("This LPO belongs to a different branch.")

        # The URL router uses this operational ViewSet rather than the
        # base view. Enforce maker-checker here before either approval route.
        if step.stage == 1 and order.ordered_by_id == employee.pk:
            if Employee.objects.filter(
                is_active=True, user__is_active=True,
                user__groups__name="Procurement Manager",
                branch_id=employee.branch_id,
            ).exclude(pk=employee.pk).exists():
                raise PermissionDenied(
                    "You prepared this LPO. Another assigned Procurement Manager must approve Level 1."
                )

        if step.approver_id:
            if step.approver_id != employee.id:
                raise PermissionDenied(f"This stage is assigned to {step.approver}.")
            return step
        if step.approver_role_id:
            if not request.user.groups.filter(pk=step.approver_role_id).exists():
                raise PermissionDenied(
                    f"This stage requires the {step.approver_role.name} role."
                )
            return step
        raise PermissionDenied("This approval stage has no assigned role or employee.")

    @action(detail=False, methods=["post"], url_path="consolidate-approved")
    def consolidate_approved(self, request):
        """One supplier LPO for selected approved lines across multiple departments."""
        if request.user.is_superuser or user_has_role(request.user, "System Administrator"):
            raise PermissionDenied("IT administrators cannot create purchase orders.")
        if not user_has_role(request.user, "Procurement Manager", "Procurement Officer"):
            raise PermissionDenied("Only authorised Purchasing staff can consolidate approved PRs.")
        buyer = getattr(request.user, "employee_profile", None)
        try:
            orders = consolidate_approved_requisitions(
                buyer=buyer,
                actor=request.user,
                requisition_item_ids=request.data.get("requisition_item_ids"),
            )
        except Exception as error:
            from django.core.exceptions import ValidationError as DjangoValidationError
            if isinstance(error, DjangoValidationError):
                raise ValidationError(
                    getattr(error, "message_dict", None) or error.messages
                ) from error
            raise
        return Response([
            {
                "id": str(order.pk),
                "lpo_number": order.lpo_number,
                "status": order.status,
                "supplier": str(order.supplier_id),
                "source_requisitions": [
                    str(pk) for pk in order.source_requisitions.values_list("pk", flat=True)
                ],
                "line_count": order.items.count(),
                "total_amount": str(order.total_amount),
            }
            for order in orders
        ], status=201)

    @action(detail=True, methods=["post"], url_path="receive-delivery")
    def receive_delivery(self, request, pk=None):
        response = super().receive_delivery(request, pk)
        if getattr(response, "status_code", None) == 201 and isinstance(getattr(response, "data", None), dict):
            receipt_id = response.data.get("id")
            receipt = GoodsReceiptNote.objects.select_related(
                "purchase_order__store__branch__hotel",
                "purchase_order__supplier",
            ).filter(pk=receipt_id).first()
            if receipt and receipt.purchase_order.store_id:
                try:
                    from apps.notifications.services import notify_roles

                    branch = receipt.purchase_order.store.branch
                    reference = receipt.purchase_order.lpo_number or receipt.purchase_order.po_number
                    if receipt.status == GoodsReceiptStatus.POSTED:
                        title = f"GRN {receipt.grn_number} posted to Stock on Hand"
                        message = (
                            f"Receiving confirmed supplier delivery against LPO {reference}. "
                            "Accepted stock has already been posted. Review the locked GRN if needed; "
                            "no second posting is required."
                        )
                    elif receipt.status in (GoodsReceiptStatus.RECEIVED, GoodsReceiptStatus.INSPECTED):
                        title = f"GRN {receipt.grn_number} needs Stores verification"
                        message = (
                            f"Receiving recorded supplier delivery against LPO {reference}. "
                            "Compare the GRN with the LPO and post accepted quantities to Stock on Hand."
                        )
                    else:
                        return response
                    # Unlike hotel-wide management approvals, stock receiving
                    # belongs to the destination branch. Do not alert another
                    # hotel's or branch's storekeepers about this delivery.
                    notify_roles(
                        ("Store Keeper",),
                        title=title,
                        message=message,
                        branch=branch,
                        created_by=request.user,
                    )
                except Exception:
                    pass
        return response



def _store_keeper_receipt_scope(queryset, user, *, receipt_path="purchase_order"):
    """Scope inventory verification to assigned stores and true line destinations.

    A purchase order's header store is optional; its GRN lines are authoritative.
    Mixed-store receipts must not be visible as a keeper's actionable document.
    """
    employee = getattr(user, "employee_profile", None)
    if not getattr(user, "is_active", False) or not employee or not employee.is_active or not employee.branch_id:
        return queryset.none()
    assigned = list(StoreKeeperAssignment.objects.filter(
        employee=employee, is_active=True, store__is_active=True,
        store__branch_id=employee.branch_id,
    ).values_list("store_id", flat=True))
    if not assigned:
        return queryset.none()
    if receipt_path == "purchase_order":
        unassigned_line = GoodsReceiptItem.objects.filter(
            goods_receipt_id=OuterRef("pk")
        ).exclude(store_id__in=assigned)
        return queryset.filter(
            purchase_order__requisition__branch_id=employee.branch_id,
            items__store_id__in=assigned,
        ).annotate(
            _has_unassigned_destination=Exists(unassigned_line)
        ).filter(_has_unassigned_destination=False).distinct()
    return queryset.filter(
        goods_receipt__purchase_order__requisition__branch_id=employee.branch_id,
        store_id__in=assigned,
    )


class GoodsReceiptNoteViewSet(BaseGoodsReceiptNoteViewSet):
    """Assigned Stores may verify/post legacy GRNs that remain unposted."""

    def get_permissions(self):
        if self.action in ("verification", "post_to_inventory", "blind_reconciliation", "variance_note"):
            return [IsAuthenticated()]
        return super().get_permissions()

    def get_queryset(self):
        queryset = super().get_queryset()
        if user_has_role(self.request.user, "Store Keeper") and not user_has_role(
            self.request.user,
            "System Administrator",
            "Procurement Manager",
            "Financial Manager",
            "General Manager",
        ):
            # Start from the class queryset because the base Store Keeper branch did
            # not historically scope GRNs at all.
            return _store_keeper_receipt_scope(
                BaseGoodsReceiptNoteViewSet.queryset.all(),
                self.request.user,
            ).distinct()
        return queryset

    def _require_store_keeper(self, request, receipt):
        if request.user.is_superuser or user_has_role(request.user, "System Administrator"):
            raise PermissionDenied("IT administrators cannot verify or post GRNs.")
        employee = getattr(request.user, "employee_profile", None)
        if not user_has_role(request.user, "Store Keeper") or not employee or not employee.is_active:
            raise PermissionDenied("Only the Store Keeper can verify and post a received GRN to Stock on Hand.")
        allowed = _store_keeper_receipt_scope(
            GoodsReceiptNote.objects.filter(pk=receipt.pk),
            request.user,
        ).exists()
        if not allowed:
            raise PermissionDenied("This GRN belongs to a store outside your hotel/property scope.")
        return employee

    @action(detail=False, methods=["get"], url_path="unposted-queue")
    def unposted_queue(self, request):
        employee = getattr(request.user, "employee_profile", None)
        if not user_has_role(request.user, "Store Keeper") or not employee or not employee.is_active:
            raise PermissionDenied("Only assigned Storekeepers can view the GRN posting queue.")
        assigned = list(StoreKeeperAssignment.objects.filter(
            employee=employee, is_active=True, store__is_active=True,
        ).values_list("store_id", flat=True))
        receipts = self.get_queryset().filter(
            status__in=(GoodsReceiptStatus.RECEIVED, GoodsReceiptStatus.INSPECTED),
            items__store_id__in=assigned,
        ).distinct().select_related(
            "purchase_order__requisition__branch",
            "purchase_order__supplier", "received_by__user",
        ).order_by("received_date", "created_at")
        output = []
        for receipt in receipts:
            if receipt.items.exclude(store__isnull=True).exclude(store_id__in=assigned).exists():
                continue
            payload = self._verification_payload(receipt)
            period = FiscalPeriod.objects.filter(
                branch_id=receipt.purchase_order.requisition.branch_id,
                start_date__lte=receipt.received_date,
                end_date__gte=receipt.received_date,
            ).first()
            payload["fiscal_period_status"] = period.status if period else "unconfigured"
            payload["fiscal_period_name"] = period.name if period else "No fiscal period"
            output.append(payload)
        return Response(output)

    @action(detail=True, methods=["get"])
    def verification(self, request, pk=None):
        receipt = self.get_object()
        self._require_store_keeper(request, receipt)
        return Response(self._verification_payload(receipt))

    @action(detail=True, methods=["post"], url_path="post-to-inventory")
    def post_to_inventory(self, request, pk=None):
        receipt = self.get_object()
        keeper = self._require_store_keeper(request, receipt)
        enforce_readiness(receipt.posting_readiness())
        try:
            with transaction.atomic():
                locked = GoodsReceiptNote.objects.select_for_update().get(pk=receipt.pk)
                receipt = post_grn_to_inventory(locked.pk, keeper)
        except Exception as error:
            if hasattr(error, "messages") or hasattr(error, "message_dict"):
                raise_drf_validation_error(error)
            raise

        try:
            from apps.audit_logs.models import AuditLog

            AuditLog.objects.create(
                actor=request.user,
                action="grn_verified_and_posted_by_store_keeper",
                entity_type="procurement.GoodsReceiptNote",
                entity_id=receipt.pk,
                metadata={
                    "grn_number": receipt.grn_number,
                    "lpo_number": receipt.purchase_order.lpo_number,
                    "store": str(receipt.purchase_order.store_id or ""),
                },
                created_by=request.user,
            )
        except Exception:
            pass

        try:
            from apps.notifications.services import notify_employee

            notify_employee(
                receipt.received_by,
                title=f"GRN {receipt.grn_number} verified by Stores",
                message=(
                    f"The Store Keeper verified the received quantities and posted accepted stock "
                    f"into {receipt.purchase_order.store or 'inventory'}."
                ),
                created_by=request.user,
            )
        except Exception:
            pass
        return Response(self._verification_payload(receipt))

    @staticmethod
    def _verification_payload(receipt):
        lines = []
        for item in receipt.items.select_related(
            "item__base_unit",
            "store",
            "purchase_order_item__unit",
        ).prefetch_related("inspection_items"):
            order_line = item.purchase_order_item
            previous = order_line.receipt_items.exclude(pk=item.pk).exclude(
                goods_receipt__status="cancelled"
            )
            previous_received = sum(
                (other.committed_purchase_quantity for other in previous),
                Decimal("0.00"),
            )
            ordered = order_line.approved_quantity or Decimal("0.00")
            due_before = max(ordered - previous_received, Decimal("0.00"))
            inspection_item = item.inspection_items.first()
            accepted_base = inspection_item.quantity_accepted if inspection_item else item.base_quantity
            factor = order_line.conversion_factor or Decimal("1.00")
            accepted = accepted_base / factor if factor else Decimal("0.00")
            lines.append({
                "id": str(item.pk),
                "item": str(item.item_id),
                "item_name": item.item.name,
                "sku": item.item.sku,
                "store": str(item.store_id or ""),
                "store_name": str(item.store or ""),
                "ordered_quantity": ordered,
                "previously_received_quantity": previous_received,
                "due_before_delivery": due_before,
                "received_quantity": item.quantity_received,
                "accepted_quantity": accepted,
                "difference": item.quantity_received - due_before,
                "matches_lpo_limit": item.quantity_received <= due_before,
                "unit_name": (
                    order_line.unit.abbreviation or order_line.unit.name
                    if order_line.unit_id
                    else (
                        item.item.base_unit.abbreviation or item.item.base_unit.name
                        if item.item.base_unit_id
                        else item.item.unit
                    )
                ),
                "expiry_date": item.expiry_date,
                "inventory_changes_applied": item.inventory_changes_applied,
            })
        return {
            "id": str(receipt.pk),
            "grn_number": receipt.grn_number,
            "lpo_number": receipt.purchase_order.lpo_number or receipt.purchase_order.po_number,
            "supplier_name": receipt.purchase_order.supplier.name,
            "supplier_invoice_no": receipt.supplier_invoice_no,
            "delivery_note_no": receipt.delivery_note_no,
            "received_date": receipt.received_date,
            "received_by_name": (
                receipt.received_by.user.get_full_name()
                or receipt.received_by.user.username
            ),
            "store": str(receipt.purchase_order.store_id or ""),
            "store_name": str(receipt.purchase_order.store or ""),
            "status": receipt.status,
            "posted_at": receipt.posted_at,
            "posted_by": str(receipt.posted_by_id or ""),
            "lines": lines,
        }


class GoodsReceiptItemViewSet(BaseGoodsReceiptItemViewSet):
    """Give Store Keepers read access only to GRN lines in their hotel/property."""

    def get_queryset(self):
        queryset = super().get_queryset()
        if user_has_role(self.request.user, "Store Keeper") and not user_has_role(
            self.request.user,
            "System Administrator",
            "Procurement Manager",
            "Financial Manager",
            "General Manager",
        ):
            return _store_keeper_receipt_scope(
                BaseGoodsReceiptItemViewSet.queryset.all(),
                self.request.user,
                receipt_path="goods_receipt__purchase_order",
            ).distinct()
        return queryset
