from django.contrib import admin
from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path
from django.views.generic import RedirectView

from core.views import health_check, readiness_check


admin.site.site_header = "Tafiti AXIS"
admin.site.site_title = "Tafiti AXIS Admin"
admin.site.index_title = "Operations Dashboard"

api_patterns = [
    path("", include("apps.accounts.urls")),
    path("", include("apps.organization.urls")),
    path("", include("apps.departments.urls")),
    path("", include("apps.employees.urls")),
    path("", include("apps.vendors.urls")),
    path("", include("apps.inventory.urls")),
    path("", include("apps.procurement.urls")),
    path("", include("apps.approvals.urls")),
    path("", include("apps.finance.urls")),
    path("", include("apps.customers.urls")),
    path("", include("apps.sales.urls")),
    path("", include("apps.notifications.urls")),
    path("", include("apps.reports.urls")),
    path("", include("apps.audit_logs.urls")),
    path("", include("apps.materials_control.urls")),
    path("", include("apps.hospitality.urls")),
    path("", include("apps.front_office_booking.urls")),
    path("", include("apps.front_office_billing.urls")),
    path("", include("apps.front_office_day_close.urls")),
]

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="admin:index", permanent=False), name="site-root"),
    path("admin/", admin.site.urls),
    path("api/v1/health/", health_check, name="health-check"),
    path("api/v1/ready/", readiness_check, name="readiness-check"),
    path("api/v1/", include(api_patterns)),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
