from decimal import Decimal
from pathlib import Path

from django.core.exceptions import ValidationError as DjangoValidationError
from django.urls import reverse
from django.utils import timezone
from rest_framework import serializers

from core.constants.choices import GoodsReceiptStatus, POStatus, PRStatus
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
    SupplierReturnRequest,
    VendorQuotation,
    VendorQuotationItem,
)


COMMERCIAL_VISIBILITY_ROLES = {
    "Cost Controller",
    "Procurement Manager",
    "Financial Manager",
    "General Manager",
    "System Administrator",
}


def can_view_commercial_data(request):
    """Commercial values must not leak through an otherwise permitted API list."""
    if not request or not request.user or not request.user.is_authenticated:
        return False
    return request.user.is_superuser or request.user.groups.filter(
        name__in=COMMERCIAL_VISIBILITY_ROLES
    ).exists()


def has_role(request, *roles):
    return bool(
        request
        and request.user
        and request.user.is_authenticated
        and (request.user.is_superuser or request.user.groups.filter(name__in=roles).exists())
    )


def lpo_price_is_read_only_for_user(user):
    """Only Cost Controllers (and system administrators) may maintain prices."""
    # Serializers are also used internally without an HTTP request. API calls
    # are authenticated before reaching this point, so only enforce role policy
    # when an authenticated actor is present.
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return False
    role_names = {
        name.strip().lower()
        for name in user.groups.values_list("name", flat=True)
    }
    employee = getattr(user, "employee_profile", None)
    designation = str(getattr(employee, "designation", "") or "").strip().lower()
    return not bool(
        role_names.intersection({"cost controller", "system administrator"})
        or designation in {"cost controller", "system administrator"}
    )


def validate_configured_item_unit(item, unit):
    if not item or not unit:
        return
    try:
        item.conversion_factor_for_unit(unit)
    except DjangoValidationError as error:
        detail = getattr(error, "message_dict", None) or getattr(error, "messages", None) or str(error)
        raise serializers.ValidationError(detail)


class PurchaseRequisitionSerializer(serializers.ModelSerializer):
    estimated_total = serializers.DecimalField(max_digits=15, decimal_places=2, read_only=True)
    approval_steps = serializers.SerializerMethodField()
    selected_supplier = serializers.SerializerMethodField()
    source_store_requisition_no = serializers.CharField(source="source_store_requisition.requisition_no", read_only=True)

    class Meta:
        model = PurchaseRequisition
        fields = (
            "id",
            "requisition_number",
            "hotel",
            "branch",
            "request_type",
            "procurement_source",
            "source_store_requisition",
            "source_store_requisition_no",
            "requester",
            "department",
            "preferred_supplier",
            "selected_supplier",
            "status",
            "reason",
            "expected_date",
            "control_notes",
            "currency",
            "estimated_total",
            "approval_steps",
            "submitted_at",
            "approved_at",
            "rejected_at",
            "returned_at",
            "fulfilled_at",
            "cancelled_at",
            "closed_at",
            "created_at",
            "updated_at",
            "created_by",
        )
        read_only_fields = (
            "id", "requisition_number", "hotel", "source_store_requisition", "selected_supplier", "status",
            "expected_date",
            "submitted_at", "approved_at", "rejected_at", "returned_at",
            "fulfilled_at", "cancelled_at", "closed_at", "created_at",
            "updated_at", "created_by",
        )

    def get_selected_supplier(self, obj):
        supplier = obj.preferred_supplier or obj._selected_supplier()
        return str(supplier.pk) if supplier else None

    def get_approval_steps(self, obj):
        steps = list(obj.approval_workflow.all())
        completed_statuses = {"approved", "skipped"}
        return [
            {
                "stage": step.stage,
                "stage_name": step.stage_name or f"Stage {step.stage}",
                "approver_name": (
                    step.approver.user.get_full_name()
                    or step.approver.user.username
                ),
                "status": step.status,
                "comments": step.comments,
                "decided_at": step.decided_at,
                "is_actionable": (
                    step.status == "pending"
                    and all(
                        previous.status in completed_statuses
                        for previous in steps
                        if previous.stage < step.stage
                    )
                ),
            }
            for step in steps
        ]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not can_view_commercial_data(self.context.get("request")):
            # Department and Store users can follow their request, without ever
            # receiving supplier or costing data in the response payload.
            for field in ("preferred_supplier", "currency", "estimated_total"):
                data.pop(field, None)
        return data


    def validate(self, attrs):
        request_type = attrs.get(
            "request_type",
            getattr(self.instance, "request_type", None) or "department",
        )
        requester = attrs.get("requester", getattr(self.instance, "requester", None))
        department = attrs.get(
            "department",
            getattr(self.instance, "department", None),
        )
        branch = attrs.get("branch", getattr(self.instance, "branch", None))
        request = self.context.get("request")
        employee = (
            getattr(request.user, "employee_profile", None)
            if request and request.user.is_authenticated
            else None
        )


        procurement_source = attrs.get(
            "procurement_source",
            getattr(self.instance, "procurement_source", None) or "manual",
        )

        if (
            request
            and request.user.is_authenticated
            and self.instance is None
            and procurement_source not in ("store_shortage", "store_requisition")
        ):
            if not employee:
                raise serializers.ValidationError(
                    "Your account is not connected to an employee profile."
                )
            requester = employee
            department = employee.department
            branch = employee.branch
            attrs.update(
                {
                    "requester": requester,
                    "department": department,
                    "branch": branch,
                    "request_type": "department",
                    "procurement_source": procurement_source,
                }
            )
            request_type = "department"

        if procurement_source in ("store_shortage", "store_requisition") and self.instance is None:
            raise serializers.ValidationError(
                {"procurement_source": "Store Requisitions are generated by the Store Keeper from an HOD-approved Department request."}
            )

        if request_type == "department":
            if not requester:
                raise serializers.ValidationError(
                    {"requester": "Department requisitions require a requester."}
                )
            if not department:
                raise serializers.ValidationError(
                    {"department": "Department requisitions require a department."}
                )
            if requester.department_id != department.id:
                raise serializers.ValidationError(
                    {"requester": "The requester must belong to the selected department."}
                )
            if not branch:
                branch = requester.branch
                attrs["branch"] = branch
            if branch and requester.branch_id and branch.id != requester.branch_id:
                raise serializers.ValidationError(
                    {"branch": "The selected branch must match the requester's branch."}
                )
        elif not branch and employee:
            attrs["branch"] = employee.branch

        if self.instance and not self.instance.editable:
            immutable = {"request_type", "requester", "department", "branch"}
            attempted = immutable.intersection(attrs)
            if attempted:
                raise serializers.ValidationError(
                    "Requisition ownership cannot be changed after submission."
                )
        return attrs


