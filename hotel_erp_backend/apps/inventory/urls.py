from django.urls import path
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.routers import DefaultRouter

from apps.inventory.cost_control_api import cost_control_approve
from apps.inventory.retail_import import RetailImport
from apps.inventory.retail_labels import RetailInternalBarcodes, RetailLabelPreview
from apps.inventory.retail_catalogue import RetailCatalogue, RetailPriceRevisions, RetailArticleOptions, RetailBarcodeAliases, RetailProductPhoto
from apps.inventory.month_end_api import month_end_cycles, month_end_action, month_end_reconciliation
from apps.inventory.department_request_v2 import (
    StoreRequisitionItemViewSet,
    StoreRequisitionViewSet,
)
from apps.inventory.serializers import StoreLocationSerializer
from apps.inventory.transaction_controls import (
    InventoryBalanceViewSet,
    StoreLocationViewSet,
    operational_stores_for_user,
)
from apps.inventory.views import (
    CategoryViewSet,
    DepartmentConsumptionViewSet,
    InventoryBatchViewSet,
    ReorderRuleViewSet,
    ItemViewSet,
    ItemUnitPriceViewSet,
    StockAdjustmentItemViewSet,
    StockAdjustmentViewSet,
    StockCountItemViewSet,
    StockCountViewSet,
    StockIssueItemViewSet,
    StockIssueViewSet,
    StockLedgerViewSet,
    StockTransferItemViewSet,
    StockTransferViewSet,
    StoreKeeperAssignmentViewSet,
    StoreReturnItemViewSet,
    StoreReturnViewSet,
    SupplierItemPriceViewSet,
    SupplierPriceQuoteProposalViewSet,
    UnitOfMeasureViewSet,
)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def store_requisition_store_options(request):
    """Backward-compatible store picker for cached and current ERP clients."""
    stores = operational_stores_for_user(request.user).order_by("name")
    return Response(StoreLocationSerializer(stores, many=True).data)


router = DefaultRouter()
router.register("categories", CategoryViewSet, basename="category")
router.register("units", UnitOfMeasureViewSet, basename="unit")
router.register("items", ItemViewSet, basename="item")
router.register("item-unit-prices", ItemUnitPriceViewSet, basename="item-unit-price")
router.register("stores", StoreLocationViewSet, basename="store")
router.register("store-keeper-assignments", StoreKeeperAssignmentViewSet, basename="store-keeper-assignment")
router.register("inventory-balances", InventoryBalanceViewSet, basename="inventory-balance")
router.register("supplier-item-prices", SupplierItemPriceViewSet, basename="supplier-item-price")
router.register("supplier-price-quotes", SupplierPriceQuoteProposalViewSet, basename="supplier-price-quote")
router.register("reorder-rules", ReorderRuleViewSet, basename="reorder-rule")
router.register("stock-ledger", StockLedgerViewSet, basename="stock-ledger")
router.register("inventory-batches", InventoryBatchViewSet, basename="inventory-batch")
router.register("stock-transfers", StockTransferViewSet, basename="stock-transfer")
router.register("stock-transfer-items", StockTransferItemViewSet, basename="stock-transfer-item")
router.register("stock-adjustments", StockAdjustmentViewSet, basename="stock-adjustment")
router.register("stock-adjustment-items", StockAdjustmentItemViewSet, basename="stock-adjustment-item")

router.register("store-requisitions", StoreRequisitionViewSet, basename="store-requisition")
router.register("store-requisition-items", StoreRequisitionItemViewSet, basename="store-requisition-item")
router.register("stock-issues", StockIssueViewSet, basename="stock-issue")
router.register("stock-issue-items", StockIssueItemViewSet, basename="stock-issue-item")
router.register("department-consumption", DepartmentConsumptionViewSet, basename="department-consumption")
router.register("store-returns", StoreReturnViewSet, basename="store-return")
router.register("store-return-items", StoreReturnItemViewSet, basename="store-return-item")
router.register("stock-counts", StockCountViewSet, basename="stock-count")
router.register("stock-count-items", StockCountItemViewSet, basename="stock-count-item")

urlpatterns = [
    path('retail-catalogue/import/',RetailImport.as_view()),
    path('retail-catalogue/internal-barcodes/',RetailInternalBarcodes.as_view()),
    path('retail-catalogue/labels/preview/',RetailLabelPreview.as_view()),
    path('retail-catalogue/', RetailCatalogue.as_view()),
    path('retail-catalogue/articles/', RetailArticleOptions.as_view()),
    path('retail-catalogue/<uuid:offer_id>/prices/', RetailPriceRevisions.as_view()),
    path('retail-catalogue/<uuid:offer_id>/barcodes/', RetailBarcodeAliases.as_view()),
    path('retail-catalogue/<uuid:offer_id>/photo/', RetailProductPhoto.as_view()),
    path("month-end-cycles/", month_end_cycles, name="month-end-cycles"),
    path("month-end-cycles/<int:pk>/reconciliation/", month_end_reconciliation, name="month-end-reconciliation"),
    path("month-end-cycles/<int:pk>/<str:operation>/", month_end_action, name="month-end-action"),
    # Keep this explicit route before the router so Cost Control approval uses
    # the hardened production endpoint while preserving the public API URL.
    path(
        "store-requisitions/<str:pk>/cost-control-approve/",
        cost_control_approve,
        name="store-requisition-cost-control-approve",
    ),
    path(
        "store-requisitions/store-options/",
        store_requisition_store_options,
        name="store-requisition-store-options",
    ),
] + router.urls
