"""Identity and custody writes belong to the guarded ERP workflows."""
class ReadOnlyIdentityAdminMixin:
    def has_add_permission(self,request):
        return False
    def has_change_permission(self,request,obj=None):
        return False
    def has_delete_permission(self,request,obj=None):
        return False
    def has_view_permission(self,request,obj=None):
        return bool(request.user.is_active and request.user.is_superuser)
