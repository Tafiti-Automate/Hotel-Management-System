import pytest
from apps.vendors.models import Supplier
from apps.vendors.serializers import SupplierSerializer

@pytest.mark.django_db
def test_multiple_suppliers_can_omit_registration_number_and_real_numbers_remain_unique():
    base = {"name":"Supplier One", "phone":"0701234567","email":"one@example.com","address":"Kampala","tin_number":"CLIENT-TIN-1"}
    first=SupplierSerializer(data=base)
    assert first.is_valid(), first.errors
    assert first.save().registration_number is None
    second=SupplierSerializer(data=dict(base,name="Supplier Two",email="two@example.com",tin_number="CLIENT-TIN-2",registration_number="  "))
    assert second.is_valid(),second.errors
    assert second.save().registration_number is None
    third=SupplierSerializer(data=dict(base,name="Supplier Three",email="three@example.com",tin_number="CLIENT-TIN-3",registration_number="CLIENT-REG-1"))
    assert third.is_valid(),third.errors
    third.save()
    duplicate=SupplierSerializer(data=dict(base,name="Supplier Four",email="four@example.com",tin_number="CLIENT-TIN-4",registration_number="CLIENT-REG-1"))
    assert not duplicate.is_valid()
    assert "registration_number" in duplicate.errors
    assert Supplier.objects.filter(registration_number__isnull=True).count()==2