class RequisitionItemSerializer(serializers.ModelSerializer):
    estimated_total = serializers.DecimalField(max_digits=15, decimal_places=2, read_only=True)
    requested_base_quantity = serializers.DecimalField(
        max_digits=14,
        decimal_places=4,
        read_only=True,
    )
    approved_base_quantity = serializers.DecimalField(
        max_digits=14,
        decimal_places=4,
        read_only=True,
    )
    ordered_quantity = serializers.DecimalField(
        max_digits=14,
        decimal_places=4,
        read_only=True,
    )
    received_quantity = serializers.DecimalField(
        max_digits=14,
        decimal_places=4,
        read_only=True,
    )
    remaining_order_quantity = serializers.DecimalField(
        max_digits=14,
        decimal_places=4,
        read_only=True,
    )

    class Meta:
        model = RequisitionItem
        fields = (
            "id",
            "requisition",
            "item",
            "description",
            "unit",
            "quantity",
            "approved_quantity",
            "estimated_unit_cost",
            "procurement_supplier",
            "procurement_supplier_price",
            "procurement_unit",
            "procurement_quantity",
            "procurement_unit_cost",
            "procurement_note",
            "procurement_allocated_at",
            "procurement_allocated_by",
            "destination_type",
            "destination_store",
            "destination_department",
            "destination_justification",
            "estimated_total",
            "requested_base_quantity",
            "approved_base_quantity",
            "ordered_quantity",
            "received_quantity",
            "remaining_order_quantity",
            "created_at",
            "updated_at",
            "created_by",
        )
        read_only_fields = (
            "id",
            "approved_quantity",
            "rejection_stage",
            "rejection_reason",
            "rejected_at",
            "rejected_by",
            "procurement_supplier",
            "procurement_supplier_price",
            "procurement_unit",
            "procurement_quantity",
            "procurement_unit_cost",
            "procurement_note",
            "procurement_allocated_at",
            "procurement_allocated_by",
            "estimated_total",
            "requested_base_quantity",
            "approved_base_quantity",
            "ordered_quantity",
            "received_quantity",
            "remaining_order_quantity",
            "created_at",
            "updated_at",
            "created_by",
        )

    def validate_requisition(self, requisition):
        if not requisition.editable:
            raise serializers.ValidationError(
                "Requisition items can only be changed while the requisition is draft, rejected, or returned."
            )
        return requisition

    def validate(self, attrs):
        requisition = attrs.get("requisition") or getattr(self.instance, "requisition", None)
        item = attrs.get("item") or getattr(self.instance, "item", None)
        request = self.context.get("request")
        if "estimated_unit_cost" in attrs and lpo_price_is_read_only_for_user(getattr(request, "user", None)):
            current_price = getattr(self.instance, "estimated_unit_cost", Decimal("0.00")) if self.instance else Decimal("0.00")
            if attrs["estimated_unit_cost"] != current_price:
                raise serializers.ValidationError({
                    "estimated_unit_cost": "Prices are controlled by the Cost Controller and are read-only for this role."
                })
        destination_type = attrs.get("destination_type", getattr(self.instance, "destination_type", RequisitionItem.DESTINATION_STORE))
        if destination_type == RequisitionItem.DESTINATION_WORKSPACE:
            attrs.setdefault("destination_department", attrs.get("destination_department") or (requisition.department if requisition else None))
            attrs["destination_store"] = None
        elif not attrs.get("destination_store") and not getattr(self.instance, "destination_store_id", None):
            from apps.inventory.models import StoreLocation

            store = StoreLocation.objects.filter(branch=getattr(requisition, "branch", None), is_active=True).order_by("-is_default", "name").first()
            if not store:
                raise serializers.ValidationError({"destination_store": "Choose the receiving store for this Article."})
            attrs["destination_store"] = store
            attrs["destination_department"] = None
        validate_configured_item_unit(
            item,
            attrs.get("unit", getattr(self.instance, "unit", None)),
        )
        if requisition and not requisition.editable:
            raise serializers.ValidationError(
                "Requisition items can only be changed while the requisition is draft, rejected, or returned."
            )
        duplicate = RequisitionItem.objects.filter(requisition=requisition, item=item)
        if self.instance:
            duplicate = duplicate.exclude(pk=self.instance.pk)
        if requisition and item and duplicate.exists():
            raise serializers.ValidationError(
                {"item": "This Article is already on the requisition. Edit the existing line instead."}
            )
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not can_view_commercial_data(self.context.get("request")):
            for field in (
                "estimated_unit_cost", "estimated_total", "procurement_supplier",
                "procurement_supplier_price", "procurement_unit", "procurement_quantity",
                "procurement_unit_cost", "procurement_note", "procurement_allocated_at",
                "procurement_allocated_by",
            ):
                data.pop(field, None)
        return data


