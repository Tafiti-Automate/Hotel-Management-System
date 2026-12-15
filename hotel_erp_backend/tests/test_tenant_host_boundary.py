import pytest
from django.core.exceptions import ImproperlyConfigured
from django.test import RequestFactory,override_settings
from django.http import HttpResponse
from core.tenant_identity import tenant_identity
from core.middleware.tenant_host import TenantHostMiddleware

ID='12345678-1234-1234-1234-123456789abc'
HOST='retail-a.example.test'

def test_identity_fail_closed():
    assert tenant_identity({})==('','')
    for env in ({'AXIS_TENANT_ID':ID},{'AXIS_TENANT_HOST':HOST},{'AXIS_TENANT_ID':ID,'AXIS_TENANT_HOST':HOST}):
        with pytest.raises(ImproperlyConfigured):tenant_identity(env)
    env=dict(AXIS_TENANT_ID=ID,AXIS_TENANT_HOST=HOST,DATABASE_URL='postgresql://example.invalid/tenant',DJANGO_SECRET_KEY='x'*64,AUDIT_LOG_HMAC_KEY='y'*64,DJANGO_ALLOWED_HOSTS=HOST)
    assert tenant_identity(env)==(ID,HOST)
    with pytest.raises(ImproperlyConfigured):tenant_identity(dict(env,DJANGO_ALLOWED_HOSTS='*'))

@override_settings(AXIS_TENANT_HOST=HOST)
def test_host_guard_before_authentication():
    factory=RequestFactory()
    called=[]
    def view(req):
        called.append(req)
        return HttpResponse('ok')
    guard=TenantHostMiddleware(view)
    assert guard(factory.get('/api/v1/auth/me/',HTTP_HOST='hotel.example.test')).status_code==404
    assert guard(factory.get('/api/v1/auth/me/',HTTP_HOST=HOST,HTTP_X_FORWARDED_HOST='hotel.example.test')).status_code==404
    assert not called
    assert guard(factory.get('/api/v1/auth/me/',HTTP_HOST=HOST,HTTP_X_FORWARDED_HOST=HOST)).status_code==200
    assert len(called)==1

@override_settings(AXIS_TENANT_HOST='')
def test_legacy_installation_unchanged():
    assert TenantHostMiddleware(lambda r:HttpResponse('ok'))(RequestFactory().get('/api/v1/health/',HTTP_HOST='legacy.example.test')).status_code==200
