"""Prevent temporary-password sessions from opening Django admin or other pages."""
from django.contrib.auth import logout
from django.http import HttpResponseForbidden
from apps.accounts.lifecycle import employment_allows_access

class AccountAccessMiddleware:
    def __init__(self,get_response):
        self.get_response=get_response

    def __call__(self,request):
        user=request.user
        if user.is_authenticated and (user.must_change_password or not employment_allows_access(user)):
            logout(request)
            if not request.path.startswith("/api/"):
                return HttpResponseForbidden("Account access is inactive or password setup is required. Use the Hotel ERP sign-in screen.")
        return self.get_response(request)