class RequisitionHistorySerializer(serializers.ModelSerializer):
    performed_by_name = serializers.SerializerMethodField()

    class Meta:
        model = RequisitionHistory
        fields = (
            "id",
            "requisition",
            "action",
            "previous_status",
            "new_status",
            "performed_by",
            "performed_by_name",
            "comments",
            "metadata",
            "created_at",
        )
        read_only_fields = fields

    def get_performed_by_name(self, obj):
        if not obj.performed_by:
            return ""
        return obj.performed_by.get_full_name() or obj.performed_by.username


class VendorQuotationSerializer(serializers.ModelSerializer):
    subtotal = serializers.DecimalField(max_digits=15, decimal_places=2, read_only=True)
    class Meta:
        model = VendorQuotation
        fields = (
            "id",
            "requisition",
            "supplier",
            "subtotal",
            "total_amount",
            "tax_amount",
            "transport_cost",
            "discount_amount",
            "payment_terms",
            "delivery_date",
            "valid_until",
            "evaluation_score",
            "evaluation_notes",
            "created_at",
            "updated_at",
            "created_by",
        )
        read_only_fields = ("id", "subtotal", "total_amount", "created_at", "updated_at", "created_by")

    def validate_requisition(self, requisition):
        if requisition.status in (PRStatus.CANCELLED, PRStatus.REJECTED):
            raise serializers.ValidationError(
                "Quotations cannot be recorded for a cancelled or rejected requisition."
            )
        return requisition

    def update(self, instance, validated_data):
        instance = super().update(instance, validated_data)
        instance.update_total_amount()
        return instance

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not can_view_commercial_data(self.context.get("request")):
            for field in (
                "supplier", "subtotal", "total_amount", "tax_amount",
                "transport_cost", "discount_amount", "payment_terms",
                "evaluation_score", "evaluation_notes",
            ):
                data.pop(field, None)
        return data


