from decimal import Decimal, InvalidOperation
from datetime import timedelta
import json
import logging
import smtplib

from django.contrib.auth.models import Group
from django.http import Http404, HttpResponse
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import models, transaction
from django.conf import settings
from django.core.mail import EmailMessage
from django.utils import timezone
from django.utils.http import content_disposition_header
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import BaseRenderer, JSONRenderer
from rest_framework.response import Response
from rest_framework import status
from rest_framework.viewsets import ModelViewSet, ReadOnlyModelViewSet

from apps.employees.models import Employee
from apps.approvals.models import ApprovalWorkflow, PurchaseOrderApprovalWorkflow
from apps.approvals.serializers import ApprovalWorkflowSerializer
from apps.procurement.documents import build_purchase_order_pdf
from apps.procurement.models import (
    GoodsInspection,
    GoodsInspectionItem,
    GoodsReceiptItem,
    GoodsReceiptNote,
    PurchaseOrder,
    PurchaseOrderItem,
    ProcurementAttachment,
    ProcurementCommunication,
    PurchaseRequisition,
    RequisitionHistory,
    RequisitionItem,
    SupplierReturn,
    SupplierReturnItem,
    VendorQuotation,
    VendorQuotationItem,
)
from apps.vendors.models import Supplier
from core.constants.choices import (
    ApprovalStatus,
    GoodsInspectionStatus,
    GoodsReceiptStatus,
    SupplierReturnStatus,
    POStatus,
    PRStatus,
    ProcurementSource,
    RequisitionType,
)
from apps.procurement.serializers import (
    can_view_commercial_data,
    GoodsInspectionItemSerializer,
    GoodsInspectionSerializer,
    GoodsReceiptItemSerializer,
    GoodsReceiptNoteSerializer,
    PurchaseOrderSerializer,
    PurchaseOrderItemSerializer,
    ProcurementAttachmentSerializer,
    ProcurementCommunicationSerializer,
    PurchaseRequisitionSerializer,
    RequisitionHistorySerializer,
    RequisitionItemSerializer,
    SupplierReturnItemSerializer,
    SupplierReturnSerializer,
    VendorQuotationItemSerializer,
    VendorQuotationSerializer,
)
from core.mixins.viewsets import CreatedByModelMixin


logger = logging.getLogger(__name__)


class PDFRenderer(BaseRenderer):
    """Allow controlled document actions to negotiate application/pdf."""

    media_type = "application/pdf"
    format = "pdf"
    charset = None
    render_style = "binary"

    def render(self, data, accepted_media_type=None, renderer_context=None):
        if isinstance(data, bytes):
            return data
        return json.dumps(data, default=str).encode("utf-8")


def email_delivery_failure_message(error):
    """Return an actionable message without exposing mail credentials."""
    if isinstance(error, smtplib.SMTPAuthenticationError):
        return (
            "The mail server rejected the sender login. Check EMAIL_HOST_USER and "
            "EMAIL_HOST_PASSWORD in the backend deployment environment."
        )
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        return "The mail provider rejected the supplier email address. Confirm the address and retry."
    if isinstance(error, (ConnectionRefusedError, TimeoutError, OSError)):
        return (
            "The production mail server could not be reached. Check EMAIL_HOST, EMAIL_PORT, "
            "EMAIL_USE_TLS and the mail provider's network settings."
        )
    if isinstance(error, smtplib.SMTPException):
        return "The mail provider could not deliver the LPO. Check the backend email settings and retry."
    return "The LPO email could not be delivered. Check the backend mail configuration and retry."


def document_generation_failure_message():
    return (
        "The LPO PDF could not be generated, so no email was sent. "
        "Check the hotel logo/media storage and LPO data, then retry."
    )


def raise_drf_validation_error(error):
    raise ValidationError(getattr(error, "messages", str(error)))


def enforce_readiness(readiness):
    if readiness["blockers"]:
        raise ValidationError(
            {
                "detail": "Complete the required steps before continuing.",
                "blockers": readiness["blockers"],
                "warnings": readiness["warnings"],
            }
        )


def user_has_role(user, *roles):
    return bool(
        user
        and user.is_authenticated
        and getattr(user, "is_active", False)
        and (user.is_superuser or user.groups.filter(name__in=roles).exists())
    )


COMMERCIAL_CONTROL_ROLES = (
    "System Administrator",
    "Procurement Manager",
    "Procurement Officer",
    "Financial Manager",
    "General Manager",
)
RECEIVING_ROLES = ("Receiving Clerk",)


LPO_APPROVAL_ROLES = ("Procurement Manager", "Financial Manager", "General Manager")


def scope_grn_evidence_for_user(queryset, user, *, branch_path, receiving_owner_path):
    """Limit GRN, receipt line and inspection evidence to the staff property.

    Receiving staff only see documents they opened. Commercial control staff
    can review their hotel (or their branch when it has no hotel parent).
    The IT role may inspect evidence but cannot mutate receiving documents.
    """
    if not getattr(user, "is_active", False):
        return queryset.none()
    if user.is_superuser or user_has_role(user, "System Administrator"):
        return queryset
    employee = getattr(user, "employee_profile", None)
    if not employee or not employee.is_active or not employee.branch_id:
        return queryset.none()
    scope = (
        {f"{branch_path}__hotel_id": employee.branch.hotel_id}
        if employee.branch.hotel_id else {f"{branch_path}_id": employee.branch_id}
    )
    queryset = queryset.filter(**scope)
    if user_has_role(user, *RECEIVING_ROLES):
        queryset = queryset.filter(**{receiving_owner_path: employee})
    return queryset


def requested_lpo_approval_role(request):
    """Resolve the role queue explicitly when an account carries multiple groups.

    The UI sends the role it is currently rendering. Without this, a user who
    retained more than one management group could be routed to the first group
    checked and receive the wrong approval inbox.
    """
    requested = str(
        request.query_params.get("approval_role")
        or request.query_params.get("role")
        or ""
    ).strip()
    canonical = {name.lower(): name for name in LPO_APPROVAL_ROLES}
    if requested:
        role_name = canonical.get(requested.lower())
        if not role_name:
            raise ValidationError({"approval_role": "Choose Purchasing Manager, Financial Manager or General Manager."})
        if not (request.user.is_superuser or user_has_role(request.user, role_name)):
            raise PermissionDenied("You cannot open another role's LPO approval queue.")
        return role_name

    # Backward compatibility for callers that do not send an explicit role.
    for role_name in ("Financial Manager", "General Manager", "Procurement Manager"):
        if user_has_role(request.user, role_name):
            return role_name
    if request.user.is_superuser:
        return "General Manager"
    return None


def scope_purchase_orders_for_user(queryset, user):
    """Apply LPO visibility consistently with the approval responsibilities.

    Procurement remains operationally branch-scoped. Finance and General
    Management are hotel-wide control roles so an LPO must not disappear merely
    because the originating store is in another branch of the same hotel.
    """
    employee = getattr(user, "employee_profile", None)
    if user.is_superuser or user_has_role(user, "System Administrator"):
        return queryset
    if user_has_role(user, "Financial Manager", "General Manager"):
        if employee and employee.branch_id and employee.branch.hotel_id:
            return queryset.filter(requisition__hotel_id=employee.branch.hotel_id)
        return queryset
    if user_has_role(user, "Procurement Manager", "Procurement Officer"):
        if employee and employee.branch_id:
            return queryset.filter(requisition__branch=employee.branch)
        return queryset
    if user_has_role(user, *RECEIVING_ROLES):
        queryset = queryset.filter(
            status__in=(POStatus.ISSUED, POStatus.PARTIALLY_RECEIVED)
        )
        if employee and employee.branch_id:
            queryset = queryset.filter(requisition__branch=employee.branch)
        return queryset
    if user_has_role(user, "Store Keeper"):
        if not employee:
            return queryset.none()
        return queryset.filter(
            models.Q(
                store__keeper_assignments__employee=employee,
                store__keeper_assignments__is_active=True,
            )
            | models.Q(
                items__destination_store__keeper_assignments__employee=employee,
                items__destination_store__keeper_assignments__is_active=True,
            )
        ).distinct()
    if not employee:
        return queryset.none()
    return queryset.filter(requisition__requester=employee)


def current_lpo_approval_queue(queryset, user, role_name):
    """Return LPOs whose *first unfinished* approval stage belongs to this user/role.

    All approval rows exist from submission time. A simple
    ``approval_workflow__status=pending`` filter would expose future stages too
    early and can also miss legacy employee-assigned stages. The first pending
    stage is the authoritative queue owner.
    """
    pending_steps = PurchaseOrderApprovalWorkflow.objects.filter(
        purchase_order_id=models.OuterRef("pk"),
        status=ApprovalStatus.PENDING,
    ).order_by("stage")
    queue = queryset.filter(status=POStatus.PENDING_APPROVAL).annotate(
        current_approval_role_id=models.Subquery(
            pending_steps.values("approver_role_id")[:1]
        ),
        current_approval_employee_id=models.Subquery(
            pending_steps.values("approver_id")[:1]
        ),
    )
    if user.is_superuser:
        return queue
    employee = getattr(user, "employee_profile", None)
    role_ids = user.groups.filter(name=role_name).values_list("id", flat=True)
    ownership = models.Q(current_approval_role_id__in=role_ids)
    # Compatibility for an old pending workflow that has not yet been migrated.
    if employee:
        ownership |= models.Q(current_approval_employee_id=employee.pk)
    return queue.filter(ownership)


class PurchaseRequisitionViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = PurchaseRequisition.objects.select_related(
        "hotel",
        "branch",
        "requester",
        "department",
        "preferred_supplier",
        "source_store_requisition",
    ).prefetch_related(
        "approval_workflow__approver__user",
    )
    serializer_class = PurchaseRequisitionSerializer
    filterset_fields = ("request_type", "procurement_source", "status", "requester", "department", "preferred_supplier", "source_store_requisition")
    search_fields = (
        "reason",
        "control_notes",
        "requisition_number",
        "requester__user__employee_code",
        "department__name",
        "preferred_supplier__name",
    )
    ordering_fields = ("requisition_number", "status", "created_at", "expected_date")

    def get_permissions(self):
        if self.action in ("workspace", "store_purchase_requests", "cancel_store_purchase_request", "market_lists", "market_list_submit"):
            return [IsAuthenticated()]
        return super().get_permissions()

    @action(detail=False, methods=["get", "post"], url_path="market-lists")
    def market_lists(self, request):
        from apps.procurement.market_lists import market_lists
        try:
            return market_lists(request)
        except DjangoValidationError as error:
            raise_drf_validation_error(error)

    @action(detail=True, methods=["post"], url_path="submit-market-list")
    def market_list_submit(self, request, pk=None):
        from apps.procurement.market_lists import submit_market_list
        try:
            return submit_market_list(request, self.get_object())
        except DjangoValidationError as error:
            raise_drf_validation_error(error)

    def _store_purchase_employee(self, request):
        if not user_has_role(request.user, "System Administrator", "Store Keeper"):
            raise PermissionDenied("Only an assigned Store Keeper can create store purchase requests.")
        employee = getattr(request.user, "employee_profile", None)
        if not employee or not employee.is_active:
            raise PermissionDenied("An active Store Keeper employee profile is required.")
        return employee

    @action(detail=False, methods=["get", "post"], url_path="store-purchase-requests")
    def store_purchase_requests(self, request):
        """Create and list Store Keeper purchase requests for assigned stores.

        Store Keepers never enter supplier or price information here.  The
        request moves directly to Procurement with quantities and destination
        store only; supplier selection and all commercial values remain under
        Procurement/Cost Controller controls.
        """
        from apps.inventory.models import (
            InventoryBalance,
            Item,
            StoreKeeperAssignment,
            SupplierItemPrice,
        )
        from apps.notifications.services import notify_roles
        employee = self._store_purchase_employee(request)
        assignments = StoreKeeperAssignment.objects.select_related("store__branch").filter(
            employee=employee,
            is_active=True,
            store__is_active=True,
        ).order_by("store__name")
        store_ids = list(assignments.values_list("store_id", flat=True))

        if request.method == "GET":
            requests = (
                PurchaseRequisition.objects.filter(
                    requester=employee,
                    procurement_source=ProcurementSource.STORE_PURCHASE,
                )
                .select_related("branch", "requester", "department")
                .order_by("-created_at")
            )
            request_ids = list(requests.values_list("id", flat=True))
            lines = list(
                RequisitionItem.objects.filter(requisition_id__in=request_ids)
                .select_related("item", "unit", "destination_store")
                .order_by("requisition_id", "item__name")
            )
            lines_by_request = {}
            for line in lines:
                lines_by_request.setdefault(str(line.requisition_id), []).append(line)

            serialized_requests = []
            for requisition in requests:
                row = PurchaseRequisitionSerializer(
                    requisition, context={"request": request}
                ).data
                req_lines = lines_by_request.get(str(requisition.id), [])
                destination = next(
                    (line.destination_store for line in req_lines if line.destination_store_id),
                    None,
                )
                row["destination_store"] = str(getattr(destination, "pk", "") or "")
                row["destination_store_name"] = str(destination or "")
                row["item_count"] = len(req_lines)
                row["item_summary"] = ", ".join(
                    f"{line.item.name} × {line.quantity:g}" for line in req_lines[:3]
                ) + ("…" if len(req_lines) > 3 else "")
                row["can_cancel"] = (
                    requisition.status in (PRStatus.APPROVED, PRStatus.DRAFT)
                    and not requisition.purchase_orders.exists()
                )
                serialized_requests.append(row)

            balances = InventoryBalance.objects.filter(
                store_id__in=store_ids
            ).values("store_id", "item_id", "quantity_in_stock", "quantity_reserved")

            return Response({
                "requests": serialized_requests,
                "lines": RequisitionItemSerializer(
                    lines, many=True, context={"request": request}
                ).data,
                "stores": [
                    {
                        "id": str(assignment.store_id),
                        "name": assignment.store.name,
                        "branch": str(assignment.store.branch_id or ""),
                        "branch_name": str(assignment.store.branch or ""),
                    }
                    for assignment in assignments
                ],
                "balances": [
                    {
                        "store": str(balance["store_id"]),
                        "item": str(balance["item_id"]),
                        "on_hand": str(balance["quantity_in_stock"]),
                        "reserved": str(balance["quantity_reserved"]),
                    }
                    for balance in balances
                ],
            })

        store_id = str(request.data.get("store") or "").strip()
        reason = str(request.data.get("reason") or "").strip()
        payload_lines = request.data.get("lines") or []
        short_delivery_reason = str(request.data.get("short_delivery_reason") or "").strip()

        if not reason:
            raise ValidationError({"reason": "Enter the reason for this store purchase request."})
        if not isinstance(payload_lines, list) or not payload_lines:
            raise ValidationError({"lines": "Add at least one Article to the purchase request."})
        if not store_id and len(store_ids) == 1:
            store_id = str(store_ids[0])
        assignment = assignments.filter(store_id=store_id).first()
        if not assignment:
            raise PermissionDenied("Choose a store assigned to your Store Keeper account.")
        store = assignment.store

        # Opening a requisition is timestamped by the server. A client must
        # not be able to backdate or postdate the operational document.
        expected_date = timezone.localdate()

        prepared_lines = []
        seen_items = set()
        today = timezone.localdate()
        for index, payload in enumerate(payload_lines, start=1):
            if not isinstance(payload, dict):
                raise ValidationError({"lines": f"Line {index} is not valid."})
            item_id = str(payload.get("item") or "").strip()
            if not item_id:
                raise ValidationError({"lines": f"Choose an Article on line {index}."})
            if item_id in seen_items:
                raise ValidationError({"lines": "The same Article cannot be added twice."})
            seen_items.add(item_id)
            try:
                quantity = Decimal(str(payload.get("quantity") or "0"))
            except (InvalidOperation, TypeError, ValueError):
                raise ValidationError({"lines": f"Enter a valid quantity on line {index}."})
            if quantity <= 0:
                raise ValidationError({"lines": f"Quantity on line {index} must be greater than zero."})

            item = Item.objects.select_related("base_unit").filter(
                pk=item_id, is_active=True
            ).first()
            if not item:
                raise ValidationError({"lines": f"Article on line {index} is unavailable."})

            quotations = SupplierItemPrice.objects.filter(
                item=item,
                is_active=True,
                effective_from__lte=today,
            ).filter(
                models.Q(quotation_valid_until__isnull=True)
                | models.Q(quotation_valid_until__gte=today)
            ).select_related("unit", "item__base_unit")
            reference_costs = [
                quotation.base_unit_price
                for quotation in quotations
                if quotation.unit_price > 0
            ]
            reference_cost = min(reference_costs) if reference_costs else Decimal("0.00")
            prepared_lines.append((item, quantity, reference_cost, str(payload.get("note") or "").strip()))

        with transaction.atomic():
            purchase = PurchaseRequisition.objects.create(
                request_type=RequisitionType.HOTEL_PURCHASE,
                procurement_source=ProcurementSource.STORE_PURCHASE,
                requester=employee,
                department=employee.department,
                branch=store.branch,
                expected_date=expected_date,
                reason=reason,
                control_notes=f"Store replenishment request for {store}.",
                created_by=request.user,
            )
            for item, quantity, reference_cost, note in prepared_lines:
                RequisitionItem.objects.create(
                    requisition=purchase,
                    item=item,
                    unit=item.base_unit,
                    quantity=quantity,
                    approved_quantity=quantity,
                    estimated_unit_cost=reference_cost,
                    description=note or f"Store replenishment for {store}.",
                    destination_type=RequisitionItem.DESTINATION_STORE,
                    destination_store=store,
                    created_by=request.user,
                )
            purchase.status = PRStatus.APPROVED
            purchase.approved_at = timezone.now()
            purchase.save(update_fields=["status", "approved_at", "updated_at"])
            purchase.record_history(
                action="store_purchase_request_created",
                previous_status=PRStatus.DRAFT,
                actor=request.user,
                comments=f"Store Keeper created a purchase request for {store}.",
                metadata={
                    "destination_store": str(store.pk),
                    "destination_store_name": store.name,
                    "item_count": len(prepared_lines),
                },
            )

        notify_roles(
            ("Procurement Manager", "Procurement Officer"),
            title=f"{purchase.requisition_number} is ready for Procurement",
            message=f"{employee} created a Store Purchase Request for {store}. Review and prepare the purchase.",
            branch=store.branch,
            created_by=request.user,
        )

        row = PurchaseRequisitionSerializer(purchase, context={"request": request}).data
        row["destination_store"] = str(store.pk)
        row["destination_store_name"] = store.name
        row["item_count"] = len(prepared_lines)
        return Response(row, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="cancel-store-purchase-request")
    def cancel_store_purchase_request(self, request, pk=None):
        employee = self._store_purchase_employee(request)
        requisition = self.get_object()
        if (
            requisition.procurement_source != ProcurementSource.STORE_PURCHASE
            or requisition.requester_id != employee.id
        ):
            raise PermissionDenied("You can only cancel a Store Purchase Request that you created.")
        if requisition.purchase_orders.exists() or requisition.status not in (
            PRStatus.APPROVED,
            PRStatus.DRAFT,
        ):
            raise ValidationError(
                "This purchase request has already entered Procurement processing and can no longer be cancelled here."
            )
        previous = requisition.status
        requisition.status = PRStatus.CANCELLED
        requisition.cancelled_at = timezone.now()
        requisition.save(update_fields=["status", "cancelled_at", "updated_at"])
        requisition.record_history(
            action="store_purchase_request_cancelled",
            previous_status=previous,
            actor=request.user,
            comments=str(request.data.get("comments") or "Cancelled by Store Keeper.").strip(),
        )
        return Response(PurchaseRequisitionSerializer(requisition, context={"request": request}).data)

    @action(detail=False, methods=["get"], url_path="workspace")
    def workspace(self, request):
        """Return the connected records needed by one procurement tab in one request."""
        stage = request.query_params.get("stage", "request")
        allowed = {"request", "quote", "lpo", "receipt", "inspect", "return"}
        if stage not in allowed:
            raise ValidationError({"stage": "Choose request, quote, lpo, receipt, inspect, or return."})
        stage_permission = {
            "request": "procurement.view_purchaserequisition",
            "quote": "inventory.view_supplieritemprice",
            "lpo": "procurement.view_purchaseorder",
            "receipt": "procurement.view_goodsreceiptnote",
            "inspect": "procurement.view_goodsinspection",
            "return": "procurement.view_supplierreturn",
        }[stage]
        stores_receiver = request.user.groups.filter(
            name="Store Keeper"
        ).exists()
        stores_readable_stages = {"lpo", "receipt", "inspect", "return"}
        if not request.user.is_superuser and not request.user.has_perm(stage_permission) and not (
            stores_receiver and stage in stores_readable_stages
        ):
            raise PermissionDenied("You do not have permission to view this procurement stage.")

        orders = None
        if stage in {"lpo", "receipt", "inspect", "return"}:
            orders = scope_purchase_orders_for_user(
                PurchaseOrder.objects.select_related(
                    "requisition", "supplier", "ordered_by", "store", "sent_by", "approved_by"
                ).prefetch_related("approval_workflow__approver__user", "approval_workflow__approver_role", "approval_workflow__decided_by"),
                request.user,
            )
            if stage == "receipt":
                # Self-heal delivery status from the physical GRNs.  Older LPOs
                # may have remained partially_received because receipt status was
                # historically tied to inventory posting.  Receiving must only
                # keep an LPO open while a physical delivery balance remains.
                candidate_ids = list(
                    orders.filter(
                        status__in=(POStatus.ISSUED, POStatus.PARTIALLY_RECEIVED),
                    ).values_list("id", flat=True)
                )
                for candidate in PurchaseOrder.objects.filter(id__in=candidate_ids).prefetch_related(
                    "items__receipt_items__goods_receipt__inspection__items"
                ):
                    candidate.update_receipt_status()
                orders = scope_purchase_orders_for_user(
                    PurchaseOrder.objects.select_related(
                        "requisition", "supplier", "ordered_by", "store", "sent_by", "approved_by"
                    ).prefetch_related("approval_workflow__approver__user", "approval_workflow__approver_role", "approval_workflow__decided_by"),
                    request.user,
                )
            order_ids = orders.values_list("id", flat=True)
            if stage == "lpo" and user_has_role(
                request.user, "System Administrator", "Procurement Manager", "Procurement Officer"
            ):
                # Procurement must see approved requisitions before an LPO exists;
                # otherwise the LPO creation selector is an impossible empty state.
                requisitions = self.get_queryset()
            else:
                requisitions = self.queryset.filter(
                    id__in=orders.values_list("requisition_id", flat=True)
                )
        else:
            requisitions = self.get_queryset()
            order_ids = PurchaseOrder.objects.none().values_list("id", flat=True)
        requisition_ids = requisitions.values_list("id", flat=True)
        payload = {
            "requisitions": PurchaseRequisitionSerializer(requisitions, many=True, context={"request": request}).data,
        }

        # LPO preparation is a direct entry point, not a second tab dependent
        # on a previously cached quotation workspace. Return the same scoped
        # requisition lines for authorized Procurement operators only; other
        # LPO reviewers and receiving roles do not gain requisition-line access.
        lpo_preparation = stage == "lpo" and (
            request.user.is_superuser or (
                user_has_role(request.user, "Procurement Manager", "Procurement Officer")
                and request.user.has_perm("procurement.view_requisitionitem")
            )
        )
        if stage in {"request", "quote"} or lpo_preparation:
            lines = RequisitionItem.objects.filter(requisition_id__in=requisition_ids)
            payload["requisitionItems"] = RequisitionItemSerializer(lines, many=True, context={"request": request}).data
            if stage == "quote":
                # Supplier quotations are part of the Procurement sourcing workspace.
                # Return the active catalogue rows for the exact requisition Articles
                # instead of relying on the application's unrelated global data load.
                # This prevents a valid Cost Controller quotation from appearing as
                # "not attached" in Procurement when another reference-data request
                # was delayed, permission-scoped, or stale in the browser.
                from apps.inventory.models import SupplierItemPrice
                from apps.inventory.serializers import SupplierItemPriceSerializer

                item_ids = lines.values_list("item_id", flat=True).distinct()
                supplier_prices = SupplierItemPrice.objects.filter(
                    item_id__in=item_ids,
                    is_active=True,
                    supplier__is_active=True,
                    item__is_active=True,
                ).select_related("supplier", "item", "item__category", "unit")
                payload["supplierItems"] = SupplierItemPriceSerializer(
                    supplier_prices,
                    many=True,
                    context={"request": request},
                ).data
        if stage == "request" and (
            request.user.is_superuser or request.user.has_perm("approvals.view_approvalworkflow")
        ):
            approvals = ApprovalWorkflow.objects.filter(requisition_id__in=requisition_ids)
            payload["approvals"] = ApprovalWorkflowSerializer(approvals, many=True, context={"request": request}).data
        if stage in {"lpo", "receipt", "inspect", "return"}:
            payload["orders"] = PurchaseOrderSerializer(orders, many=True, context={"request": request}).data
            payload["orderItems"] = PurchaseOrderItemSerializer(
                PurchaseOrderItem.objects.filter(purchase_order_id__in=order_ids),
                many=True, context={"request": request},
            ).data
            # Approval queues are authoritative server-side role queues.  Do not
            # make Finance/GM reconstruct their inbox from serialized status text.
            approval_role = requested_lpo_approval_role(request) if stage == "lpo" else None
            if stage == "lpo" and approval_role:
                approval_queue_orders = current_lpo_approval_queue(
                    orders, request.user, approval_role
                ).distinct()
                payload["approvalQueueOrders"] = PurchaseOrderSerializer(
                    approval_queue_orders,
                    many=True,
                    context={"request": request},
                ).data
        if stage in {"receipt", "inspect", "return"}:
            if user_has_role(request.user, *RECEIVING_ROLES) and not user_has_role(
                request.user, *COMMERCIAL_CONTROL_ROLES
            ):
                # Receiving history must remain visible after an LPO becomes
                # fully received and therefore drops out of the ready-LPO list.
                receipts = GoodsReceiptNote.objects.filter(
                    received_by=getattr(request.user, "employee_profile", None)
                ).select_related(
                    "received_by__user",
                    "purchase_order__supplier",
                    "purchase_order__store",
                    "purchase_order__requisition__branch",
                )
            else:
                receipts = GoodsReceiptNote.objects.filter(
                    purchase_order_id__in=order_ids
                ).select_related(
                    "received_by__user",
                    "purchase_order__supplier",
                    "purchase_order__store",
                    "purchase_order__requisition__branch",
                )
            receipt_ids = receipts.values_list("id", flat=True)
            payload["receipts"] = GoodsReceiptNoteSerializer(receipts, many=True, context={"request": request}).data
            payload["receiptItems"] = GoodsReceiptItemSerializer(
                GoodsReceiptItem.objects.filter(goods_receipt_id__in=receipt_ids)
                .select_related("item", "purchase_order_item__unit")
                .prefetch_related("inspection_items"),
                many=True, context={"request": request},
            ).data
        if stage == "inspect":
            inspections = GoodsInspection.objects.filter(goods_receipt_id__in=receipt_ids)
            payload["inspections"] = GoodsInspectionSerializer(inspections, many=True, context={"request": request}).data
            payload["inspectionItems"] = GoodsInspectionItemSerializer(
                GoodsInspectionItem.objects.filter(inspection__goods_receipt_id__in=receipt_ids),
                many=True, context={"request": request},
            ).data
        if stage == "return":
            returns = SupplierReturn.objects.filter(goods_receipt_id__in=receipt_ids)
            payload["returns"] = SupplierReturnSerializer(returns, many=True, context={"request": request}).data
            payload["returnItems"] = SupplierReturnItemSerializer(
                SupplierReturnItem.objects.filter(supplier_return__goods_receipt_id__in=receipt_ids),
                many=True, context={"request": request},
            ).data
        return Response(payload)

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user
        employee = getattr(user, "employee_profile", None)

        if user.is_superuser or user_has_role(user, "System Administrator"):
            return queryset

        # Keep requisition visibility aligned with the LPO that will be created
        # from it. A request must not be visible to Procurement at sourcing and
        # then disappear from the same user's LPO queue after handoff.
        if user_has_role(user, "Financial Manager", "General Manager"):
            if not employee or not employee.is_active or not employee.branch_id:
                return queryset.none()
            if employee.branch.hotel_id:
                return queryset.filter(hotel_id=employee.branch.hotel_id)
            # Legacy branches without a linked hotel must not expose global PRs.
            return queryset.filter(branch_id=employee.branch_id)

        if user_has_role(user, "Procurement Manager", "Procurement Officer"):
            if not employee or not employee.is_active or not employee.branch_id:
                return queryset.none()
            return queryset.filter(branch_id=employee.branch_id)

        if not employee:
            return queryset.none()
        if user.groups.filter(name="Store Keeper").exists():
            return queryset.filter(branch=employee.branch)
        return queryset.filter(requester=employee)

    def perform_destroy(self, instance):
        if instance.status != PRStatus.DRAFT:
            raise ValidationError(
                "Submitted procurement records cannot be deleted. Cancel or close the requisition instead."
            )
        instance.delete()

    @action(detail=True, methods=["get"])
    def readiness(self, request, pk=None):
        return Response(self.get_object().submission_readiness())

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        requisition = self.get_object()
        enforce_readiness(requisition.submission_readiness())
        try:
            requisition.submit(actor=request.user)
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        serializer = self.get_serializer(requisition)
        return Response(serializer.data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        requisition = self.get_object()
        try:
            requisition.cancel(
                actor=request.user,
                comments=str(request.data.get("comments", "")),
            )
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        serializer = self.get_serializer(requisition)
        return Response(serializer.data)

    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        requisition = self.get_object()
        try:
            requisition.close(
                actor=request.user,
                comments=str(request.data.get("comments", "")),
            )
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(requisition).data)

    def _allocate_procurement_line(self, request, requisition, payload):
        from apps.inventory.models import SupplierItemPrice

        line = requisition.items.select_for_update().select_related("item").filter(
            pk=payload.get("line_id") or payload.get("id")
        ).first()
        if not line:
            raise ValidationError({"line_id": "Select an Article from this Store Requisition."})
        price = SupplierItemPrice.objects.select_for_update().filter(
            pk=payload.get("supplier_price"), is_active=True
        ).order_by("pk").first()
        if not price or price.item_id != line.item_id:
            raise ValidationError({"supplier_price": f"Choose an active vetted supplier quotation for {line.item}."})
        # Client-facing procurement quantities remain in the Article base/request UOM.
        # A supplier quotation may be expressed in a larger purchase pack (for
        # example a carton of 5 reams), but that must never turn a request for
        # 1 ream into an LPO quantity of 0.20 carton.  Keep the requested
        # quantity intact and convert only the supplier's quoted price to the
        # base UOM used on the LPO.
        try:
            quantity = Decimal(str(payload.get("quantity") or "0"))
        except (InvalidOperation, TypeError, ValueError) as error:
            raise ValidationError({"quantity": "Enter a valid procurement quantity."}) from error
        if not quantity.is_finite():
            raise ValidationError({"quantity": "Enter a valid finite procurement quantity."})
        previously_allocated = line.procurement_quantity
        maximum_quantity = (
            previously_allocated
            if previously_allocated is not None
            else line.remaining_order_quantity
        )
        if quantity <= 0 or quantity > maximum_quantity:
            raise ValidationError({
                "quantity": (
                    f"Procurement quantity for {line.item} must be positive and cannot exceed "
                    f"{maximum_quantity}."
                )
            })
        quote_unit = price.unit or line.item.base_unit
        conversion_factor = line.item.conversion_factor_for_unit(quote_unit)
        if conversion_factor <= 0:
            raise ValidationError({
                "supplier_price": f"The supplier quotation UOM for {line.item} has no valid conversion."
            })
        supplied_unit_price = payload.get("unit_price")
        if supplied_unit_price not in (None, ""):
            try:
                requested_price = Decimal(str(supplied_unit_price))
            except (InvalidOperation, TypeError, ValueError):
                raise ValidationError({"unit_price": "Enter a valid supplier price."})
            if requested_price != price.unit_price:
                raise PermissionDenied(
                    "Supplier prices are set by the Cost Controller and are read-only in Procurement."
                )
        confirmed_price = price.unit_price
        if confirmed_price is None or not confirmed_price.is_finite() or confirmed_price <= 0:
            raise ValidationError({"supplier_price": f"The approved supplier price for {line.item} is invalid."})
        try:
            base_unit_price = (confirmed_price / conversion_factor).quantize(Decimal("0.01"))
        except (InvalidOperation, ZeroDivisionError) as error:
            raise ValidationError({
                "supplier_price": f"The approved supplier quotation for {line.item} cannot be converted to the Article unit."
            }) from error
        line.procurement_supplier = price.supplier
        line.procurement_supplier_price = price
        line.procurement_unit = line.item.base_unit
        line.procurement_quantity = quantity
        line.procurement_unit_cost = base_unit_price
        line.procurement_note = str(payload.get("note") or "").strip()
        line.procurement_allocated_at = timezone.now()
        line.procurement_allocated_by = request.user
        line.full_clean()
        line.save(update_fields=[
            "procurement_supplier", "procurement_supplier_price", "procurement_unit",
            "procurement_quantity", "procurement_unit_cost", "procurement_note",
            "procurement_allocated_at", "procurement_allocated_by", "updated_at",
        ])
        return line

    @action(detail=True, methods=["post"], url_path="reject-all-items")
    def reject_all_items(self, request, pk=None):
        requisition = self.get_object()
        if not user_has_role(request.user, "System Administrator", "Procurement Manager", "Procurement Officer"):
            raise PermissionDenied("Only Procurement can reject the procurement requisition.")
        if requisition.status not in (PRStatus.APPROVED, PRStatus.PARTIALLY_ORDERED):
            raise ValidationError("Only an approved Store Requisition can be rejected by Procurement.")
        reason = str(request.data.get("reason") or "").strip()
        if not reason:
            raise ValidationError({"reason": "Enter the reason for rejecting the requisition."})
        if requisition.purchase_orders.exclude(status__in=(POStatus.REJECTED, POStatus.CANCELLED)).exists():
            raise ValidationError("An active LPO already exists. Reject the LPO through its approval workflow instead.")
        with transaction.atomic():
            locked = PurchaseRequisition.objects.select_for_update().get(pk=requisition.pk)
            now = timezone.now()
            locked.items.select_for_update().update(
                approved_quantity=Decimal("0.00"),
                rejection_stage="Procurement Manager",
                rejection_reason=reason,
                rejected_at=now,
                rejected_by=request.user,
                procurement_supplier=None,
                procurement_supplier_price=None,
                procurement_unit=None,
                procurement_quantity=None,
                procurement_unit_cost=None,
                procurement_note=reason,
                procurement_allocated_at=None,
                procurement_allocated_by=None,
                updated_at=now,
            )
            previous = locked.status
            locked.status = PRStatus.REJECTED
            locked.rejected_at = now
            locked.save(update_fields=["status", "rejected_at", "updated_at"])
            locked.record_history(
                action="procurement_rejected_all_items",
                previous_status=previous,
                actor=request.user,
                comments=reason,
                metadata={"all_items_rejected": True},
            )
            source = locked.source_store_requisition
            if source:
                from core.constants.choices import StoreRequisitionStatus
                source.status = StoreRequisitionStatus.REJECTED
                source.rejection_reason = reason
                source.save(update_fields=["status", "rejection_reason", "updated_at"])
        return Response(self.get_serializer(locked).data)

    @action(detail=True, methods=["post"], url_path="review-and-allocate")
    def review_and_allocate(self, request, pk=None):
        """One atomic Procurement decision for all articles, without skipping approvals.

        Every active line is supplied, even if unchanged. Quantities can only
        reduce, supplier prices remain Cost Controller-controlled, and an
        existing LPO prevents retrospective edits.
        """
        requisition = self.get_object()
        if not user_has_role(request.user, "Procurement Manager", "Procurement Officer"):
            raise PermissionDenied("Only Procurement can review and allocate purchase requisitions.")
        decisions = request.data.get("lines")
        if not isinstance(decisions, list) or not decisions:
            raise ValidationError({"lines": "Review each requisition article before saving."})
        try:
            with transaction.atomic():
                locked = PurchaseRequisition.objects.select_for_update().get(pk=requisition.pk)
                if locked.status not in (PRStatus.APPROVED, PRStatus.PARTIALLY_ORDERED):
                    raise ValidationError("Only approved requisitions can be allocated.")
                lines = list(locked.items.select_for_update().order_by("pk"))
                by_id = {}
                for decision in decisions:
                    if not isinstance(decision, dict):
                        raise ValidationError({"lines": "Each article needs a quantity and supplier decision."})
                    key = str(decision.get("line_id") or "")
                    if not key or key in by_id:
                        raise ValidationError({"lines": "Article decisions must have unique line IDs."})
                    by_id[key] = decision
                if set(by_id) != {str(line.pk) for line in lines}:
                    raise ValidationError({"lines": "Review every article in this requisition."})
                validated = []
                for line in lines:
                    choice = by_id[str(line.pk)]
                    if line.purchase_order_items.exists():
                        raise ValidationError("An LPO exists for an article; review the LPO instead.")
                    try:
                        qty = Decimal(str(choice.get("approved_quantity")))
                        allocation_qty = Decimal(str(choice.get("quantity") or "0"))
                    except (InvalidOperation, TypeError, ValueError) as error:
                        raise ValidationError({"lines": "Enter valid article quantities."}) from error
                    if not qty.is_finite() or not allocation_qty.is_finite():
                        raise ValidationError({"lines": "Quantities must be finite."})
                    current = line.approved_quantity if line.approved_quantity is not None else line.quantity
                    if qty < 0 or qty > current:
                        raise ValidationError({"lines": f"{line.item}: quantity cannot exceed {current}."})
                    reason = str(choice.get("reason") or "").strip()
                    if qty < current and not reason:
                        raise ValidationError({"lines": f"{line.item}: explain any quantity reduction."})
                    if qty > 0 and (allocation_qty <= 0 or allocation_qty > qty or not choice.get("supplier_price")):
                        raise ValidationError({"lines": f"{line.item}: select a supplier and positive quantity within {qty}."})
                    if qty == 0 and allocation_qty != 0:
                        raise ValidationError({"lines": f"{line.item}: rejected articles cannot be purchased."})
                    validated.append((line, qty, current, allocation_qty, reason, choice))
                if not any(qty > 0 for _, qty, _, _, _, _ in validated):
                    raise ValidationError("Use Reject entire requisition to reject every article.")
                updated = []
                now = timezone.now()
                for line, qty, current, allocation_qty, reason, choice in validated:
                    if qty != current:
                        RequisitionItem.objects.filter(pk=line.pk).update(
                            approved_quantity=qty,
                            rejection_stage="Procurement Manager" if qty == 0 else "",
                            rejection_reason=reason if qty == 0 else "",
                            rejected_at=now if qty == 0 else None,
                            rejected_by=request.user if qty == 0 else None,
                            procurement_supplier=None,
                            procurement_supplier_price=None,
                            procurement_unit=None,
                            procurement_quantity=None,
                            procurement_unit_cost=None,
                            procurement_note=reason if qty < current else "",
                            procurement_allocated_at=None,
                            procurement_allocated_by=None,
                            updated_at=now,
                        )
                        locked.record_history(
                            action="procurement_line_quantity_review", actor=request.user,
                            comments=reason,
                            metadata={
                                "line_id": str(line.pk), "item": str(line.item),
                                "previous_quantity": str(current), "approved_quantity": str(qty),
                                "rejected": qty == 0,
                            },
                        )
                    if qty > 0:
                        payload = {
                            "line_id": str(line.pk),
                            "supplier_price": choice["supplier_price"],
                            "quantity": str(allocation_qty),
                            "note": str(choice.get("note") or ""),
                        }
                        updated.append(self._allocate_procurement_line(request, locked, payload))
                locked.record_history(
                    action="procurement_bulk_allocation", actor=request.user,
                    comments="Procurement reviewed and allocated all articles together.",
                    metadata={"allocated_lines": len(updated), "reviewed_lines": len(lines)},
                )
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response({
            "requisition": str(requisition.pk),
            "reviewed_lines": len(lines),
            "allocated_lines": len(updated),
            "ready_for_lpo": True,
        })

    @action(detail=True, methods=["post"], url_path="allocate-line")
    def allocate_line(self, request, pk=None):
        requisition = self.get_object()
        if not user_has_role(request.user, "System Administrator", "Procurement Manager", "Procurement Officer"):
            raise PermissionDenied("Only Procurement can allocate suppliers.")
        if requisition.status not in (PRStatus.APPROVED, PRStatus.PARTIALLY_ORDERED):
            raise ValidationError("Only an approved Store Requisition can be allocated to suppliers.")
        try:
            with transaction.atomic():
                locked = PurchaseRequisition.objects.select_for_update().get(pk=requisition.pk)
                line = self._allocate_procurement_line(request, locked, request.data)
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(RequisitionItemSerializer(line, context=self.get_serializer_context()).data)

    @action(detail=True, methods=["post"], url_path="create-allocated-lpos")
    def create_allocated_lpos(self, request, pk=None):
        requisition = self.get_object()
        if not user_has_role(request.user, "System Administrator", "Procurement Manager", "Procurement Officer"):
            raise PermissionDenied("Only Procurement can prepare LPOs.")
        try:
            orders = requisition.create_allocated_purchase_orders(
                ordered_by=getattr(request.user, "employee_profile", None),
                expected_date=None,
                valid_until=None,
                note=str(request.data.get("note") or ""),
                created_by=request.user,
            )
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(
            PurchaseOrderSerializer(orders, many=True, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["post"], url_path="allocate-and-create-lpos")
    def allocate_and_create_lpos(self, request, pk=None):
        requisition = self.get_object()
        if not user_has_role(request.user, "System Administrator", "Procurement Manager", "Procurement Officer"):
            raise PermissionDenied("Only Procurement can allocate suppliers and prepare LPOs.")
        allocations = request.data.get("lines") or []
        if not isinstance(allocations, list) or not allocations:
            raise ValidationError({"lines": "Allocate at least one requisition line."})
        try:
            with transaction.atomic():
                locked = PurchaseRequisition.objects.select_for_update().get(pk=requisition.pk)
                for allocation in allocations:
                    self._allocate_procurement_line(request, locked, allocation)
                orders = locked.create_allocated_purchase_orders(
                    ordered_by=getattr(request.user, "employee_profile", None),
                    expected_date=None,
                    valid_until=None,
                    note=str(request.data.get("note") or ""),
                    created_by=request.user,
                )
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(
            PurchaseOrderSerializer(orders, many=True, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["post"], url_path="create-purchase-order")
    def create_purchase_order(self, request, pk=None):
        requisition = self.get_object()
        if not user_has_role(request.user, "System Administrator", "Procurement Manager", "Procurement Officer"):
            raise PermissionDenied("Only Procurement can prepare an LPO.")
        try:
            supplier = self._optional_object(Supplier, request.data.get("supplier"))
            ordered_by = self._optional_object(Employee, request.data.get("ordered_by"))
            store = None
            if request.data.get("store"):
                from apps.inventory.models import StoreLocation

                store = self._optional_object(StoreLocation, request.data.get("store"))
            if not ordered_by:
                ordered_by = getattr(request.user, "employee_profile", None)

            order = requisition.create_purchase_order(
                supplier=supplier,
                ordered_by=ordered_by,
                store=store,
                expected_date=None,
                valid_until=None,
                note=request.data.get("note", ""),
                created_by=request.user if request.user.is_authenticated else None,
            )
        except DjangoValidationError as error:
            raise_drf_validation_error(error)

        serializer = PurchaseOrderSerializer(order, context=self.get_serializer_context())
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    def _optional_object(self, model, pk):
        if not pk:
            return None
        try:
            return model.objects.get(pk=pk)
        except model.DoesNotExist:
            raise ValidationError({model._meta.model_name: "Selected record was not found."})


class RequisitionItemViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = RequisitionItem.objects.select_related("requisition", "item")
    serializer_class = RequisitionItemSerializer
    filterset_fields = ("requisition", "item")
    search_fields = ("item__name", "item__sku")
    ordering_fields = ("quantity", "created_at")

    def get_queryset(self):
        queryset = super().get_queryset()
        if user_has_role(self.request.user, "Department Head") and not self.request.user.is_superuser:
            employee = getattr(self.request.user, "employee_profile", None)
            return queryset.filter(requisition__requester=employee) if employee else queryset.none()
        return queryset

    def perform_create(self, serializer):
        user = self.request.user
        if user_has_role(user, "Department Head") and not user.is_superuser:
            employee = getattr(user, "employee_profile", None)
            requisition = serializer.validated_data.get("requisition")
            if not employee or not requisition or requisition.requester_id != employee.pk:
                raise PermissionDenied("Department Heads can only add lines to their own requisitions.")
            if not requisition.editable:
                raise PermissionDenied("Submitted requisition lines are locked.")
        super().perform_create(serializer)

    @action(detail=True, methods=["post"], url_path="review-quantity")
    def review_quantity(self, request, pk=None):
        if not user_has_role(request.user, "System Administrator", "Procurement Manager", "Procurement Officer"):
            raise PermissionDenied("Only Procurement can change the procurement requisition quantity.")
        line = self.get_object()
        if line.requisition.status not in (PRStatus.APPROVED, PRStatus.PARTIALLY_ORDERED):
            raise ValidationError("Only an approved procurement requisition can be reviewed by Procurement.")
        if line.purchase_order_items.exists():
            raise ValidationError("An LPO already exists for this item. Review its quantity on the LPO instead.")
        try:
            approved_quantity = Decimal(str(request.data.get("approved_quantity")))
        except Exception as error:
            raise ValidationError({"approved_quantity": "Enter a valid quantity."}) from error
        current_quantity = (
            line.approved_quantity
            if line.approved_quantity is not None
            else line.quantity
        )
        if approved_quantity < Decimal("0.00") or approved_quantity > current_quantity:
            raise ValidationError({
                "approved_quantity": (
                    "Quantity must be between 0 and the currently approved "
                    f"quantity of {current_quantity}."
                )
            })
        reason = str(request.data.get("reason") or "").strip()
        if approved_quantity < current_quantity and not reason:
            raise ValidationError({"reason": "Enter the reason for reducing or rejecting this item."})
        with transaction.atomic():
            request_lines = list(
                RequisitionItem.objects.select_for_update()
                .filter(requisition=line.requisition)
                .order_by("pk")
            )
            if approved_quantity == Decimal("0.00"):
                other_positive = any(
                    candidate.pk != line.pk
                    and (candidate.approved_quantity if candidate.approved_quantity is not None else candidate.quantity) > Decimal("0.00")
                    for candidate in request_lines
                )
                if not other_positive:
                    raise ValidationError(
                        "This is the last remaining item. Use Reject entire requisition instead."
                    )
            locked = next(candidate for candidate in request_lines if candidate.pk == line.pk)
            now = timezone.now()
            RequisitionItem.objects.filter(pk=locked.pk).update(
                approved_quantity=approved_quantity,
                rejection_stage="Procurement Manager" if approved_quantity == Decimal("0.00") else "",
                rejection_reason=reason if approved_quantity == Decimal("0.00") else "",
                rejected_at=now if approved_quantity == Decimal("0.00") else None,
                rejected_by=request.user if approved_quantity == Decimal("0.00") else None,
                procurement_supplier=None,
                procurement_supplier_price=None,
                procurement_unit=None,
                procurement_quantity=None,
                procurement_unit_cost=None,
                procurement_note=reason if approved_quantity < current_quantity else "",
                procurement_allocated_at=None,
                procurement_allocated_by=None,
                updated_at=now,
            )
            locked.requisition.record_history(
                action="procurement_line_quantity_review",
                actor=request.user,
                comments=reason,
                metadata={
                    "line_id": str(locked.pk),
                    "item": str(locked.item),
                    "previous_quantity": str(current_quantity),
                    "approved_quantity": str(approved_quantity),
                    "rejected": approved_quantity == Decimal("0.00"),
                },
            )
            locked.refresh_from_db()
        return Response(self.get_serializer(locked).data)

    def perform_destroy(self, instance):
        if not instance.requisition.editable:
            raise ValidationError(
                "Requisition lines can only be removed while the requisition is draft, rejected, or returned."
            )
        instance.delete()


class RequisitionHistoryViewSet(ReadOnlyModelViewSet):
    queryset = RequisitionHistory.objects.select_related(
        "requisition",
        "performed_by",
    )
    serializer_class = RequisitionHistorySerializer
    filterset_fields = ("requisition", "action", "previous_status", "new_status")
    search_fields = (
        "requisition__requisition_number",
        "comments",
        "performed_by__username",
        "performed_by__first_name",
        "performed_by__last_name",
    )
    ordering_fields = ("created_at", "action")

    def get_queryset(self):
        queryset = super().get_queryset()
        visible_requisitions = PurchaseRequisitionViewSet.queryset
        user = self.request.user
        if user.is_superuser or user.groups.filter(
            name__in=(
                "System Administrator",
                "General Manager",
                "Procurement Manager",
                "Procurement Officer",
                "Financial Manager",
            )
        ).exists():
            return queryset
        employee = getattr(user, "employee_profile", None)
        if not employee:
            return queryset.none()
        visible_requisitions = visible_requisitions.filter(requester=employee)
        return queryset.filter(requisition__in=visible_requisitions)


def compare_requisition_vendor_quotes(requisition):
    """Normalize all vendor bids to the *same approved base quantities*.

    Prices quoted by carton, kilogram, etc. cannot be compared by raw pack
    price, and missing, underquoted or expired bids cannot count toward the
    required competitive-sourcing threshold.
    """
    from django.core.exceptions import ValidationError as ModelValidationError

    today = timezone.localdate()
    required_lines = [
        line for line in requisition.items.select_related("item", "unit").all()
        if (line.approved_quantity if line.approved_quantity is not None else line.quantity) > 0
        and not line.rejection_stage
    ]
    expected_ids = {line.pk for line in required_lines}
    threshold = Decimal(str(settings.PROCUREMENT_QUOTATION_THRESHOLD))
    minimum_quotes = int(settings.PROCUREMENT_MIN_QUOTATIONS) if requisition.estimated_total >= threshold else 1
    results = []
    quotes = requisition.vendor_quotations.select_related("supplier").prefetch_related(
        "items__requisition_item__item", "items__unit"
    ).order_by("supplier__name", "pk")
    for quote in quotes:
        reasons = []
        if not quote.supplier.is_active:
            reasons.append("Supplier is inactive.")
        if quote.valid_until and quote.valid_until < today:
            reasons.append("Quotation has expired.")
        quoted_items = {line.requisition_item_id: line for line in quote.items.all()}
        missing = expected_ids - set(quoted_items)
        if missing:
            reasons.append(f"{len(missing)} approved Article(s) are not priced.")
        raw_amount = Decimal("0.00")
        for line in required_lines:
            offered = quoted_items.get(line.pk)
            if not offered:
                continue
            if offered.unit_price <= 0:
                reasons.append(f"No positive quoted price for {line.item.name}.")
                continue
            try:
                required_base = line.item.quantity_in_base_units(
                    line.approved_quantity if line.approved_quantity is not None else line.quantity,
                    line.unit,
                )
                quoted_base = offered.base_quantity
                factor = line.item.conversion_factor_for_unit(offered.unit)
                if factor <= 0:
                    raise ModelValidationError("Invalid article unit conversion.")
                if quoted_base < required_base:
                    reasons.append(f"Quoted quantity is short for {line.item.name}.")
                raw_amount += (required_base / factor) * offered.unit_price
            except (ModelValidationError, ArithmeticError, ValueError):
                reasons.append(f"Invalid purchase unit conversion for {line.item.name}.")
        normalized_total = (
            raw_amount + quote.tax_amount + quote.transport_cost - quote.discount_amount
        ).quantize(Decimal("0.01"))
        if normalized_total <= 0:
            reasons.append("Comparable quotation total must be positive.")
        results.append({
            "id": str(quote.pk),
            "supplier_id": str(quote.supplier_id),
            "supplier_name": quote.supplier.name,
            "valid_until": quote.valid_until.isoformat() if quote.valid_until else None,
            "delivery_date": quote.delivery_date.isoformat() if quote.delivery_date else None,
            "payment_terms": quote.payment_terms,
            "quoted_total": str(quote.total_amount),
            "comparable_total": str(normalized_total),
            "line_count": len(quoted_items),
            "missing_line_count": len(missing),
            "selected": any(line.selected for line in quote.items.all()),
            "qualified": not reasons,
            "blockers": list(dict.fromkeys(reasons)),
            "rank": None,
        })

    valid = sorted(
        (row for row in results if row["qualified"]),
        key=lambda row: (Decimal(row["comparable_total"]), row["supplier_name"], row["id"]),
    )
    for rank, row in enumerate(valid, start=1):
        row["rank"] = rank
    return {
        "requisition_id": str(requisition.pk),
        "requisition_number": requisition.requisition_number,
        "base_currency": "UGX",
        "required_line_count": len(required_lines),
        "qualification_threshold": str(threshold),
        "required_qualified_quotations": minimum_quotes,
        "qualified_quotation_count": len(valid),
        "competitive_sourcing_ready": len(valid) >= minimum_quotes and bool(required_lines),
        "quotes": sorted(results, key=lambda row: (
            not row["qualified"], row["rank"] or 999999, row["supplier_name"], row["id"]
        )),
        "note": "Comparable totals normalize each bid to approved Article quantities; ranking never awards automatically.",
    }


class VendorQuotationViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = VendorQuotation.objects.select_related("requisition", "supplier")
    serializer_class = VendorQuotationSerializer
    filterset_fields = ("requisition", "supplier")
    search_fields = ("supplier__name",)
    ordering_fields = ("total_amount", "created_at")

    def _visible_requisitions(self):
        user = self.request.user
        if not user or not user.is_authenticated or not user.is_active:
            return PurchaseRequisition.objects.none()
        if user.is_superuser or user_has_role(user, "System Administrator"):
            return PurchaseRequisition.objects.all()
        employee = getattr(user, "employee_profile", None)
        if not employee or not employee.is_active or not employee.branch_id:
            return PurchaseRequisition.objects.none()
        if user_has_role(user, "Procurement Manager", "Procurement Officer"):
            return PurchaseRequisition.objects.filter(branch_id=employee.branch_id)
        if user_has_role(user, "Cost Controller", "Financial Manager", "General Manager"):
            if employee.branch.hotel_id:
                return PurchaseRequisition.objects.filter(
                    branch__hotel_id=employee.branch.hotel_id
                )
            return PurchaseRequisition.objects.filter(branch_id=employee.branch_id)
        return PurchaseRequisition.objects.none()

    def get_queryset(self):
        return super().get_queryset().filter(requisition__in=self._visible_requisitions())

    def _require_buyer(self):
        if not user_has_role(self.request.user, "Procurement Manager", "Procurement Officer"):
            raise PermissionDenied("Only an authorized Procurement Manager may select RFQ winners.")
        employee = getattr(self.request.user, "employee_profile", None)
        if not employee or not employee.is_active or not employee.branch_id:
            raise PermissionDenied("An active branch-assigned Procurement employee is required.")

    def perform_create(self, serializer):
        self._require_buyer()
        requisition = serializer.validated_data["requisition"]
        if not self._visible_requisitions().filter(pk=requisition.pk).exists():
            raise PermissionDenied("You may only quote requisitions assigned to your branch.")
        if VendorQuotationItem.objects.filter(quotation__requisition=requisition, selected=True).exists():
            raise ValidationError("RFQ evaluation has already been awarded. The sourcing evidence is locked.")
        super().perform_create(serializer)

    def perform_update(self, serializer):
        self._require_buyer()
        if VendorQuotationItem.objects.filter(
            quotation__requisition=serializer.instance.requisition, selected=True
        ).exists():
            raise ValidationError("The requisition's awarded quotations are immutable.")
        if "requisition" in serializer.validated_data and (
            serializer.validated_data["requisition"].pk != serializer.instance.requisition_id
        ):
            raise ValidationError("A quotation cannot be moved to another requisition.")
        super().perform_update(serializer)

    def perform_destroy(self, instance):
        self._require_buyer()
        if VendorQuotationItem.objects.filter(
            quotation__requisition=instance.requisition, selected=True
        ).exists() or instance.requisition.purchase_orders.exists():
            raise ValidationError("An awarded or commercially committed quotation cannot be deleted.")
        instance.delete()

    @action(detail=False, methods=["get"], url_path="comparison")
    def comparison(self, request):
        requisition_id = request.query_params.get("requisition")
        if not requisition_id:
            raise ValidationError({"requisition": "Choose the approved requisition to compare."})
        requisition = self._visible_requisitions().filter(pk=requisition_id).first()
        if not requisition:
            raise PermissionDenied("The requisition is not available to your property and role.")
        return Response(compare_requisition_vendor_quotes(requisition))

    @action(detail=True, methods=["post"])
    def award(self, request, pk=None):
        self._require_buyer()
        quotation = self.get_object()
        selection_reason = str(request.data.get("selection_reason", "")).strip()
        if not selection_reason:
            raise ValidationError({
                "selection_reason": "Record a written evaluation justification before selecting a winner."
            })
        if quotation.requisition.status in (PRStatus.CANCELLED, PRStatus.REJECTED):
            raise ValidationError("Cancelled or rejected requisitions cannot be awarded.")
        if quotation.requisition.purchase_orders.exists():
            raise ValidationError("An LPO already exists. Do not change the winning quotation after commercial commitment.")

        with transaction.atomic():
            # Prevent two Purchasing users racing to assign different winners.
            requisition = PurchaseRequisition.objects.select_for_update().get(pk=quotation.requisition_id)
            comparison = compare_requisition_vendor_quotes(requisition)
            if not comparison["competitive_sourcing_ready"]:
                raise ValidationError({
                    "detail": "Competitive sourcing is not complete.",
                    "required_quotation_count": comparison["required_qualified_quotations"],
                    "qualified_quotation_count": comparison["qualified_quotation_count"],
                })
            selected = next((row for row in comparison["quotes"] if row["id"] == str(quotation.pk)), None)
            if not selected or not selected["qualified"]:
                raise ValidationError({
                    "detail": "This supplier quotation cannot be awarded.",
                    "blockers": selected["blockers"] if selected else ["Quotation not found."],
                })
            VendorQuotationItem.objects.filter(
                quotation__requisition=requisition
            ).update(selected=False, selection_reason="")
            quotation.items.update(selected=True, selection_reason=selection_reason)
            requisition.record_history(
                action="quotation_awarded",
                previous_status=requisition.status,
                actor=request.user,
                comments=selection_reason,
                metadata={
                    "quotation_id": str(quotation.pk),
                    "supplier_id": str(quotation.supplier_id),
                    "comparable_total": selected["comparable_total"],
                    "qualified_quote_count": comparison["qualified_quotation_count"],
                },
            )
        return Response(self.get_serializer(quotation).data)

class PurchaseOrderViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = PurchaseOrder.objects.select_related(
        "requisition", "supplier", "ordered_by", "store", "sent_by", "approved_by"
    ).prefetch_related("approval_workflow__approver__user", "approval_workflow__approver_role")
    serializer_class = PurchaseOrderSerializer
    filterset_fields = ("status", "requisition", "supplier", "ordered_by", "store")
    search_fields = (
        "lpo_number", "po_number", "supplier__name", "ordered_by__user__employee_code", "store__name"
    )
    ordering_fields = ("po_number", "status", "created_at")

    def perform_destroy(self, instance):
        if instance.status != POStatus.DRAFT:
            raise ValidationError(
                "An LPO that entered approval or supplier processing cannot be deleted. Cancel it instead."
            )
        instance.delete()

    def get_permissions(self):
        if self.action in ("approve_order", "reject_order", "receive_delivery"):
            return [IsAuthenticated()]
        return super().get_permissions()

    def get_queryset(self):
        return scope_purchase_orders_for_user(super().get_queryset(), self.request.user)

    @action(detail=False, methods=["get"], url_path="approval-inbox")
    def approval_inbox(self, request):
        """Return the authenticated manager's current LPO approval inbox."""
        role_name = requested_lpo_approval_role(request)
        if not role_name:
            raise PermissionDenied("Only Purchasing, Finance or General Management can view this approval inbox.")

        queue = current_lpo_approval_queue(self.get_queryset(), request.user, role_name)
        queue = queue.select_related(
            "requisition", "supplier", "ordered_by", "store", "sent_by", "approved_by"
        ).prefetch_related(
            "approval_workflow__approver__user",
            "approval_workflow__approver_role",
            "approval_workflow__decided_by",
        ).order_by("submitted_for_approval_at", "created_at")
        return Response(self.get_serializer(queue, many=True).data)

    @action(detail=False, methods=["get"], url_path="decision-history")
    def decision_history(self, request):
        """Return final General Manager LPO decisions for the user's branch."""
        if not (request.user.is_superuser or user_has_role(request.user, "General Manager")):
            raise PermissionDenied("Only the General Manager can view final LPO decision history.")
        history = self.get_queryset().filter(
            approval_workflow__stage_name__icontains="General Manager",
            approval_workflow__status__in=(ApprovalStatus.APPROVED, ApprovalStatus.REJECTED),
        ).select_related(
            "requisition", "supplier", "ordered_by", "store", "sent_by", "approved_by"
        ).prefetch_related(
            "approval_workflow__approver__user",
            "approval_workflow__approver_role",
            "approval_workflow__decided_by",
        ).distinct().order_by("-updated_at")
        return Response(self.get_serializer(history, many=True).data)

    def _require_procurement_manager(self, request):
        if user_has_role(request.user, "System Administrator"):
            raise PermissionDenied("System Administrators cannot approve, issue, or amend purchase orders.")
        if not user_has_role(request.user, "Procurement Manager", "Procurement Officer"):
            raise PermissionDenied("Only Procurement can perform this LPO action.")

    def _require_receiving_clerk(self, request):
        if user_has_role(request.user, "System Administrator"):
            raise PermissionDenied("System Administrators cannot book supplier deliveries or GRNs.")
        if not user_has_role(request.user, *RECEIVING_ROLES):
            raise PermissionDenied("Only the Receiving Clerk can receive supplier deliveries.")
        employee = getattr(request.user, "employee_profile", None)
        if not employee or not employee.is_active:
            raise PermissionDenied("An active Receiving Clerk employee profile is required.")
        return employee

    @action(detail=True, methods=["post"], url_path="receive-delivery")
    def receive_delivery(self, request, pk=None):
        """Receive an issued LPO and generate a GRN.

        The Receiving Clerk completes the blind count and inspection, then
        accepted goods immediately increase Stock on Hand in the same atomic
        transaction. Rejected quantities are excluded; a failed posting rolls
        back the entire delivery. No second Stores posting is required.
        """
        employee = self._require_receiving_clerk(request)
        supplier_invoice_no = str(request.data.get("supplier_invoice_no") or "").strip()
        delivery_note_no = str(request.data.get("delivery_note_no") or "").strip()
        # Receipt time is captured by the server when the Receiving Clerk
        # records the delivery; a browser cannot backdate or postdate a GRN.
        received_date = timezone.localdate()
        payload_lines = request.data.get("lines") or []
        short_delivery_reason = str(request.data.get("short_delivery_reason") or "").strip()

        # Receiving is a record of a physical delivery, not necessarily an
        # invoice-matching event. Suppliers may deliver before invoicing.
        if not supplier_invoice_no and not delivery_note_no:
            raise ValidationError({
                "supplier_invoice_no": (
                    "Enter the genuine supplier invoice number or a delivery note "
                    "reference for this physical delivery."
                ),
            })
        if not isinstance(payload_lines, list) or not payload_lines:
            raise ValidationError({"lines": "Enter the quantity received for at least one LPO item."})

        try:
            with transaction.atomic():
                order = PurchaseOrder.objects.select_for_update().get(pk=self.get_object().pk)
                if order.status not in (POStatus.ISSUED, POStatus.PARTIALLY_RECEIVED):
                    raise ValidationError("Only an issued or partially received LPO can be received.")

                order_branch_id = getattr(order.requisition, "branch_id", None)
                if employee and order_branch_id and employee.branch_id != order_branch_id:
                    raise PermissionDenied("This LPO belongs to a different branch.")

                # Accepted goods post immediately, requiring the same OPEN
                # fiscal-period lock as independently posted GRNs. Missing
                # periods or a concurrent close block the entire receipt.
                from apps.inventory.stores_fulfillment import require_open_period
                require_open_period(order_branch_id, received_date)

                order_lines = {
                    str(line.pk): line
                    for line in PurchaseOrderItem.objects.select_for_update().filter(
                        purchase_order=order
                    )
                }
                normalized = []
                seen = set()
                for entry in payload_lines:
                    line_id = str(entry.get("purchase_order_item") or entry.get("id") or "").strip()
                    if not line_id or line_id in seen:
                        continue
                    seen.add(line_id)
                    line = order_lines.get(line_id)
                    if not line:
                        raise ValidationError({"lines": "One of the selected items does not belong to this LPO."})
                    try:
                        quantity = Decimal(str(entry.get("quantity_received") or "0"))
                    except Exception as error:
                        raise ValidationError({"lines": "Received quantities must be valid numbers."}) from error
                    if not quantity.is_finite() or quantity < Decimal("0.00"):
                        raise ValidationError({"lines": "Counted quantities must be finite and non-negative."})
                    if quantity.as_tuple().exponent < -4:
                        raise ValidationError({"lines": "Received quantity supports at most four decimal places."})
                    try:
                        rejected = Decimal(str(entry.get("quantity_rejected") or "0"))
                    except Exception as error:
                        raise ValidationError({"lines": "Rejected quantities must be valid numbers."}) from error
                    rejection_reason = str(entry.get("rejection_reason") or "").strip()
                    if not rejected.is_finite() or rejected < 0 or rejected > quantity:
                        raise ValidationError({"lines": "Rejected quantity cannot exceed counted quantity."})
                    if rejected.as_tuple().exponent < -4:
                        raise ValidationError({"lines": "Rejected quantity supports at most four decimal places."})
                    if rejected and not rejection_reason:
                        raise ValidationError({"lines": "Enter a reason for every rejected quantity."})
                    if quantity <= Decimal("0.00"):
                        continue
                    normalized.append((
                        line,
                        quantity,
                        entry.get("expiry_date") or None,
                        str(entry.get("batch_number") or "").strip(),
                        entry.get("delivery_temperature"),
                        rejected,
                        rejection_reason,
                    ))

                if not normalized:
                    raise ValidationError({"lines": "Enter a received quantity greater than zero."})

                incoming_by_line = {str(line.pk): quantity for line, quantity, *_ in normalized}
                short_lines = []
                for line in order_lines.values():
                    already_received = sum(
                        (
                            receipt_item.committed_purchase_quantity
                            for receipt_item in line.receipt_items.exclude(goods_receipt__status=GoodsReceiptStatus.CANCELLED)
                        ),
                        Decimal("0.00"),
                    )
                    due = max((line.approved_quantity or Decimal("0.00")) - already_received, Decimal("0.00"))
                    incoming = incoming_by_line.get(str(line.pk), Decimal("0.00"))
                    if incoming < due:
                        short_lines.append({
                            "item": str(line.item),
                            "due": str(due),
                            "received": str(incoming),
                            "balance": str(due - incoming),
                        })

                # The clerk records their physical count before the system
                # reveals any ordered quantity or flags a short delivery.
                # A variance explanation may be entered after this count locks.

                receipt = GoodsReceiptNote(
                    purchase_order=order,
                    received_by=employee,
                    received_date=received_date,
                    delivery_note_no=delivery_note_no,
                    supplier_invoice_no=supplier_invoice_no,
                    note=short_delivery_reason if short_lines else "",
                    created_by=request.user if request.user.is_authenticated else None,
                )
                receipt.full_clean()
                receipt.save()

                receipt_items = []
                for order_line, quantity, expiry_date, batch_number, delivery_temperature, rejected, rejection_reason in normalized:
                    receipt_item = GoodsReceiptItem(
                        goods_receipt=receipt,
                        purchase_order_item=order_line,
                        quantity_received=quantity,
                        expiry_date=expiry_date,
                        batch_number=batch_number,
                        delivery_temperature=delivery_temperature,
                        created_by=request.user if request.user.is_authenticated else None,
                    )
                    receipt_item.save()
                    receipt_items.append((receipt_item, rejected, rejection_reason, order_line))

                inspection = GoodsInspection.objects.create(
                    goods_receipt=receipt,
                    inspected_by=employee,
                    inspection_date=received_date,
                    status=GoodsInspectionStatus.ACCEPTED,
                    delivery_note_no=delivery_note_no,
                    remarks=(
                        f"Partial delivery: {short_delivery_reason}"
                        if short_lines
                        else "Receiving Clerk confirmed delivered quantities against the issued LPO."
                    ),
                    created_by=request.user if request.user.is_authenticated else None,
                )
                for receipt_item, rejected, rejection_reason, order_line in receipt_items:
                    rejected_base = (rejected * order_line.conversion_factor).quantize(Decimal("0.0001"))
                    GoodsInspectionItem.objects.create(
                        inspection=inspection,
                        goods_receipt_item=receipt_item,
                        quantity_received=receipt_item.base_quantity,
                        quantity_accepted=receipt_item.base_quantity - rejected_base,
                        quantity_rejected=rejected_base,
                        rejection_reason=rejection_reason,
                        created_by=request.user if request.user.is_authenticated else None,
                    )

                receipt.status = GoodsReceiptStatus.RECEIVED
                receipt.blind_count_locked_at = timezone.now()
                receipt.save(update_fields=["status", "blind_count_locked_at", "updated_at"])

                # Accepted goods post to the correct store exactly once,
                # atomically with the locked blind GRN and inspection record.
                # Rejected quantities are excluded from stock, ledger and WAC.
                # No Store Keeper handoff is needed for successful deliveries.
                receipt.post_to_inventory(posted_by=employee)

                # A supplier delivery is complete when the recorded GRNs cover
                # the full approved LPO quantities.  Do not wait for inventory
                # posting to remove a fully delivered LPO from Receiving's queue.
                order.update_receipt_status()

                if short_lines:
                    order.record_activity(
                        action="PARTIAL_DELIVERY_RECORDED",
                        actor=request.user if request.user.is_authenticated else None,
                        comments=short_delivery_reason,
                        metadata={"short_lines": short_lines, "grn_id": str(receipt.pk)},
                        previous_status=order.status,
                        new_status=order.status,
                    )
                receipt.refresh_from_db()
        except DjangoValidationError as error:
            raise_drf_validation_error(error)

        return Response(
            GoodsReceiptNoteSerializer(receipt, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["get"])
    def readiness(self, request, pk=None):
        return Response(self.get_object().issue_readiness())

    @action(detail=True, methods=["get"], url_path="approval-readiness")
    def approval_readiness(self, request, pk=None):
        return Response(self.get_object().approval_readiness())

    @action(detail=True, methods=["post"], url_path="update-draft-quantities")
    def update_draft_quantities(self, request, pk=None):
        """Allow Procurement to revise draft LPO quantities without changing prices."""
        self._require_procurement_manager(request)
        decisions = request.data.get("lines", [])
        if not isinstance(decisions, list) or not decisions:
            raise ValidationError({"lines": "Provide at least one LPO line quantity."})

        try:
            with transaction.atomic():
                order = PurchaseOrder.objects.select_for_update().get(pk=self.get_object().pk)
                if not order.editable:
                    raise ValidationError("LPO quantities can only be changed while the LPO is draft.")

                # Lock the LPO rows without joining nullable relationships.
                # PostgreSQL rejects FOR UPDATE when it is applied to the nullable
                # side of the OUTER JOIN created for unit/requisition_item.
                locked_line_ids = list(
                    PurchaseOrderItem.objects.select_for_update()
                    .filter(purchase_order=order)
                    .order_by("pk")
                    .values_list("pk", flat=True)
                )
                locked_lines = {
                    str(line.pk): line
                    for line in PurchaseOrderItem.objects.filter(pk__in=locked_line_ids)
                    .select_related("item", "unit", "requisition_item")
                    .order_by("pk")
                }
                seen = set()
                for decision in decisions:
                    line_id = str(decision.get("id", "")).strip()
                    if not line_id or line_id in seen or line_id not in locked_lines:
                        raise ValidationError({"lines": "Every quantity decision must reference one unique LPO line."})
                    seen.add(line_id)
                    try:
                        quantity = Decimal(str(decision.get("quantity", "")))
                    except (InvalidOperation, TypeError, ValueError):
                        raise ValidationError({"quantity": "Enter a valid quantity."})
                    if quantity <= Decimal("0.00"):
                        raise ValidationError({"quantity": "LPO quantity must be greater than zero."})

                    line = locked_lines[line_id]
                    requisition_line = line.requisition_item or order.requisition.items.filter(item=line.item).first()
                    if not requisition_line:
                        raise ValidationError({"lines": f"{line.item} is not linked to the source requisition."})

                    ordered_elsewhere = sum(
                        (
                            other.approved_base_quantity
                            for other in PurchaseOrderItem.objects.filter(
                                purchase_order__requisition=order.requisition,
                                item=line.item,
                                purchase_order__status__in=(
                                    POStatus.APPROVED,
                                    POStatus.ISSUED,
                                    POStatus.PARTIALLY_RECEIVED,
                                    POStatus.RECEIVED,
                                ),
                            ).exclude(purchase_order=order)
                        ),
                        Decimal("0.00"),
                    )
                    available_base = max(
                        requisition_line.approved_base_quantity - ordered_elsewhere,
                        Decimal("0.00"),
                    )
                    requested_base = line.item.quantity_in_base_units(quantity, line.unit).quantize(Decimal("0.0001"))
                    if requested_base > available_base:
                        raise ValidationError({
                            "quantity": (
                                f"{line.item}: quantity exceeds the approved requisition balance "
                                f"({available_base} base units available)."
                            )
                        })
                    line.quantity = quantity
                    line.save(update_fields=[
                        "quantity", "base_quantity", "procurement_quantity",
                        "procurement_base_quantity", "purchasing_approved_quantity",
                        "purchasing_approved_base_quantity", "purchasing_reduction_reason",
                        "finance_approved_quantity", "finance_approved_base_quantity",
                        "finance_reduction_reason", "management_approved_quantity",
                        "management_approved_base_quantity", "management_reduction_reason",
                        "updated_at",
                    ])

                if seen != set(locked_lines):
                    raise ValidationError({"lines": "Submit a quantity for every LPO line."})
                order.refresh_from_db()
        except DjangoValidationError as error:
            raise_drf_validation_error(error)

        return Response(self.get_serializer(order).data)

    @action(detail=True, methods=["post"], url_path="submit-for-approval")
    def submit_for_approval(self, request, pk=None):
        order = self.get_object()
        self._require_procurement_manager(request)
        enforce_readiness(order.approval_readiness())
        try:
            order.submit_for_approval()
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(order).data)

    def _current_approval_step(self, order, request):
        from core.constants.choices import ApprovalStatus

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
        order_branch_id = getattr(order.requisition, "branch_id", None)
        if order_branch_id and employee.branch_id != order_branch_id:
            raise PermissionDenied("This LPO belongs to a different branch.")
        # Enforce maker-checker before either a named-employee or role-queue
        # approval path can return. Older LPO workflows may assign a named
        # employee directly, and must not bypass this control.
        if step.stage == 1 and order.ordered_by_id == employee.pk:
            procurement_role = step.approver_role or Group.objects.filter(
                name="Procurement Manager"
            ).first()
            if procurement_role and Employee.objects.filter(
                is_active=True, user__is_active=True,
                user__groups=procurement_role,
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

    @action(detail=True, methods=["post"], url_path="approve")
    def approve_order(self, request, pk=None):
        try:
            with transaction.atomic():
                order = PurchaseOrder.objects.select_for_update().get(pk=self.get_object().pk)
                step = self._current_approval_step(order, request)
                step.approve(
                    comments=str(request.data.get("comments", "")).strip(),
                    decided_by=request.user,
                )
                order.refresh_from_db()
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(order).data)

    @action(detail=True, methods=["post"], url_path="review-quantities")
    def review_quantities(self, request, pk=None):
        order = self.get_object()
        try:
            with transaction.atomic():
                locked_order = PurchaseOrder.objects.select_for_update().get(pk=order.pk)
                step = self._current_approval_step(locked_order, request)
                locked_order.apply_approval_quantity_decisions(
                    stage=step.stage,
                    decisions=request.data.get("lines", []),
                    actor=request.user,
                    comments=str(request.data.get("comments", "")).strip(),
                )
                locked_order.refresh_from_db()
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(locked_order).data)

    @action(detail=True, methods=["post"], url_path="finance-reduce-quantities")
    def finance_reduce_quantities(self, request, pk=None):
        order = self.get_object()
        if not user_has_role(request.user, "System Administrator", "Financial Manager"):
            raise PermissionDenied("Only the Financial Manager can reduce LPO quantities.")
        try:
            with transaction.atomic():
                locked_order = PurchaseOrder.objects.select_for_update().get(pk=order.pk)
                self._current_approval_step(locked_order, request)
                locked_order.apply_finance_quantity_reductions(
                    reductions=request.data.get("lines", []),
                    actor=request.user,
                    comments=str(request.data.get("comments", "")).strip(),
                )
                locked_order.refresh_from_db()
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(locked_order).data)

    @action(detail=True, methods=["post"], url_path="reject")
    def reject_order(self, request, pk=None):
        try:
            with transaction.atomic():
                order = PurchaseOrder.objects.select_for_update().get(pk=self.get_object().pk)
                step = self._current_approval_step(order, request)
                step.reject(
                    comments=str(request.data.get("comments", "")).strip(),
                    decided_by=request.user,
                )
                order.refresh_from_db()
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(order).data)

    @action(detail=True, methods=["post"], url_path="release-for-receiving")
    def release_for_receiving(self, request, pk=None):
        """Release a controlled downloaded LPO to Receiving Clerk without email."""
        self._require_procurement_manager(request)
        employee = getattr(request.user, "employee_profile", None)
        if not employee or not employee.is_active or not employee.branch_id:
            raise PermissionDenied("An active, branch-assigned Procurement employee is required.")
        with transaction.atomic():
            order = PurchaseOrder.objects.select_for_update().get(pk=self.get_object().pk)
            enforce_readiness(order.manual_release_readiness())
            try:
                order.release_for_receiving(released_by=employee)
            except DjangoValidationError as error:
                raise_drf_validation_error(error)
        try:
            from apps.notifications.services import notify_roles
            notify_roles(
                ["Receiving Clerk"],
                branch=order.requisition.branch,
                title=f"LPO {order.lpo_number} ready for receiving",
                message=(
                    "An approved LPO was downloaded for the supplier and "
                    "released internally. Open your Receiving queue to record delivery."
                ),
                created_by=request.user,
            )
        except Exception:
            logger.exception("Could not notify Receiving Clerk for LPO %s", order.lpo_number)
        return Response(self.get_serializer(order).data)

    @action(detail=True, methods=["post"])
    def issue(self, request, pk=None):
        order = self.get_object()
        self._require_procurement_manager(request)
        enforce_readiness(order.issue_readiness())
        sent_by = None
        if request.data.get("sent_by"):
            try:
                sent_by = Employee.objects.get(pk=request.data.get("sent_by"))
            except Employee.DoesNotExist:
                raise ValidationError({"sent_by": "Selected employee was not found."})
        else:
            sent_by = getattr(request.user, "employee_profile", None)
        recipient = str(order.supplier.email or "").strip()
        if not recipient:
            raise ValidationError(
                "The selected supplier has no registered email address. Update the supplier record before sending."
            )
        subject = f"Local Purchase Order {order.lpo_number}"
        communication = ProcurementCommunication.objects.create(
            purchase_order=order,
            supplier=order.supplier,
            recipient=recipient,
            subject=subject,
            status="pending",
            created_by=request.user if request.user.is_authenticated else None,
        )
        try:
            pdf = build_purchase_order_pdf(
                order,
                classification="ORIGINAL COPY",
                printed_by=request.user,
                delivery_date=(timezone.now() + timedelta(days=order.lead_time_days or 0)).date(),
            )
        except Exception as error:
            logger.exception("Could not generate PDF for LPO %s", order.lpo_number)
            communication.status = "failed"
            communication.error_message = str(error)
            communication.save(update_fields=["status", "error_message", "updated_at"])
            order.email_status = "failed"
            order.last_email_error = str(error)
            order.save(update_fields=["email_status", "last_email_error", "updated_at"])
            raise ValidationError({"detail": document_generation_failure_message()})
        try:
            email = EmailMessage(
                subject=subject,
                body=(
                    f"Please find attached Local Purchase Order {order.lpo_number}. "
                    f"Quote this number on your delivery note and invoice."
                ),
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=[recipient],
            )
            email.attach(f"LPO-{order.lpo_number}.pdf", pdf, "application/pdf")
            email.send(fail_silently=False)
        except Exception as error:
            logger.exception("Could not email LPO %s", order.lpo_number)
            communication.status = "failed"
            communication.error_message = str(error)
            communication.save(update_fields=["status", "error_message", "updated_at"])
            order.email_status = "failed"
            order.last_email_error = str(error)
            order.save(update_fields=["email_status", "last_email_error", "updated_at"])
            raise ValidationError({
                "detail": (
                    "Email delivery failed; the lead-time clock was not started. "
                    f"{email_delivery_failure_message(error)}"
                )
            })
        try:
            with transaction.atomic():
                order = PurchaseOrder.objects.select_for_update().get(pk=order.pk)
                order.issue(sent_by=sent_by, sent_to_email=recipient)
                order.email_status = "sent"
                order.last_email_error = ""
                order.save(update_fields=["email_status", "last_email_error", "updated_at"])
                communication.status = "sent"
                communication.sent_at = order.sent_at
                communication.error_message = ""
                communication.save(
                    update_fields=["status", "sent_at", "error_message", "updated_at"]
                )
        except DjangoValidationError as error:
            communication.status = "failed"
            communication.error_message = "Email sent, but the LPO issue state could not be committed."
            communication.save(update_fields=["status", "error_message", "updated_at"])
            raise_drf_validation_error(error)
        try:
            from apps.notifications.services import notify_roles
            notify_roles(
                ["Receiving Clerk"],
                branch=order.requisition.branch,
                title=f"LPO {order.lpo_number} is ready for receiving",
                message=f"The LPO for {order.supplier} has been sent and can now be received against the supplier delivery.",
                created_by=request.user,
            )
        except Exception:
            pass
        serializer = self.get_serializer(order)
        return Response(serializer.data)

    @action(detail=True, methods=["post"])
    def resend(self, request, pk=None):
        order = self.get_object()
        self._require_procurement_manager(request)
        if order.status == POStatus.DRAFT:
            raise ValidationError("Issue the LPO before resending it.")
        recipient = str(order.supplier.email or "").strip()
        if not recipient:
            raise ValidationError(
                "The selected supplier has no registered email address. Update the supplier record before resending."
            )
        communication = ProcurementCommunication.objects.create(
            purchase_order=order, supplier=order.supplier, recipient=recipient,
            subject=f"Local Purchase Order {order.lpo_number}", status="pending",
            created_by=request.user if request.user.is_authenticated else None,
        )
        try:
            pdf = build_purchase_order_pdf(
                order,
                classification="ORIGINAL COPY",
                printed_by=request.user,
            )
        except Exception as error:
            logger.exception("Could not generate PDF for resent LPO %s", order.lpo_number)
            communication.status = "failed"
            communication.error_message = str(error)
            order.email_status = "failed"
            order.last_email_error = str(error)
            communication.save(update_fields=["status", "error_message", "updated_at"])
            order.save(update_fields=["email_status", "last_email_error", "updated_at"])
            raise ValidationError({"detail": document_generation_failure_message()})
        try:
            email = EmailMessage(
                subject=communication.subject,
                body=(
                    f"Please find attached the resent Local Purchase Order {order.lpo_number}. "
                    "Quote this number on your delivery note and invoice."
                ),
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=[recipient],
            )
            email.attach(f"LPO-{order.lpo_number}.pdf", pdf, "application/pdf")
            email.send(fail_silently=False)
            communication.status = "sent"
            communication.sent_at = timezone.now()
            order.email_status = "sent"
            order.last_email_error = ""
        except Exception as error:
            logger.exception("Could not resend LPO %s", order.lpo_number)
            communication.status = "failed"
            communication.error_message = str(error)
            order.email_status = "failed"
            order.last_email_error = str(error)
            raise ValidationError({
                "detail": f"Email delivery failed. {email_delivery_failure_message(error)}"
            })
        finally:
            communication.save(update_fields=["status", "sent_at", "error_message", "updated_at"])
            order.save(update_fields=["email_status", "last_email_error", "updated_at"])
        return Response(self.get_serializer(order).data)

    @action(detail=True, methods=["post"])
    def acknowledge(self, request, pk=None):
        order = self.get_object()
        self._require_procurement_manager(request)
        try:
            order.acknowledge(str(request.data.get("acknowledged_by", "")).strip())
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        ProcurementCommunication.objects.create(
            purchase_order=order, supplier=order.supplier,
            direction=ProcurementCommunication.DIRECTION_INBOUND,
            recipient=order.supplier_acknowledged_by,
            subject=f"Supplier acknowledgement for {order.lpo_number}",
            status="received", sent_at=order.supplier_acknowledged_at,
            created_by=request.user if request.user.is_authenticated else None,
        )
        return Response(self.get_serializer(order).data)

    @action(detail=True, methods=["post"], url_path="print-document")
    def print_document(self, request, pk=None):
        """Reserve ORIGINAL/COPY status before the browser print dialog opens."""
        order = self.get_object()
        self._require_procurement_manager(request)
        try:
            print_record = order.record_print(printed_by=request.user)
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(
            {
                "print_number": print_record.print_number,
                "print_classification": print_record.get_classification_display().upper(),
                "printed_at": print_record.created_at,
                "printed_by": request.user.get_full_name() or request.user.username,
            }
        )

    @action(
        detail=True,
        methods=["get"],
        url_path="preview-document",
        renderer_classes=[PDFRenderer, JSONRenderer],
    )
    def preview_document(self, request, pk=None):
        """Return an inline, non-controlled LPO preview without recording a print."""
        order = self.get_object()
        if not can_view_commercial_data(request):
            raise PermissionDenied(
                "Commercial LPO PDFs are restricted. Receiving staff use the blind Article view."
            )
        try:
            pdf = build_purchase_order_pdf(
                order,
                classification="PREVIEW - NOT A CONTROLLED COPY",
                printed_by=request.user,
                actor_label="Previewed By",
            )
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        except Exception:
            logger.exception("Could not generate preview for LPO %s", order.lpo_number)
            raise ValidationError({
                "detail": (
                    "The LPO preview could not be generated. Check the hotel logo/media "
                    "storage and LPO data, then retry."
                )
            })
        response = HttpResponse(pdf, content_type="application/pdf")
        response["Content-Disposition"] = content_disposition_header(
            False,
            f"LPO-{order.lpo_number}-preview.pdf",
        )
        response["Cache-Control"] = "private, no-store"
        response["X-LPO-Document-Type"] = "PREVIEW"
        return response

    @action(
        detail=True,
        methods=["post"],
        url_path="controlled-document",
        renderer_classes=[PDFRenderer, JSONRenderer],
    )
    def controlled_document(self, request, pk=None):
        """Reserve the print number and return the matching ORIGINAL/COPY PDF."""
        order = self.get_object()
        self._require_procurement_manager(request)
        try:
            with transaction.atomic():
                print_record = order.record_print(printed_by=request.user)
                classification = (
                    "ORIGINAL COPY"
                    if print_record.classification == "original"
                    else "COPY OF ORIGINAL"
                )
                pdf = build_purchase_order_pdf(
                    order,
                    classification=classification,
                    printed_by=request.user,
                )
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        except Exception:
            logger.exception("Could not generate controlled PDF for LPO %s", order.lpo_number)
            raise ValidationError({
                "detail": (
                    "The controlled LPO could not be generated. Check the hotel logo/media "
                    "storage and LPO data, then retry."
                )
            })
        response = HttpResponse(pdf, content_type="application/pdf")
        response["Content-Disposition"] = content_disposition_header(
            False,
            f"LPO-{order.lpo_number}-{print_record.classification}-{print_record.print_number}.pdf",
        )
        response["Cache-Control"] = "private, no-store"
        response["X-LPO-Print-Classification"] = print_record.classification.upper()
        response["X-LPO-Print-Number"] = str(print_record.print_number)
        return response


class PurchaseOrderItemViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = PurchaseOrderItem.objects.select_related("purchase_order", "item", "unit")
    serializer_class = PurchaseOrderItemSerializer
    filterset_fields = ("purchase_order", "item", "unit")
    search_fields = ("purchase_order__po_number", "item__name", "item__sku", "unit__name")
    ordering_fields = ("quantity", "base_quantity", "unit_cost", "created_at")

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user
        employee = getattr(user, "employee_profile", None)
        if user_has_role(user, *RECEIVING_ROLES) and not user_has_role(
            user, *COMMERCIAL_CONTROL_ROLES,
        ):
            return queryset.filter(
                purchase_order__status__in=(POStatus.ISSUED, POStatus.PARTIALLY_RECEIVED)
            )
        if user_has_role(user, "Store Keeper") and not user_has_role(
            user, *COMMERCIAL_CONTROL_ROLES,
        ):
            return queryset.filter(
                purchase_order__store__keeper_assignments__employee=employee,
                purchase_order__store__keeper_assignments__is_active=True,
            ).distinct()
        return queryset

    def perform_destroy(self, instance):
        if not instance.purchase_order.editable:
            raise ValidationError(
                "LPO lines can only be removed while the LPO is draft or rejected."
            )
        order = instance.purchase_order
        instance.delete()
        order.update_total_amount()


class GoodsReceiptNoteViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = GoodsReceiptNote.objects.select_related(
        "received_by__user",
        "purchase_order__supplier",
        "purchase_order__store",
        "purchase_order__requisition__branch",
    )
    serializer_class = GoodsReceiptNoteSerializer
    filterset_fields = ("purchase_order", "received_by", "received_date")
    search_fields = ("purchase_order__po_number", "received_by__user__employee_code")
    ordering_fields = ("received_date", "created_at")

    def perform_destroy(self, instance):
        self._require_receiving_clerk(self.request, instance)
        if instance.status != GoodsReceiptStatus.DRAFT:
            raise ValidationError(
                "A received or posted GRN cannot be deleted. Use cancellation or a controlled reversal."
            )
        instance.delete()

    def get_queryset(self):
        return scope_grn_evidence_for_user(
            super().get_queryset(), self.request.user,
            branch_path="purchase_order__requisition__branch",
            receiving_owner_path="received_by",
        )

    def _require_receiving_clerk(self, request, receipt=None, purchase_order=None):
        user = request.user
        if user.is_superuser or user_has_role(user, "System Administrator"):
            raise PermissionDenied("System Administrators cannot create, post, or cancel GRNs.")
        employee = getattr(user, "employee_profile", None)
        if (
            not user_has_role(user, *RECEIVING_ROLES)
            or not employee or not employee.is_active or not employee.branch_id
        ):
            raise PermissionDenied("Only an active, assigned Receiving Clerk can create or post a GRN.")
        if receipt and (
            receipt.received_by_id != employee.pk
            or receipt.purchase_order.requisition.branch_id != employee.branch_id
        ):
            # The LPO header store is optional. The requisition property is
            # authoritative for GRN ownership and cannot be null-dereferenced.
            raise PermissionDenied("Only the Receiving Clerk who opened this property's GRN can change it.")
        if purchase_order and purchase_order.requisition.branch_id != employee.branch_id:
            raise PermissionDenied("The selected LPO belongs to another property.")

    def perform_create(self, serializer):
        purchase_order = serializer.validated_data["purchase_order"]
        self._require_receiving_clerk(self.request, purchase_order=purchase_order)
        employee = getattr(self.request.user, "employee_profile", None)
        serializer.save(received_by=employee, created_by=self.request.user)

    def perform_update(self, serializer):
        receipt = serializer.instance
        self._require_receiving_clerk(self.request, receipt)
        if receipt.blind_count_locked_at or receipt.status != GoodsReceiptStatus.DRAFT:
            raise ValidationError("Saved blind counts are locked. Use the separate variance note action.")
        candidate_order = serializer.validated_data.get("purchase_order")
        if candidate_order and candidate_order.pk != receipt.purchase_order_id:
            raise ValidationError("A GRN cannot be reassigned to a different purchase order.")
        serializer.save()

    @action(detail=True, methods=["get"], url_path="blind-reconciliation")
    def blind_reconciliation(self, request, pk=None):
        receipt = self.get_object()
        self._require_receiving_clerk(request, receipt)
        from apps.procurement.blind_reconciliation import blind_receiving_reconciliation
        try:
            result = blind_receiving_reconciliation(receipt)
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(result)

    @action(detail=True, methods=["post"], url_path="variance-note")
    def variance_note(self, request, pk=None):
        receipt = self.get_object()
        self._require_receiving_clerk(request, receipt)
        explanation = str(request.data.get("note") or "").strip()
        if not explanation or len(explanation) > 1500:
            raise ValidationError({"note": "Enter a variance explanation of 1–1500 characters."})
        from apps.procurement.blind_reconciliation import blind_receiving_reconciliation
        from apps.audit_logs.models import AuditLog
        try:
            with transaction.atomic():
                locked = GoodsReceiptNote.objects.select_for_update().get(pk=receipt.pk)
                if not locked.blind_count_locked_at or locked.status not in (
                    GoodsReceiptStatus.RECEIVED, GoodsReceiptStatus.INSPECTED,
                    GoodsReceiptStatus.POSTED,
                ):
                    raise ValidationError("Only a saved, locked blind count can receive a variance note.")
                comparison = blind_receiving_reconciliation(locked)
                if not comparison["has_variance"]:
                    raise ValidationError("No delivery quantity variance requires an explanation.")
                if locked.note.strip():
                    raise ValidationError(
                        "A variance note already exists. Further corrections require independent review."
                    )
                locked.note = explanation
                locked.save(update_fields=["note", "updated_at"])
                AuditLog.objects.create(
                    actor=request.user,
                    action="blind_receiving_variance_explained",
                    entity_type="procurement.GoodsReceiptNote",
                    entity_id=locked.pk,
                    metadata={
                        "grn_number": locked.grn_number,
                        "lpo_number": locked.purchase_order.lpo_number,
                        "explanation": explanation,
                        "blind_count_locked_at": locked.blind_count_locked_at.isoformat(),
                    },
                    created_by=request.user,
                )
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(blind_receiving_reconciliation(locked))

    @action(detail=True, methods=["get"])
    def readiness(self, request, pk=None):
        return Response(self.get_object().posting_readiness())

    @action(detail=True, methods=["post"], url_path="post-to-inventory")
    def post_to_inventory(self, request, pk=None):
        receipt = self.get_object()
        self._require_receiving_clerk(request, receipt)
        enforce_readiness(receipt.posting_readiness())
        try:
            receipt.post_to_inventory(
                posted_by=getattr(request.user, "employee_profile", None)
            )
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        serializer = self.get_serializer(receipt)
        return Response(serializer.data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        receipt = self.get_object()
        self._require_receiving_clerk(request, receipt)
        try:
            receipt.cancel()
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(receipt).data)


class GoodsReceiptItemViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = GoodsReceiptItem.objects.select_related(
        "goods_receipt",
        "purchase_order_item__unit",
        "item",
        "store",
        "direct_issue_department",
    ).prefetch_related("inspection_items")
    serializer_class = GoodsReceiptItemSerializer
    filterset_fields = ("goods_receipt", "purchase_order_item", "item", "store", "expiry_date")
    search_fields = ("goods_receipt__purchase_order__po_number", "item__name", "item__sku", "store__name")
    ordering_fields = ("quantity_received", "base_quantity", "unit_cost", "created_at")

    def get_queryset(self):
        return scope_grn_evidence_for_user(
            super().get_queryset(), self.request.user,
            branch_path="goods_receipt__purchase_order__requisition__branch",
            receiving_owner_path="goods_receipt__received_by",
        )

    def _require_receiving_clerk(self, receipt):
        user = self.request.user
        if user_has_role(user, "System Administrator"):
            raise PermissionDenied("System Administrators cannot alter delivered GRN quantities.")
        employee = getattr(user, "employee_profile", None)
        if not user_has_role(user, *RECEIVING_ROLES) or receipt.received_by_id != getattr(employee, "id", None):
            raise PermissionDenied("Only the Receiving Clerk who opened this GRN can enter delivered quantities.")

    def perform_create(self, serializer):
        receipt = serializer.validated_data.get("goods_receipt")
        self._require_receiving_clerk(receipt)
        if receipt.blind_count_locked_at or receipt.status != GoodsReceiptStatus.DRAFT:
            raise ValidationError("Saved blind counts cannot receive extra GRN lines.")
        super().perform_create(serializer)

    def perform_update(self, serializer):
        receipt = serializer.instance.goods_receipt
        self._require_receiving_clerk(receipt)
        if receipt.blind_count_locked_at or receipt.status != GoodsReceiptStatus.DRAFT:
            raise ValidationError("Saved blind counts cannot be edited.")
        super().perform_update(serializer)

    def perform_destroy(self, instance):
        self._require_receiving_clerk(instance.goods_receipt)
        if instance.goods_receipt.blind_count_locked_at or instance.goods_receipt.status != GoodsReceiptStatus.DRAFT:
            raise ValidationError("Saved blind count lines cannot be deleted.")
        if instance.inventory_changes_applied:
            raise ValidationError("Posted GRN lines cannot be removed.")
        if GoodsInspectionItem.objects.filter(goods_receipt_item=instance).exists():
            raise ValidationError("Remove the inspection decision before removing this GRN line.")
        instance.delete()

class VendorQuotationItemViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = VendorQuotationItem.objects.select_related("quotation", "requisition_item", "item", "unit")
    serializer_class = VendorQuotationItemSerializer
    filterset_fields = ("quotation", "requisition_item", "item", "unit", "selected")
    search_fields = ("quotation__supplier__name", "item__name", "item__sku", "selection_reason")
    ordering_fields = ("quantity", "unit_price", "delivery_days", "created_at")

    def get_queryset(self):
        requisitions = VendorQuotationViewSet._visible_requisitions(self)
        return super().get_queryset().filter(quotation__requisition__in=requisitions)

    def _require_editable_quote(self, quote):
        if not user_has_role(self.request.user, "Procurement Manager", "Procurement Officer"):
            raise PermissionDenied("Only Procurement may change supplier bid lines.")
        visible = VendorQuotationViewSet._visible_requisitions(self)
        if not visible.filter(pk=quote.requisition_id).exists():
            raise PermissionDenied("This quotation belongs to another branch.")
        if VendorQuotationItem.objects.filter(
            quotation__requisition=quote.requisition, selected=True
        ).exists() or quote.requisition.purchase_orders.exists():
            raise ValidationError("An awarded or commercially committed quotation cannot be edited.")

    def perform_create(self, serializer):
        self._require_editable_quote(serializer.validated_data["quotation"])
        super().perform_create(serializer)

    def perform_update(self, serializer):
        instance = serializer.instance
        self._require_editable_quote(instance.quotation)
        if "quotation" in serializer.validated_data and (
            serializer.validated_data["quotation"].pk != instance.quotation_id
        ):
            raise ValidationError("A bid line cannot be reassigned to another quotation.")
        if "requisition_item" in serializer.validated_data and (
            serializer.validated_data["requisition_item"].pk != instance.requisition_item_id
        ):
            raise ValidationError("A bid line cannot be reassigned to another Article.")
        super().perform_update(serializer)
        instance.quotation.update_total_amount()

    def perform_destroy(self, instance):
        self._require_editable_quote(instance.quotation)
        if instance.selected:
            raise ValidationError("A selected winning quotation line cannot be removed.")
        quotation = instance.quotation
        instance.delete()
        quotation.update_total_amount()


class GoodsInspectionViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = GoodsInspection.objects.select_related("goods_receipt", "inspected_by")
    serializer_class = GoodsInspectionSerializer
    filterset_fields = ("goods_receipt", "inspected_by", "status", "inspection_date")
    search_fields = ("delivery_note_no", "remarks", "goods_receipt__purchase_order__po_number")
    ordering_fields = ("inspection_date", "status", "created_at")

    def get_queryset(self):
        return scope_grn_evidence_for_user(
            super().get_queryset(), self.request.user,
            branch_path="goods_receipt__purchase_order__requisition__branch",
            receiving_owner_path="goods_receipt__received_by",
        )

    def _require_receiving_clerk(self, receipt):
        user = self.request.user
        if user_has_role(user, "System Administrator"):
            raise PermissionDenied("System Administrators cannot create or alter goods inspections.")
        employee = getattr(user, "employee_profile", None)
        if not user_has_role(user, *RECEIVING_ROLES) or receipt.received_by_id != getattr(employee, "id", None):
            raise PermissionDenied(
                "Only the Receiving Clerk who opened the GRN can record its inspection."
            )

    def perform_create(self, serializer):
        receipt = serializer.validated_data.get("goods_receipt")
        self._require_receiving_clerk(receipt)
        serializer.save(
            inspected_by=getattr(self.request.user, "employee_profile", None),
            created_by=self.request.user,
        )

    def perform_update(self, serializer):
        self._require_receiving_clerk(serializer.instance.goods_receipt)
        if serializer.instance.goods_receipt.blind_count_locked_at:
            raise ValidationError("Locked blind-count inspection evidence is immutable.")
        super().perform_update(serializer)

    def perform_destroy(self, instance):
        self._require_receiving_clerk(instance.goods_receipt)
        if instance.goods_receipt.blind_count_locked_at:
            raise ValidationError("Locked blind-count inspection evidence cannot be deleted.")
        if instance.goods_receipt.status in ("posted", "cancelled"):
            raise ValidationError("Posted or cancelled GRN inspections cannot be removed.")
        instance.delete()


class GoodsInspectionItemViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = GoodsInspectionItem.objects.select_related("inspection", "goods_receipt_item", "item")
    serializer_class = GoodsInspectionItemSerializer
    filterset_fields = ("inspection", "goods_receipt_item", "item")
    search_fields = ("item__name", "item__sku", "rejection_reason")
    ordering_fields = ("quantity_received", "quantity_accepted", "quantity_rejected", "created_at")

    def get_queryset(self):
        return scope_grn_evidence_for_user(
            super().get_queryset(), self.request.user,
            branch_path="inspection__goods_receipt__purchase_order__requisition__branch",
            receiving_owner_path="inspection__goods_receipt__received_by",
        )

    def _require_receiving_clerk(self, inspection):
        user = self.request.user
        if user_has_role(user, "System Administrator"):
            raise PermissionDenied("System Administrators cannot create or alter goods inspections.")
        employee = getattr(user, "employee_profile", None)
        if (
            user.is_superuser or not user_has_role(user, *RECEIVING_ROLES)
            or not employee or not employee.is_active or not employee.branch_id
            or inspection.goods_receipt.received_by_id != employee.pk
            or inspection.goods_receipt.purchase_order.store.branch.hotel_id != employee.branch.hotel_id
        ):
            raise PermissionDenied(
                "Only the active Receiving Clerk assigned to this property's GRN can record inspection lines."
            )

    def perform_create(self, serializer):
        self._require_receiving_clerk(serializer.validated_data.get("inspection"))
        super().perform_create(serializer)

    def perform_update(self, serializer):
        self._require_receiving_clerk(serializer.instance.inspection)
        if serializer.instance.inspection.goods_receipt.blind_count_locked_at:
            raise ValidationError("Locked blind-count inspection decisions cannot be edited.")
        if (
            serializer.validated_data.get("inspection", serializer.instance.inspection).pk
            != serializer.instance.inspection_id
            or serializer.validated_data.get(
                "goods_receipt_item", serializer.instance.goods_receipt_item
            ).pk != serializer.instance.goods_receipt_item_id
        ):
            raise ValidationError(
                "An inspection decision cannot be reassigned to another inspection or receipt line."
            )
        super().perform_update(serializer)

    def perform_destroy(self, instance):
        self._require_receiving_clerk(instance.inspection)
        if instance.inspection.goods_receipt.blind_count_locked_at:
            raise ValidationError("Locked blind-count inspection decisions cannot be deleted.")
        if instance.inspection.goods_receipt.status in ("posted", "cancelled"):
            raise ValidationError("Posted or cancelled GRN inspection decisions cannot be removed.")
        instance.delete()


class SupplierReturnViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = SupplierReturn.objects.select_related("supplier", "goods_receipt", "store", "returned_by")
    serializer_class = SupplierReturnSerializer
    filterset_fields = ("supplier", "goods_receipt", "store", "returned_by", "status", "inventory_changes_applied")
    search_fields = ("return_no", "supplier__name", "goods_receipt__purchase_order__po_number", "reason")
    ordering_fields = ("return_no", "return_date", "status", "created_at")

    def _require_storekeeper_owner(self, supplier_return=None, *, store=None):
        # Historical method name retained for supplier-return item callers.
        # Supplier returns are exclusively controlled by the Cost Controller.
        user = self.request.user
        employee = getattr(user, "employee_profile", None)
        if not user_has_role(user, "Cost Controller") or not employee or not employee.is_active or not employee.branch_id:
            raise PermissionDenied("Only the Cost Controller may process supplier returns.")
        target_store = store or (supplier_return.store if supplier_return is not None else None)
        if target_store is not None:
            # Properties without a parent Hotel must be compared by branch ID.
            # Comparing two NULL hotel IDs would otherwise expose all such
            # independent properties to one Cost Controller.
            actor_hotel_id = employee.branch.hotel_id
            if actor_hotel_id:
                allowed = target_store.branch.hotel_id == actor_hotel_id
            else:
                allowed = getattr(target_store, "branch_id", None) == employee.branch_id
            if not allowed:
                raise PermissionDenied("Supplier return belongs to a different hotel/property.")
        return employee

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user
        employee = getattr(user, "employee_profile", None)
        if not user_has_role(user, "Cost Controller") or not employee or not employee.is_active or not employee.branch_id:
            return queryset.none()
        hotel_id = employee.branch.hotel_id
        if hotel_id:
            return queryset.filter(store__branch__hotel_id=hotel_id)
        return queryset.filter(store__branch_id=employee.branch_id)

    def perform_create(self, serializer):
        receipt = serializer.validated_data["goods_receipt"]
        store = serializer.validated_data["store"]
        employee = self._require_storekeeper_owner(store=store)
        if receipt.status != GoodsReceiptStatus.POSTED:
            raise ValidationError("Return requires a posted GRN.")
        # Supplier returns must originate from the same hotel as the GRN.
        # The optional PO header store is NOT proof of a line destination.
        origin_branch = receipt.purchase_order.requisition.branch
        if employee.branch.hotel_id:
            same_property = origin_branch.hotel_id == employee.branch.hotel_id
        else:
            same_property = origin_branch.pk == employee.branch_id
        if not same_property:
            raise PermissionDenied("Supplier GRN belongs to a different hotel/property.")
        if not receipt.items.filter(
            store_id=store.pk,
            inventory_changes_applied=True,
            inspection_items__quantity_accepted__gt=0,
        ).exists():
            raise ValidationError(
                "Return requires accepted, posted GRN inventory in the selected source store."
            )
        serializer.save(returned_by=employee, created_by=self.request.user)


    def _require_editable_return(self, instance):
        self._require_storekeeper_owner(instance)
        if instance.status != SupplierReturnStatus.DRAFT or instance.inventory_changes_applied:
            raise ValidationError("Posted or acknowledged returns cannot be changed.")

    def perform_update(self, serializer):
        self._require_editable_return(serializer.instance)
        receipt = serializer.validated_data.get("goods_receipt", serializer.instance.goods_receipt)
        store = serializer.validated_data.get("store", serializer.instance.store)
        if (
            receipt.pk != serializer.instance.goods_receipt_id
            or store.pk != serializer.instance.store_id
            or "returned_by" in serializer.validated_data
        ):
            raise ValidationError("Cannot reassign an existing supplier return.")
        serializer.save()

    def perform_destroy(self, instance):
        self._require_editable_return(instance)
        instance.delete()

    @action(detail=True, methods=["post"])
    def apply(self, request, pk=None):
        supplier_return = self.get_object()
        self._require_storekeeper_owner(supplier_return)
        try:
            supplier_return.apply_inventory_changes(
                dispatched_by=getattr(request.user, "employee_profile", None)
            )
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(supplier_return).data)

    @action(detail=True, methods=["post"])
    def acknowledge(self, request, pk=None):
        supplier_return = self.get_object()
        self._require_storekeeper_owner(supplier_return)
        try:
            supplier_return.acknowledge(
                acknowledged_by=str(request.data.get("acknowledged_by", "")).strip(),
                credit_note_number=str(request.data.get("credit_note_number", "")).strip(),
                replacement_expected_date=request.data.get("replacement_expected_date") or None,
            )
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        return Response(self.get_serializer(supplier_return).data)


class SupplierReturnItemViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = SupplierReturnItem.objects.select_related("supplier_return", "item", "unit")
    serializer_class = SupplierReturnItemSerializer
    filterset_fields = ("supplier_return", "item", "unit")
    search_fields = ("supplier_return__return_no", "item__name", "item__sku", "reason")
    ordering_fields = ("quantity", "base_quantity", "created_at")

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user
        employee = getattr(user, "employee_profile", None)
        if not user_has_role(user, "Cost Controller") or not employee or not employee.is_active or not employee.branch_id:
            return queryset.none()
        if employee.branch.hotel_id:
            return queryset.filter(supplier_return__store__branch__hotel_id=employee.branch.hotel_id)
        return queryset.filter(supplier_return__store__branch_id=employee.branch_id)

    def _require_draft_return(self, supplier_return):
        employee = SupplierReturnViewSet._require_storekeeper_owner(
            self, supplier_return
        )
        if supplier_return.status != SupplierReturnStatus.DRAFT or supplier_return.inventory_changes_applied:
            raise ValidationError("Posted supplier return items are locked.")
        return employee

    def perform_create(self, serializer):
        self._require_draft_return(serializer.validated_data["supplier_return"])
        super().perform_create(serializer)

    def perform_update(self, serializer):
        self._require_draft_return(serializer.instance.supplier_return)
        if ("supplier_return" in serializer.validated_data and
                serializer.validated_data["supplier_return"].pk != serializer.instance.supplier_return_id):
            raise ValidationError("Return lines cannot be moved between supplier returns.")
        super().perform_update(serializer)

    def perform_destroy(self, instance):
        self._require_draft_return(instance.supplier_return)
        instance.delete()



class ProcurementAttachmentViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = ProcurementAttachment.objects.select_related("created_by")
    serializer_class = ProcurementAttachmentSerializer
    filterset_fields = ("document_type", "document_id", "category")
    search_fields = ("original_name", "note")
    ordering_fields = ("created_at", "original_name")

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user
        if user_has_role(user, "Cost Controller") and not user_has_role(
            user, "System Administrator", "Procurement Manager"
        ):
            return queryset.filter(
                document_type=ProcurementAttachment.DOCUMENT_SUPPLIER_CATALOGUE
            )
        if user_has_role(user, *RECEIVING_ROLES) and not user_has_role(
            user, *COMMERCIAL_CONTROL_ROLES
        ):
            employee = getattr(user, "employee_profile", None)
            receipt_ids = GoodsReceiptNote.objects.filter(
                received_by=employee
            ).values_list("id", flat=True)
            inspection_ids = GoodsInspection.objects.filter(
                goods_receipt__received_by=employee
            ).values_list("id", flat=True)
            return queryset.filter(
                models.Q(
                    document_type=ProcurementAttachment.DOCUMENT_GRN,
                    document_id__in=receipt_ids,
                )
                | models.Q(
                    document_type=ProcurementAttachment.DOCUMENT_INSPECTION,
                    document_id__in=inspection_ids,
                )
            )
        return queryset

    def perform_create(self, serializer):
        user = self.request.user
        document_type = serializer.validated_data.get("document_type")
        document_id = serializer.validated_data.get("document_id")
        if user_has_role(user, "Cost Controller") and not user_has_role(
            user, "System Administrator", "Procurement Manager"
        ):
            from apps.inventory.models import SupplierItemPrice

            if (
                document_type != ProcurementAttachment.DOCUMENT_SUPPLIER_CATALOGUE
                or not SupplierItemPrice.objects.filter(pk=document_id).exists()
            ):
                raise PermissionDenied(
                    "The Cost Controller may attach quotations only to supplier price records."
                )
        elif user_has_role(user, *RECEIVING_ROLES) and not user_has_role(
            user, *COMMERCIAL_CONTROL_ROLES
        ):
            employee = getattr(user, "employee_profile", None)
            owns_document = (
                document_type == ProcurementAttachment.DOCUMENT_GRN
                and GoodsReceiptNote.objects.filter(pk=document_id, received_by=employee).exists()
            ) or (
                document_type == ProcurementAttachment.DOCUMENT_INSPECTION
                and GoodsInspection.objects.filter(
                    pk=document_id,
                    goods_receipt__received_by=employee,
                ).exists()
            )
            if not owns_document:
                raise PermissionDenied(
                    "Receiving Clerks may attach evidence only to their own GRNs and inspections."
                )
        super().perform_create(serializer)

    @action(detail=True, methods=["get"])
    def download(self, request, pk=None):
        attachment = self.get_object()
        if attachment.file_content is not None:
            content = bytes(attachment.file_content)
        elif attachment.file:
            try:
                attachment.file.open("rb")
                content = attachment.file.read()
            except (FileNotFoundError, OSError, ValueError):
                raise Http404("The attachment file is not available.")
            else:
                attachment.file.close()
        else:
            raise Http404("The attachment file is not available.")

        response = HttpResponse(
            content,
            content_type=attachment.content_type or "application/octet-stream",
        )
        response["Content-Disposition"] = content_disposition_header(
            False,
            attachment.original_name,
        )
        response["Content-Length"] = len(content)
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response


class ProcurementCommunicationViewSet(CreatedByModelMixin, ModelViewSet):
    queryset = ProcurementCommunication.objects.select_related("purchase_order", "supplier", "created_by")
    serializer_class = ProcurementCommunicationSerializer
    filterset_fields = ("purchase_order", "supplier", "channel", "direction", "status")
    search_fields = ("recipient", "subject", "error_message")
    ordering_fields = ("created_at", "sent_at", "status")
