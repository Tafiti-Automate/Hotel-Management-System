from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from django.core.exceptions import ValidationError
from apps.finance.asset_acquisition import receipt_units, unit_cost
from apps.finance.asset_models import FixedAsset

def test_acquisition_quantity_must_be_positive_whole_units():
    for value in ('0','-1','1.25'):
        receipt=Mock()
        receipt.inventory_post_quantity.return_value=Decimal(value)
        with pytest.raises(ValidationError):
            receipt_units(receipt)
    receipt=Mock()
    receipt.inventory_post_quantity.return_value=Decimal('2.0000')
    assert receipt_units(receipt)==2

def test_acquisition_unit_cost_allocates_rounding_without_overstatement():
    receipt=SimpleNamespace(base_unit_cost=Decimal('33.333333'))
    assert sum(unit_cost(receipt,i) for i in (1,2,3))==Decimal('100.00')

def test_acquisition_source_unique_constraint():
    assert any(c.name=='fin_asset_receipt_unit_unique' for c in FixedAsset._meta.constraints)