class PurchaseOrderSerializer(serializers.ModelSerializer):
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    approval_steps = serializers.SerializerMethodField()
    supplier_email = serializers.EmailField(source="supplier.email", read_only=True)
    delivery_due_date = serializers.DateField(read_only=True)
    next_print_classification = serializers.CharField(read_only=True)
    print_count = serializers.SerializerMethodField()
    original_printed_at = serializers.SerializerMethodField()
    vat_total = serializers.DecimalField(max_digits=17, decimal_places=2, read_only=True)
    gross_total = serializers.DecimalField(max_digits=17, decimal_places=2, read_only=True)

    class Meta:
        model = PurchaseOrder
        fields = (
            "id",
            "requisition",
            "source_requisitions",
            "supplier",
            "supplier_name",
            "ordered_by",
            "store",
            "po_number",
            "lpo_number",
            "supplier_email",
            "status",
            "revision",
            "submitted_for_approval_at",
            "approved_at",
            "approved_by",
            "rejected_at",
            "expected_date",
            "valid_until",
            "lead_time_days",
            "delivery_due_date",
            "sent_at",
            "sent_by",
            "sent_to_email",
            "email_status",
            "last_email_error",
            "supplier_acknowledged_at",
            "supplier_acknowledged_by",
            "note",
            "total_amount",
            "vat_total",
            "gross_total",
            "approval_steps",
            "next_print_classification",
            "print_count",
            "original_printed_at",
            "created_at",
            "updated_at",
            "created_by",
        )
        read_only_fields = (
            "id",
            "source_requisitions",
            "status",
            "revision",
            "submitted_for_approval_at",
            "approved_at",
            "approved_by",
            "rejected_at",
            "expected_date",
            "valid_until",
            "sent_at",
            "sent_by",
            "sent_to_email",
            "po_number",
            "lpo_number",
            "supplier_email",
            "email_status",
            "last_email_error",
            "supplier_acknowledged_at",
            "supplier_acknowledged_by",
            "total_amount",
            "vat_total",
            "gross_total",
            "approval_steps",
            "created_at",
            "updated_at",
            "created_by",
        )

    def get_approval_steps(self, order):
        return [
            {
                "id": str(step.id),
                "stage": step.stage,
                "stage_name": step.stage_name,
                "approver": str(step.approver_id or ""),
                "approver_role": str(step.approver_role_id or ""),
                "approver_name": (
                    (step.decided_by.get_full_name() or step.decided_by.username)
                    if step.decided_by_id
                    else (
                        step.approver.user.get_full_name() or step.approver.user.username
                        if step.approver_id
                        else (step.approver_role.name if step.approver_role_id else "Unassigned")
                    )
                ),
                "status": step.status,
                "comments": step.comments,
                "decided_at": step.decided_at,
            }
            for step in order.approval_workflow.select_related("approver__user", "approver_role", "decided_by").all()
        ]

    def get_print_count(self, order):
        return order.print_records.count()

    def get_original_printed_at(self, order):
        original = order.print_records.filter(classification="original").first()
        return original.created_at if original else None

    def validate_requisition(self, requisition):
        if requisition.status not in (PRStatus.APPROVED, PRStatus.PARTIALLY_ORDERED):
            raise serializers.ValidationError(
                "Purchase order can only be created from an approved requisition."
            )
        return requisition

    def validate(self, attrs):
        valid_until = attrs.get(
            "valid_until",
            getattr(self.instance, "valid_until", None),
        )
        if valid_until and valid_until < timezone.localdate():
            raise serializers.ValidationError(
                {"valid_until": "The LPO validity date cannot be in the past."}
            )
        if self.instance and not self.instance.editable:
            protected = {
                "requisition",
                "supplier",
                "ordered_by",
                "store",
                "po_number",
                "expected_date",
                "valid_until",
            }
            if protected.intersection(attrs):
                raise serializers.ValidationError(
                    "Commercial LPO fields cannot change while approval, issue, or receipt is in progress. "
                    "Reject the LPO back to Procurement before revising it."
                )
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        if not can_view_commercial_data(request):
            # Loading-bay users must not see the commercial order value.
            data.pop("total_amount", None)
            if has_role(request, "Store Keeper"):
                for field in (
                    "supplier", "supplier_email", "sent_to_email", "lead_time_days", "delivery_due_date"
                ):
                    data.pop(field, None)
        return data


class PurchaseOrderItemSerializer(serializers.ModelSerializer):
    item_name = serializers.CharField(source="item.name", read_only=True)
    item_sku = serializers.CharField(source="item.sku", read_only=True)
    unit_name = serializers.CharField(source="unit.name", read_only=True, default=None)
    line_total = serializers.DecimalField(
        max_digits=15,
        decimal_places=2,
        read_only=True,
    )
    approved_quantity = serializers.DecimalField(max_digits=14, decimal_places=4, read_only=True)
    approved_base_quantity = serializers.DecimalField(max_digits=14, decimal_places=4, read_only=True)
    vat_rate_snapshot = serializers.DecimalField(max_digits=6, decimal_places=4, read_only=True)
    vat_amount = serializers.DecimalField(max_digits=17, decimal_places=2, read_only=True)
    gross_line_total = serializers.DecimalField(max_digits=17, decimal_places=2, read_only=True)
    previously_received_quantity = serializers.SerializerMethodField()
    outstanding_quantity = serializers.SerializerMethodField()

    class Meta:
        model = PurchaseOrderItem
        fields = "__all__"
        read_only_fields = (
            "item_name", "item_sku", "unit_name",
            "id",
            "base_quantity",
            "line_total",
            "vat_rate_snapshot", "vat_amount", "gross_line_total",
            "created_at",
            "updated_at",
            "created_by",
            "requisition_item",
            "destination_type",
            "destination_store",
            "destination_department",
            "destination_justification",
            "procurement_quantity",
            "procurement_base_quantity",
            "purchasing_approved_quantity",
            "purchasing_approved_base_quantity",
            "purchasing_reduction_reason",
            "finance_approved_quantity",
            "finance_approved_base_quantity",
            "finance_reduction_reason",
            "management_approved_quantity",
            "management_approved_base_quantity",
            "management_reduction_reason",
            "approved_quantity",
            "approved_base_quantity",
        )

    def get_previously_received_quantity(self, instance):
        received = sum(
            (
                receipt_item.committed_purchase_quantity
                for receipt_item in instance.receipt_items.filter(
                    goods_receipt__status__in=(
                        GoodsReceiptStatus.RECEIVED,
                        GoodsReceiptStatus.INSPECTED,
                        GoodsReceiptStatus.POSTED,
                    )
                )
            ),
            Decimal("0.00"),
        )
        return f"{received:.4f}"

    def get_outstanding_quantity(self, instance):
        approved = instance.approved_quantity or Decimal("0.00")
        received = Decimal(self.get_previously_received_quantity(instance))
        return f"{max(approved - received, Decimal('0.00')):.4f}"

    def validate(self, attrs):
        order = attrs.get("purchase_order") or getattr(self.instance, "purchase_order", None)
        item = attrs.get("item") or getattr(self.instance, "item", None)
        request = self.context.get("request")
        if "unit_cost" in attrs and lpo_price_is_read_only_for_user(
            getattr(request, "user", None)
        ):
            current_price = getattr(self.instance, "unit_cost", None)
            if self.instance is None or attrs["unit_cost"] != current_price:
                raise serializers.ValidationError(
                    {"unit_cost": "LPO prices are read-only. Only the Cost Controller can maintain supplier prices."}
                )
        validate_configured_item_unit(
            item,
            attrs.get("unit", getattr(self.instance, "unit", None)),
        )
        if order and not order.editable:
            raise serializers.ValidationError(
                "LPO lines can only be changed while the LPO is draft or rejected."
            )
        if order and item and not order.requisition.items.filter(item=item).exists():
            raise serializers.ValidationError(
                {"item": "This Article is not on the source requisition."}
            )
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        if not can_view_commercial_data(request):
            for field in (
                "unit_cost", "line_total", "procurement_quantity",
                "procurement_base_quantity", "finance_approved_quantity",
                "finance_approved_base_quantity", "finance_reduction_reason",
            ):
                data.pop(field, None)
        if has_role(request, "Receiving Clerk") and not can_view_commercial_data(request):
            # A blind receiver can identify which PO lines remain open, but may
            # not fetch the ordered, approved or still-outstanding numbers.
            data["has_outstanding"] = (
                (instance.approved_quantity or Decimal("0.00"))
                > Decimal(self.get_previously_received_quantity(instance))
            )
            for field in (
                "quantity", "base_quantity", "approved_quantity", "approved_base_quantity",
                "previously_received_quantity", "outstanding_quantity",
                "purchasing_approved_quantity", "purchasing_approved_base_quantity",
                "management_approved_quantity", "management_approved_base_quantity",
                "finance_approved_quantity", "finance_approved_base_quantity",
                "procurement_base_quantity", "procurement_quantity",
                "unit_cost", "line_total",
            ):
                data.pop(field, None)
        return data


