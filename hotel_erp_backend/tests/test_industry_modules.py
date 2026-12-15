import pytest
from django.core.exceptions import ImproperlyConfigured
from django.http import HttpResponse
from django.test import RequestFactory,override_settings
from core.industry_modules import configured_modules,required_module
from core.middleware.industry_modules import IndustryModuleMiddleware

def test_presets_and_dependencies():
    assert configured_modules({},'hospitality','') is None
    assert configured_modules({},'hospitality','id')==('core','hospitality')
    assert 'retail_checkout' in configured_modules({},'retail_preview','id')
    modules=configured_modules({'AXIS_MODULE_PRESET':'retail_checkout'},'retail_preview','id')
    assert 'retail_returns' in modules and 'retail_catalogue' in modules and 'retail_analytics' not in modules
    for env,profile,tenant in [({'AXIS_MODULE_PRESET':'retail_full'},'hospitality','id'),({'AXIS_MODULE_PRESET':'hotel_full'},'hospitality',''),({'AXIS_MODULE_PRESET':'retail_catalogue','AXIS_RETAIL_CASH_PILOT':'1'},'retail_preview','id')]:
        with pytest.raises(ImproperlyConfigured):configured_modules(env,profile,tenant)

@override_settings(AXIS_INDUSTRY_MODULES=('core','retail_catalogue','retail_devices'),AXIS_DEPLOYMENT_PROFILE='retail_preview')
def test_catalogue_only_direct_api_boundary():
    f=RequestFactory();calls=[]
    def view(request):
        calls.append(request.path);return HttpResponse('ok')
    guard=IndustryModuleMiddleware(view)
    for path in ('/api/v1/retail-checkout/cash/','/api/v1/retail-returns/','/api/v1/retail-performance/','/api/v1/hospitality-pos-checks/','/api/v1/financial-reports/hotel-profitability/','/api/v1/recipes/','/api/v1/sales/','/api/v1/sales.json','/api/v1/recipes.json','/api/v1/pos-imports.json','/api/v1/sale-items.api','/admin/'):
        assert guard(f.post(path)).status_code==404,path
    assert not calls
    for path in ('/api/v1/retail-catalogue/import/','/api/v1/items/','/api/v1/financial-reports/statements/','/api/v1/auth/me/'):
        assert guard(f.get(path)).status_code==200,path

@override_settings(AXIS_INDUSTRY_MODULES=None,AXIS_DEPLOYMENT_PROFILE='hospitality')
def test_legacy_unchanged():
    assert IndustryModuleMiddleware(lambda r:HttpResponse('ok'))(RequestFactory().get('/admin/')).status_code==200

@override_settings(AXIS_INDUSTRY_MODULES=('core','hospitality'),AXIS_DEPLOYMENT_PROFILE='hospitality')
def test_hotel_worker_cannot_use_retail_endpoints():
    guard=IndustryModuleMiddleware(lambda r:HttpResponse('ok'))
    f=RequestFactory()
    assert guard(f.get('/api/v1/retail-catalogue/')).status_code==404
    assert guard(f.get('/api/v1/hospitality-reservations/')).status_code==200
    assert guard(f.get('/api/v1/financial-reports/department-journal/')).status_code==200
