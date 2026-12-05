import pytest
from django.contrib.auth.models import Group
from django.utils import timezone
from rest_framework.authtoken.models import Token
from apps.inventory.models import StoreLocation
from apps.materials_control.models import OutletAssignment
from apps.hospitality.models import CashierSession
from .test_employee_access_boundaries import hr_security

@pytest.mark.django_db
def test_outlet_provisioning_is_scoped_atomic_and_preserves_history(hr_security):
    c=hr_security;employee=c["local_employee"];user=c["local"]
    a=StoreLocation.objects.create(branch=c["sibling"],name="Lounge")
    b=StoreLocation.objects.create(branch=c["sibling"],name="Restaurant")
    foreign=StoreLocation.objects.create(branch=c["outsider"],name="Other outlet")
    inactive=StoreLocation.objects.create(branch=c["sibling"],name="Closed outlet",is_active=False)
    url="/api/v1/users/"+str(user.pk)+"/"
    admin=c["admin_client"]
    result=admin.get(url+"provisioning-options/")
    assert result.status_code==200
    assert {o["id"] for o in result.data["outlets"]}=={str(a.pk),str(b.pk)}
    assert c["hr_client"].get(url+"provisioning-options/").status_code==403
    role=Group.objects.get(name="Cashier")
    token=Token.objects.create(user=user)
    assert admin.patch(url,{"role":role.pk},format="json").status_code==400
    for ids,primary in [([foreign.pk],foreign.pk),([inactive.pk],inactive.pk),([a.pk,a.pk],a.pk),([a.pk],b.pk)]:
        assert admin.patch(url,{"role":role.pk,"outlet_ids":[str(x) for x in ids],"primary_outlet_id":str(primary)},format="json").status_code==400
    assert Token.objects.filter(pk=token.pk).exists()
    assert user.groups.filter(name="Receptionist").exists()
    result=admin.patch(url,{"role":role.pk,"outlet_ids":[str(a.pk),str(b.pk)],"primary_outlet_id":str(a.pk)},format="json")
    assert result.status_code==200,result.data
    assert not Token.objects.filter(pk=token.pk).exists()
    assert OutletAssignment.objects.filter(employee=employee,is_active=True).count()==2
    assert OutletAssignment.objects.get(employee=employee,outlet=a).is_primary
    session=CashierSession.objects.create(branch=c["sibling"],outlet=a,cashier=employee,opened_at=timezone.now(),opening_float=1000)
    assert admin.patch(url,{"outlet_ids":[str(b.pk)],"primary_outlet_id":str(b.pk)},format="json").status_code==400
    assert admin.patch(url,{"role":Group.objects.get(name="Receptionist").pk,"outlet_ids":[],"primary_outlet_id":None},format="json").status_code==400
    session.status="closed";session.save(update_fields=["status"])
    assert admin.patch(url,{"outlet_ids":[str(b.pk)],"primary_outlet_id":str(b.pk)},format="json").status_code==200
    assert not OutletAssignment.objects.get(employee=employee,outlet=a).is_active
    assert OutletAssignment.objects.get(employee=employee,outlet=b).is_primary
    assert admin.patch(url,{"role":Group.objects.get(name="Receptionist").pk,"outlet_ids":[],"primary_outlet_id":None},format="json").status_code==200
    assert OutletAssignment.objects.filter(employee=employee).count()==2
    assert not OutletAssignment.objects.filter(employee=employee,is_active=True).exists()
