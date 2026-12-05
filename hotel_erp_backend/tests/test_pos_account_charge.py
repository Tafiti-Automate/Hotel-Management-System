from decimal import Decimal as D
from types import SimpleNamespace
import pytest
from rest_framework.exceptions import ValidationError
from apps.hospitality.account_charges import account_config, resolve_target
from apps.hospitality.models import POSMembership, POSCheck
from .test_hospitality_api import operational_context


def test_account_method_default_disabled():
    assert account_config({}, "credit_sale") is None
    assert account_config({"room_charge":{"enabled":False}}, "room_charge") is None


@pytest.mark.django_db
def test_credit_target_requires_property_membership_and_explicit_limit(operational_context):
    c=operational_context
    check=POSCheck.objects.create(branch=c["a"],outlet=c["outlet_a"],reference="CREDIT-TARGET",opened_by=c["bar_person"])
    customer=c["guest"]
    cfg={"credit_sale":{"enabled":True,"limits":{str(customer.pk):"100"},"receivable_account":"AR"}}
    with pytest.raises(ValidationError):
        resolve_target(check,cfg,"credit_sale",customer.pk,D("50"))
    POSMembership.objects.create(branch=c["b"],customer=customer,membership_number="OTHER")
    with pytest.raises(ValidationError):
        resolve_target(check,cfg,"credit_sale",customer.pk,D("50"))
    POSMembership.objects.create(branch=c["a"],customer=customer,membership_number="LOCAL")
    with pytest.raises(ValidationError):
        resolve_target(check,cfg,"credit_sale",customer.pk,D("101"))
    resolved,folio,code=resolve_target(check,cfg,"credit_sale",customer.pk,D("100"))
    assert resolved.pk==customer.pk and folio is None and code=="AR"
