import pytest
from django.contrib.auth import get_user_model
from apps.accounts.models import EmployeeAccessRequest
from apps.employees.models import Designation,Employee
from apps.departments.models import Department
from .test_employee_access_boundaries import hr_security

@pytest.mark.django_db
def test_registration_options_and_atomic_access_request(hr_security):
    c=hr_security;hr=c["hr_client"];it=c["admin_client"]
    d=Designation.objects.create(department=c["dept"],title="Restaurant Waiter")
    other=Department.objects.create(name="Other onboarding department")
    wrong=Designation.objects.create(department=other,title="Wrong job")
    endpoint="/api/v1/employees/"
    options=hr.get(endpoint+"registration-options/")
    assert options.status_code==200,options.data
    assert {x["id"] for x in options.data["properties"]}=={str(c["home"].pk),str(c["sibling"].pk)}
    assert "Waiter" in {x["name"] for x in options.data["roles"]}
    assert "System Administrator" not in {x["name"] for x in options.data["roles"]}
    assert c["remote_client"].get(endpoint+"registration-options/").status_code==403
    payload={"first_name":"New","last_name":"WizardStaff","branch":str(c["home"].pk),"department":str(c["dept"].pk),"designation":"Client label","designation_record":str(d.pk),"access_request_role":"Waiter","access_request_reason":"Needs restaurant ordering access"}
    count=Employee.objects.count()
    for invalid in (dict(payload,designation_record=str(wrong.pk)),dict(payload,access_request_role="System Administrator"),dict(payload,access_request_reason="Short")):
        assert hr.post(endpoint,invalid,format="json").status_code==400
    assert it.post(endpoint,payload,format="json").status_code==400
    assert Employee.objects.count()==count
    assert not EmployeeAccessRequest.objects.exists()
    result=hr.post(endpoint,payload,format="json")
    assert result.status_code==201,result.data
    employee=Employee.objects.get(pk=result.data["id"])
    assert employee.designation=="Restaurant Waiter" and employee.designation_record==d
    assert employee.is_active and not employee.user.is_active and not employee.user.has_usable_password()
    access=EmployeeAccessRequest.objects.get(employee=employee)
    assert access.status=="pending" and access.requested_role=="Waiter" and access.requested_by==c["manager"]
    assert hr.patch(endpoint+str(employee.pk)+"/",{"access_request_role":"Cashier"},format="json").status_code==400
    assert get_user_model().objects.filter(first_name="New",last_name="WizardStaff").count()==1

@pytest.mark.django_db
def test_registration_without_access_keeps_employee_only(hr_security):
    c=hr_security
    response=c["hr_client"].post("/api/v1/employees/",{"first_name":"Grounds","last_name":"Staff","branch":str(c["home"].pk),"department":str(c["dept"].pk),"designation":"Gardener"},format="json")
    assert response.status_code==201,response.data
    employee=Employee.objects.get(pk=response.data["id"])
    assert employee.is_active and not employee.user.is_active and not employee.user.has_usable_password()
    assert not employee.access_requests.exists()
