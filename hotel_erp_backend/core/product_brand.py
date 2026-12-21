"""Allowlisted product branding; independent of legal company identity and access."""
PRODUCT_NAMES = {'tafiti': 'Tafiti AXIS', 'i3': 'I3 Solutions'}


def configured_product_brand(environment):
    value = environment.get('AXIS_PRODUCT_BRAND', 'tafiti')
    if value not in PRODUCT_NAMES:
        raise ValueError('AXIS_PRODUCT_BRAND must be tafiti or i3.')
    return value


def product_brand_name(value):
    return PRODUCT_NAMES[value]