class GoodsReceiptNoteSerializer(serializers.ModelSerializer):
    lpo_number = serializers.CharField(source="purchase_order.lpo_number", read_only=True)
    lpo_date = serializers.DateTimeField(source="purchase_order.sent_at", read_only=True)
    supplier_name = serializers.CharField(source="purchase_order.supplier.name", read_only=True)
    supplier_address = serializers.CharField(source="purchase_order.supplier.address", read_only=True)
    supplier_phone = serializers.CharField(source="purchase_order.supplier.phone", read_only=True)
    supplier_email = serializers.EmailField(source="purchase_order.supplier.email", read_only=True)
    supplier_tin = serializers.CharField(source="purchase_order.supplier.tin_number", read_only=True)
    branch_id = serializers.UUIDField(source="purchase_order.requisition.branch_id", read_only=True)
    branch_name = serializers.CharField(source="purchase_order.requisition.branch.name", read_only=True)
    receiving_store_name = serializers.CharField(source="purchase_order.store.name", read_only=True, allow_null=True)
    requesting_department_name = serializers.CharField(source="purchase_order.requisition.department.name", read_only=True, allow_null=True)
    received_by_name = serializers.SerializerMethodField()

    def get_received_by_name(self, instance):
        user = instance.received_by.user
        return user.get_full_name() or user.username

    class Meta:
        model = GoodsReceiptNote
        fields = (
            "id",
            "grn_number",
            "purchase_order",
            "lpo_number",
            "lpo_date",
            "supplier_name",
            "supplier_address",
            "supplier_phone",
            "supplier_email",
            "supplier_tin",
            "branch_id",
            "branch_name",
            "receiving_store_name",
            "requesting_department_name",
            "received_by",
            "received_by_name",
            "received_date",
            "status",
            "delivery_note_no",
            "supplier_invoice_no",
            "note",
            "blind_count_locked_at",
            "posted_at",
            "posted_by",
            "created_at",
            "updated_at",
            "created_by",
        )
        read_only_fields = (
            "id", "grn_number", "received_by", "status", "posted_at", "posted_by",
            "received_date", "blind_count_locked_at",
            "created_at", "updated_at", "created_by",
        )

    def validate_purchase_order(self, purchase_order):
        if purchase_order.status not in (POStatus.ISSUED, POStatus.PARTIALLY_RECEIVED):
            raise serializers.ValidationError(
                "Goods can only be received against a sent purchase order."
            )
        return purchase_order

    def validate(self, attrs):
        if self.instance and (
            self.instance.blind_count_locked_at or self.instance.status != "draft"
        ) and attrs:
            raise serializers.ValidationError(
                "The saved blind count and GRN header are immutable. "
                "Add a separately audited variance explanation instead."
            )
        purchase_order = attrs.get(
            "purchase_order",
            getattr(self.instance, "purchase_order", None),
        )
        if purchase_order:
            candidate = GoodsReceiptNote(
                purchase_order=purchase_order,
                status=attrs.get("status", getattr(self.instance, "status", "draft")),
                delivery_note_no=attrs.get(
                    "delivery_note_no",
                    getattr(self.instance, "delivery_note_no", ""),
                ),
                supplier_invoice_no=attrs.get(
                    "supplier_invoice_no",
                    getattr(self.instance, "supplier_invoice_no", ""),
                ),
            )
            if self.instance:
                candidate.pk = self.instance.pk
            try:
                candidate.clean()
            except DjangoValidationError as error:
                detail = getattr(error, "message_dict", None) or {
                    "non_field_errors": getattr(error, "messages", [str(error)])
                }
                raise serializers.ValidationError(detail) from error
        return attrs


