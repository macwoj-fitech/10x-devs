from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib.auth.forms import AdminUserCreationForm
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError

from .admin_identity import is_protected_admin, validate_not_admin_username

User = get_user_model()


class ProtectedAdminUserCreationForm(AdminUserCreationForm):
    def clean_username(self):
        username = super().clean_username()
        if username:
            validate_not_admin_username(username)
        return username

    def clean_usable_password(self):
        value = self.cleaned_data.get('usable_password')
        # "" (key absent) reads as enabled in the mixin; only the literal "false" is unrecoverable.
        if value == 'false':
            raise ValidationError(
                'Accounts must have a usable password: savers have no password reset, '
                'and the admin cannot set one later.',
                code='unusable_password_not_allowed',
            )
        return value


class ProtectedUserAdmin(DjangoUserAdmin):
    add_form = ProtectedAdminUserCreationForm

    def has_change_permission(self, request, obj=None):
        # obj is None on the add view and the changelist; denying there would break FR-001/FR-004.
        if obj is not None and not is_protected_admin(obj):
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        if obj is not None and is_protected_admin(obj):
            return False
        return super().has_delete_permission(request, obj)


admin.site.unregister(User)
admin.site.register(User, ProtectedUserAdmin)
admin.site.unregister(Group)
