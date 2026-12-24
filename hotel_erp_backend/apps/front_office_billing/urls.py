from django.urls import path
from .views import FolioWindows

urlpatterns = [path('hospitality-folio-windows/', FolioWindows.as_view())]
