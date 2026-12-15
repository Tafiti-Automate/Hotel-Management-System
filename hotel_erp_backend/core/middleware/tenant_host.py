"""Reject host mismatch before session authentication, including direct worker access."""
from django.conf import settings
from django.http import JsonResponse

class TenantHostMiddleware:
    def __init__(self,get_response):self.get_response=get_response

    def __call__(self,request):
        expected=getattr(settings,'AXIS_TENANT_HOST','')
        if expected:
            host=request.META.get('HTTP_HOST','').lower()
            forwarded=request.META.get('HTTP_X_FORWARDED_HOST','').lower()
            if host!=expected or (forwarded and forwarded!=expected):
                response=JsonResponse({'detail':'Workspace not found.'},status=404)
                response['Cache-Control']='no-store'
                return response
        return self.get_response(request)
