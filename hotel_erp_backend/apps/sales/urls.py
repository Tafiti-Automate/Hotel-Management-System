from django.urls import path
from rest_framework.routers import DefaultRouter
from .retail_checkout import RetailBasketQuote,RetailTills,RetailTillClose,RetailCashCheckout,RetailReceiptLookup,RetailReceiptHistory

from apps.sales.views import SaleItemViewSet, SaleViewSet


router = DefaultRouter()
router.register("sales", SaleViewSet, basename="sale")
router.register("sale-items", SaleItemViewSet, basename="sale-item")

urlpatterns = [
    path('retail-checkout/quote/',RetailBasketQuote.as_view()),
    path('retail-checkout/tills/',RetailTills.as_view()),
    path('retail-checkout/tills/<uuid:till_id>/close/',RetailTillClose.as_view()),
    path('retail-checkout/cash/',RetailCashCheckout.as_view()),
    path('retail-checkout/tills/<uuid:till_id>/receipts/',RetailReceiptHistory.as_view()),
    path('retail-checkout/tills/<uuid:till_id>/receipts/<uuid:request_key>/',RetailReceiptLookup.as_view()),
] + router.urls
