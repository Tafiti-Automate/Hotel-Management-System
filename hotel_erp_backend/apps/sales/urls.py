from django.urls import path
from rest_framework.routers import DefaultRouter
from .retail_checkout import RetailBasketQuote,RetailTills,RetailTillClose,RetailCashCheckout,RetailReceiptLookup,RetailReceiptHistory

from .retail_returns import RetailReturns,RetailReturnDecision,RetailReturnPayout
from .retail_stock_recovery import Inspection,InspectionDecision,Restore
from .retail_performance import RetailPerformance
from .retail_till_control import RetailTillControl,RetailTillSupervisorClose,RetailTillVarianceReview
from apps.sales.views import SaleItemViewSet, SaleViewSet


router = DefaultRouter()
router.register("sales", SaleViewSet, basename="sale")
router.register("sale-items", SaleItemViewSet, basename="sale-item")

urlpatterns = [
    path('retail-performance/',RetailPerformance.as_view()),
    path('retail-till-control/',RetailTillControl.as_view()),
    path('retail-till-control/<uuid:till_id>/supervisor-close/',RetailTillSupervisorClose.as_view()),
    path('retail-till-control/<uuid:till_id>/variance-review/',RetailTillVarianceReview.as_view()),
    path('retail-returns/<uuid:return_id>/inspection/',Inspection.as_view()),
    path('retail-returns/<uuid:return_id>/inspection-decision/',InspectionDecision.as_view()),
    path('retail-returns/<uuid:return_id>/restore/',Restore.as_view()),
    path('retail-returns/',RetailReturns.as_view()),
    path('retail-returns/<uuid:return_id>/decision/',RetailReturnDecision.as_view()),
    path('retail-returns/<uuid:return_id>/payout/',RetailReturnPayout.as_view()),
    path('retail-checkout/quote/',RetailBasketQuote.as_view()),
    path('retail-checkout/tills/',RetailTills.as_view()),
    path('retail-checkout/tills/<uuid:till_id>/close/',RetailTillClose.as_view()),
    path('retail-checkout/cash/',RetailCashCheckout.as_view()),
    path('retail-checkout/tills/<uuid:till_id>/receipts/',RetailReceiptHistory.as_view()),
    path('retail-checkout/tills/<uuid:till_id>/receipts/<uuid:request_key>/',RetailReceiptLookup.as_view()),
] + router.urls
