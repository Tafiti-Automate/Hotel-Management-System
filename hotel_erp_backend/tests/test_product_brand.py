import pytest
from core.product_brand import configured_product_brand, product_brand_name


def test_allowlisted_configuration():
    assert configured_product_brand({}) == 'tafiti'
    assert product_brand_name(configured_product_brand({})) == 'Tafiti AXIS'
    assert product_brand_name(configured_product_brand({'AXIS_PRODUCT_BRAND':'i3'})) == 'I3 Solutions'
    for invalid in ('', 'other', '<script>', 'I3'):
        with pytest.raises(ValueError):
            configured_product_brand({'AXIS_PRODUCT_BRAND':invalid})