class GoodsReceiptItemSerializer(serializers.ModelSerializer):
    receiving_store_name = serializers.CharField(source="store.name", read_only=True, allow_null=True)
    receiving_department_name = serializers.CharField(source="direct_issue_department.name", read_only=True, allow_null=True)
    item_name = serializers.CharField(source="item.name", read_only=True)
    item_sku = serializers.CharField(source="item.sku", read_only=True)
    unit_name = serializers.CharField(source="purchase_order_item.unit.name", read_only=True)
    unit_abbreviation = serializers.CharField(source="purchase_order_item.unit.abbreviation", read_only=True)
    ordered_quantity = serializers.DecimalField(
        source="purchase_order_item.approved_quantity",
        max_digits=14,
        decimal_places=4,
        read_only=True,
    )
    accepted_quantity = serializers.SerializerMethodField()
    rejected_quantity = serializers.SerializerMethodField()

    class Meta:
        model = GoodsReceiptItem
        fields = "__all__"
        read_only_fields = (
            "id",
            "item",
            "base_quantity",
            "inventory_changes_applied",
            "created_at",
            "updated_at",
            "created_by",
            "store",
            "direct_issue_department",
            "unit_cost",
        )

    def _inspection_quantity(self, instance, field):
        inspection_item = instance.inspection_items.first()
        if not inspection_item:
            value = instance.base_quantity if field == "quantity_accepted" else Decimal("0.00")
        else:
            value = getattr(inspection_item, field)
        factor = instance.purchase_order_item.conversion_factor
        if factor <= Decimal("0.00"):
            return "0.0000"
        return f"{value / factor:.4f}"

    def get_accepted_quantity(self, instance):
        return self._inspection_quantity(instance, "quantity_accepted")

    def get_rejected_quantity(self, instance):
        return self._inspection_quantity(instance, "quantity_rejected")

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        if has_role(request, "Receiving Clerk") and not can_view_commercial_data(request):
            # Keep the initial physical count blind. Once the count is locked,
            # the approved LPO price may be printed on the immutable GRN.
            if not instance.goods_receipt.blind_count_locked_at:
                data.pop("ordered_quantity", None)
                data.pop("unit_cost", None)
            else:
                data["unit_cost"] = str(instance.purchase_order_item.unit_cost)
                data["vat_rate"] = str(instance.purchase_order_item.applied_vat_rate)
                data["ordered_quantity"] = str(instance.purchase_order_item.approved_quantity)
        return data

    def validate(self, attrs):
        receipt = attrs.get("goods_receipt") or getattr(self.instance, "goods_receipt", None)
        order_line = attrs.get("purchase_order_item") or getattr(self.instance, "purchase_order_item", None)
        if self.instance and self.instance.inventory_changes_applied:
            raise serializers.ValidationError("Posted GRN lines cannot be changed.")
        if receipt and (receipt.blind_count_locked_at or receipt.status in ("received", "inspected", "posted", "cancelled")):
            raise serializers.ValidationError("Saved blind count lines cannot be changed.")
        if receipt and order_line and order_line.purchase_order_id != receipt.purchase_order_id:
            raise serializers.ValidationError(
                {"purchase_order_item": "This LPO line does not belong to the selected goods receipt."}
            )
        expiry_date = attrs.get("expiry_date", getattr(self.instance, "expiry_date", None))
        batch_number = str(
            attrs.get("batch_number", getattr(self.instance, "batch_number", "")) or ""
        ).strip()
        delivery_temperature = attrs.get(
            "delivery_temperature",
            getattr(self.instance, "delivery_temperature", None),
        )
        if order_line and order_line.item.expiry_tracking and not expiry_date:
            raise serializers.ValidationError(
                {"expiry_date": "Enter the expiry date for this expiry-tracked Article."}
            )
        if order_line and order_line.item.batch_tracking and not batch_number:
            raise serializers.ValidationError(
                {"batch_number": "Enter the supplier batch or lot number for this tracked Article."}
            )
        if order_line and order_line.item.requires_delivery_temperature and delivery_temperature is None:
            raise serializers.ValidationError(
                {"delivery_temperature": "Record the observed HACCP delivery temperature for this Article."}
            )
        if receipt and expiry_date and expiry_date < receipt.received_date:
            raise serializers.ValidationError(
                {"expiry_date": "Expiry date cannot be earlier than the received date."}
            )
        quantity = attrs.get("quantity_received")
        if receipt and order_line and quantity is not None:
            existing = GoodsReceiptItem.objects.filter(
                goods_receipt__purchase_order=receipt.purchase_order,
                purchase_order_item=order_line,
            )
            if self.instance:
                existing = existing.exclude(pk=self.instance.pk)
            already_received = sum(
                (line.committed_purchase_quantity for line in existing),
                Decimal("0.00"),
            )
            if already_received + quantity > order_line.approved_quantity:
                raise serializers.ValidationError(
                    {"quantity_received": "Delivered quantity exceeds the remaining quantity on the LPO line."}
                )
        return attrs

