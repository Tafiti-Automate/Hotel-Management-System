"""Industry entitlements are enforced independently of employee RBAC."""
from django.conf import settings
from django.http import JsonResponse
from core.industry_modules import required_module,api_parts


class IndustryModuleMiddleware:
    def __init__(self,get_response):self.get_response=get_response

    def __call__(self,request):
        modules=getattr(settings,'AXIS_INDUSTRY_MODULES',None)
        if modules is not None:
            path=request.path_info
            required=required_module(path)
            # Tenant administrators use the application, not Django's generic
            # admin interface which could bypass industry-specific workflows.
            blocked=path.rstrip('/')=='/admin' or path.startswith('/admin/')
            # Legacy generic sales APIs are not a substitute for controlled
            # retail checkout. Prevent direct sale creation/edit in retail tenants.
            if getattr(settings,'AXIS_DEPLOYMENT_PROFILE','') in ('retail_preview','combined') and api_parts(path)[:3] in (['api','v1','sales'],['api','v1','sale-items']) and request.method not in ('GET','HEAD','OPTIONS'):
                blocked=True
            if blocked or (required and required not in modules):
                response=JsonResponse({'detail':'This module is not enabled for this workspace.'},status=404)
                response['Cache-Control']='no-store'
                return response
        return self.get_response(request)
