"""Coarse, dependency-safe industry bundles. Shared ERP role grants remain separate."""
from django.core.exceptions import ImproperlyConfigured

PRESETS={
    'hospitality':{
        'hotel_full':('core','hospitality'),
        'shared_only':('core',),
    },
    'combined':{
        'combined_full':('core','hospitality','retail_catalogue','retail_checkout','retail_returns','retail_analytics','retail_devices'),
        'shared_only':('core',),
    },
    'retail_preview':{
        'retail_full':('core','retail_catalogue','retail_checkout','retail_returns','retail_analytics','retail_devices'),
        'retail_checkout':('core','retail_catalogue','retail_checkout','retail_returns','retail_devices'),
        'retail_catalogue':('core','retail_catalogue','retail_devices'),
        'shared_only':('core',),
    },
}
DEFAULTS={'hospitality':'hotel_full','retail_preview':'retail_full','combined':'combined_full'}
HOTEL_RESOURCES=frozenset(('recipes','recipe-ingredients','pos-plu-mappings','pos-imports','pos-sale-lines'))
HOTEL_FINANCE=frozenset(('hotel-profitability','room-statistics','hotel-budgets','day-close','deposits','electronic-clearing','item-returns','cash-reversals','pos-authorizations','electronic-evidence','event-finance','pos-reports','pos-report-centre','pos-sales','pos-cashiers'))
RETAIL_RESOURCES={'retail-catalogue':'retail_catalogue','retail-checkout':'retail_checkout','retail-returns':'retail_returns','retail-performance':'retail_analytics'}


def configured_modules(env,profile,tenant):
    preset=env.get('AXIS_MODULE_PRESET','')
    if not tenant:
        if preset:raise ImproperlyConfigured('Module preset requires an explicitly identified tenant.')
        return None
    choices=PRESETS.get(profile,{})
    chosen=preset or DEFAULTS.get(profile)
    if chosen not in choices:raise ImproperlyConfigured('Invalid module preset for tenant industry.')
    modules=choices[chosen]
    for flag,module in [('AXIS_RETAIL_CASH_PILOT','retail_checkout'),('AXIS_RETAIL_FEFO_PILOT','retail_checkout'),('AXIS_RETAIL_REFUND_PILOT','retail_returns'),('AXIS_RETAIL_STOCK_RECOVERY','retail_returns')]:
        if env.get(flag)=='1' and module not in modules:raise ImproperlyConfigured('Transaction pilot requires its entitled industry module.')
    return modules


def api_parts(path):
    parts=path.strip('/').split('/')
    # DRF DefaultRouter accepts format suffixes on collection URLs.
    # Normalize resource names before checking industry policy.
    if len(parts)>=3 and parts[:2]==['api','v1']:
        parts[2]=parts[2].split('.',1)[0]
    return parts


def required_module(path):
    parts=api_parts(path)
    if len(parts)<3 or parts[:2]!=['api','v1']:return None
    resource=parts[2]
    if resource.startswith('hospitality-') or resource in HOTEL_RESOURCES:return 'hospitality'
    if resource=='financial-reports' and len(parts)>3 and parts[3].split('.',1)[0] in HOTEL_FINANCE:return 'hospitality'
    if resource in RETAIL_RESOURCES:return RETAIL_RESOURCES[resource]
    return None