class VendorQuotationItemSerializer(serializers.ModelSerializer):
    line_total = serializers.DecimalField(max_digits=15, decimal_places=2, read_only=True)
    unit_price = serializers.DecimalField(max_digits=15, decimal_places=2, required=False)

    class Meta:
        model = VendorQuotationItem
        fields = "__all__"
        read_only_fields = ("id", "item", "selected", "selection_reason", "line_total", "created_at", "updated_at", "created_by")

    def validate(self, attrs):
        quotation = attrs.get("quotation") or getattr(self.instance, "quotation", None)
        requisition_item = attrs.get("requisition_item") or getattr(self.instance, "requisition_item", None)
        if self.instance is None and quotation and requisition_item and not attrs.get("unit_price"):
            from apps.inventory.models import SupplierItemPrice
            from django.utils import timezone

            catalogue_price = SupplierItemPrice.objects.filter(
                supplier=quotation.supplier,
                item=requisition_item.item,
                is_active=True,
                effective_from__lte=timezone.localdate(),
            ).select_related("unit").first()
            if catalogue_price:
                attrs["unit_price"] = catalogue_price.unit_price
                attrs.setdefault("unit", catalogue_price.unit)
            else:
                raise serializers.ValidationError(
                    {"unit_price": "Enter a price or add an active supplier catalogue price for this Article."}
                )
        validate_configured_item_unit(
            requisition_item.item if requisition_item else None,
            attrs.get("unit", getattr(self.instance, "unit", None)),
        )
        if self.instance and self.instance.selected:
            raise serializers.ValidationError(
                "A selected winning quotation line cannot be changed. Reopen the evaluation first."
            )
        if quotation and requisition_item and requisition_item.requisition_id != quotation.requisition_id:
            raise serializers.ValidationError(
                {"requisition_item": "This line does not belong to the quotation's requisition."}
            )
        duplicate = VendorQuotationItem.objects.filter(
            quotation=quotation,
            requisition_item=requisition_item,
        )
        if self.instance:
            duplicate = duplicate.exclude(pk=self.instance.pk)
        if quotation and requisition_item and duplicate.exists():
            raise serializers.ValidationError(
                {"requisition_item": "This Article is already quoted by this supplier. Edit the existing line instead."}
            )
        return attrs


class GoodsInspectionItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = GoodsInspectionItem
        fields = "__all__"
        read_only_fields = ("id", "item", "created_at", "updated_at", "created_by")

    def validate(self, attrs):
        inspection = attrs.get("inspection") or getattr(self.instance, "inspection", None)
        receipt_item = attrs.get("goods_receipt_item") or getattr(self.instance, "goods_receipt_item", None)
        if inspection and (inspection.goods_receipt.blind_count_locked_at or inspection.goods_receipt.status in ("received", "posted", "cancelled")):
            raise serializers.ValidationError(
                "Inspection decisions cannot change after GRN posting or cancellation."
            )
        if self.instance and (
            (attrs.get("inspection") and attrs["inspection"].pk != self.instance.inspection_id)
            or (
                attrs.get("goods_receipt_item")
                and attrs["goods_receipt_item"].pk != self.instance.goods_receipt_item_id
            )
        ):
            raise serializers.ValidationError(
                "An inspection decision cannot be transferred to another inspection or GRN line."
            )
        if inspection and receipt_item and receipt_item.goods_receipt_id != inspection.goods_receipt_id:
            raise serializers.ValidationError(
                {"goods_receipt_item": "This line does not belong to the inspected goods receipt."}
            )
        return attrs


class GoodsInspectionSerializer(serializers.ModelSerializer):
    class Meta:
        model = GoodsInspection
        fields = "__all__"
        read_only_fields = (
            "id", "inspected_by", "status", "created_at", "updated_at", "created_by",
        )

    def validate(self, attrs):
        receipt = attrs.get("goods_receipt") or getattr(self.instance, "goods_receipt", None)
        if receipt and (receipt.blind_count_locked_at or receipt.status in ("received", "posted", "cancelled")):
            raise serializers.ValidationError(
                "A posted or cancelled GRN cannot be inspected or changed."
            )
        return attrs


class SupplierReturnItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = SupplierReturnItem
        fields = "__all__"
        read_only_fields = ("id", "base_quantity", "created_at", "updated_at", "created_by")

    def validate(self, attrs):
        supplier_return = attrs.get("supplier_return") or getattr(self.instance, "supplier_return", None)
        item = attrs.get("item") or getattr(self.instance, "item", None)
        validate_configured_item_unit(
            item,
            attrs.get("unit", getattr(self.instance, "unit", None)),
        )
        if supplier_return and item and not supplier_return.goods_receipt.items.filter(
            item=item, store_id=supplier_return.store_id, inventory_changes_applied=True,
            inspection_items__quantity_accepted__gt=0,
        ).exists():
            raise serializers.ValidationError(
                {"item": "Only accepted, posted Articles received into this return's source store can be returned."}
            )
        return attrs


class SupplierReturnSerializer(serializers.ModelSerializer):
    class Meta:
        model = SupplierReturn
        fields = "__all__"
        read_only_fields = (
            "id",
            "return_no",
            "returned_by",
            "dispatched_by",
            "dispatched_at",
            "supplier_acknowledged_at",
            "supplier_acknowledged_by",
            "credit_note_number",
            "replacement_expected_date",
            "replacement_received_at",
            "replacement_notes",
            "status",
            "inventory_changes_applied",
            "created_at",
            "updated_at",
            "created_by",
        )

    def validate(self, attrs):
        supplier = attrs.get("supplier") or getattr(self.instance, "supplier", None)
        receipt = attrs.get("goods_receipt") or getattr(self.instance, "goods_receipt", None)
        if supplier and receipt and receipt.purchase_order.supplier_id != supplier.id:
            raise serializers.ValidationError(
                {"supplier": "The supplier must match the supplier on the goods receipt's LPO."}
            )
        return attrs



class SupplierReturnRequestSerializer(serializers.ModelSerializer):
    grn_number = serializers.CharField(source="goods_receipt.grn_number", read_only=True)
    article_name = serializers.CharField(source="goods_receipt_item.item.name", read_only=True)
    store_name = serializers.CharField(source="store.name", read_only=True)
    supplier_name = serializers.CharField(source="goods_receipt.purchase_order.supplier.name", read_only=True)
    reporter_name = serializers.CharField(source="reported_by.user.username", read_only=True)

    class Meta:
        model = SupplierReturnRequest
        fields = "__all__"
        read_only_fields = (
            "id", "status", "reported_by", "review_note", "reviewed_by", "reviewed_at",
            "dispatched_by", "dispatched_at", "supplier_return",
            "supplier_acknowledged_at", "supplier_acknowledged_by", "credit_note_number",
            "created_at", "updated_at", "created_by",
        )

    def validate(self, attrs):
        if not str(attrs.get("reason") or "").strip():
            raise serializers.ValidationError({"reason": "Provide the reason for returning the goods."})
        receipt = attrs.get("goods_receipt")
        receipt_item = attrs.get("goods_receipt_item")
        if receipt and receipt_item and receipt_item.goods_receipt_id != receipt.pk:
            raise serializers.ValidationError({"goods_receipt_item": "Article is not on this GRN."})
        return attrs


class ProcurementAttachmentSerializer(serializers.ModelSerializer):
    MAX_FILE_SIZE = 4 * 1024 * 1024
    ALLOWED_EXTENSIONS = {
        ".pdf",
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
        ".doc",
        ".docx",
    }

    file = serializers.FileField(write_only=True)
    download_url = serializers.SerializerMethodField()
    uploaded_by = serializers.CharField(source="created_by.get_full_name", read_only=True)

    class Meta:
        model = ProcurementAttachment
        fields = (
            "id",
            "document_type",
            "document_id",
            "category",
            "file",
            "download_url",
            "original_name",
            "content_type",
            "file_size",
            "note",
            "uploaded_by",
            "created_at",
            "updated_at",
            "created_by",
        )
        read_only_fields = (
            "id",
            "download_url",
            "original_name",
            "content_type",
            "file_size",
            "uploaded_by",
            "created_at",
            "updated_at",
            "created_by",
        )

    def validate_file(self, uploaded_file):
        extension = Path(uploaded_file.name).suffix.lower()
        if extension not in self.ALLOWED_EXTENSIONS:
            raise serializers.ValidationError(
                "Use a PDF, Word document, PNG, JPEG or WebP file."
            )
        if uploaded_file.size <= 0:
            raise serializers.ValidationError("The selected file is empty.")
        if uploaded_file.size > self.MAX_FILE_SIZE:
            raise serializers.ValidationError("The maximum attachment size is 4 MB.")
        return uploaded_file

    def create(self, validated_data):
        uploaded_file = validated_data.pop("file")
        validated_data["original_name"] = Path(uploaded_file.name).name[:255]
        validated_data["content_type"] = (
            str(getattr(uploaded_file, "content_type", ""))[:150]
            or "application/octet-stream"
        )
        validated_data["file_size"] = uploaded_file.size
        validated_data["file_content"] = b"".join(uploaded_file.chunks())
        return super().create(validated_data)

    def get_download_url(self, attachment):
        request = self.context.get("request")
        path = reverse(
            "procurement-attachment-download",
            kwargs={"pk": attachment.pk},
        )
        return request.build_absolute_uri(path) if request else path


class ProcurementCommunicationSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProcurementCommunication
        fields = "__all__"
        read_only_fields = (
            "id", "created_at", "updated_at", "created_by",
        )
