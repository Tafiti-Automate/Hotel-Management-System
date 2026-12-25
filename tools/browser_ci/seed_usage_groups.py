"""Seed two *synthetic* linked Cost Controller accounts for loopback browser CI."""
import os
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from apps.departments.models import Branch, Department
from apps.employees.models import Employee

if os.environ.get("AXIS_DISPOSABLE_BROWSER_CI") != "1" or settings.SETTINGS_MODULE != "core.settings.browser_ci":
    raise RuntimeError("Refusing fixture seed outside disposable browser CI")

password = os.environ["AXIS_BROWSER_CI_PASSWORD"]
call_command("setup_hotel_roles", verbosity=0)
branch_by_sector = {
    sector: Branch.objects.create(id=branch_id, name=f"Synthetic {'Hotel' if sector == 'hospitality' else 'Market'}")
    for branch_id, sector in settings.AXIS_COMBINED_BRANCH_SECTORS.items()
}
department = Department.objects.create(name="Synthetic Cost Control")
for sector, username in (("hospitality", "qa-hotel-controller"), ("retail", "qa-retail-controller")):
    user = get_user_model().objects.create_user(
        username=username, employee_code=f"QA-{sector}", password=password,
        first_name="Synthetic", last_name="Controller",
    )
    user.groups.add(Group.objects.get(name="Cost Controller"))
    Employee.objects.create(user=user, branch=branch_by_sector[sector],
                            department=department, designation="Cost Controller")
call_command("manager_workspace_link", hotel="qa-hotel-controller",
             retail="qa-retail-controller", confirm_same_person=True)
