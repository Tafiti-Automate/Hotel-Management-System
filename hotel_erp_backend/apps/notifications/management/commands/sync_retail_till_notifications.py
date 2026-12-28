from django.conf import settings
from django.core.management.base import BaseCommand
from apps.employees.models import Employee
from apps.sales.retail_till_control import notify_for_employee

class Command(BaseCommand):
    help = "Generate deduplicated retail closing reminders and overdue/variance alerts. Never closes or posts a till."

    def handle(self, *args, **options):
        if not getattr(settings, "AXIS_RETAIL_CASH_PILOT", False):
            self.stdout.write("Retail cash pilot disabled.")
            return
        employees = Employee.objects.filter(is_active=True, branch__is_active=True, department__is_active=True,
            user__is_active=True, user__groups__name__in=("Cashier", "General Manager", "Financial Manager")).distinct().select_related("user")
        count = sum(notify_for_employee(employee) for employee in employees.iterator())
        self.stdout.write(self.style.SUCCESS(f"Reviewed {count} retail till recipient alerts."))
