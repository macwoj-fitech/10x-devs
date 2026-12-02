from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib.auth.forms import AdminUserCreationForm
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.db import transaction

from .accounts import delete_saver_account
from .admin_identity import is_protected_admin, validate_not_admin_username
from .models import Goal, Place, Transaction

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

    def get_deleted_objects(self, objs, request):
        to_delete, model_count, perms_needed, _ = super().get_deleted_objects(objs, request)
        for user in objs:
            goal_pks = list(
                Goal.objects.filter(saver=user).order_by('pk').values_list('pk', flat=True)
            )
            transaction_count = Transaction.objects.filter(goal__saver=user).count()
            place_count = Place.objects.filter(saver=user).count()
            to_delete.append(
                f'{user.username}: {len(goal_pks)} goals '
                f'(primary keys: {", ".join(map(str, goal_pks))}), '
                f'{transaction_count} transactions, {place_count} places'
            )
            goal_key = Goal._meta.verbose_name_plural
            transaction_key = Transaction._meta.verbose_name_plural
            place_key = Place._meta.verbose_name_plural
            model_count[goal_key] = model_count.get(goal_key, 0) + len(goal_pks)
            model_count[transaction_key] = model_count.get(transaction_key, 0) + transaction_count
            model_count[place_key] = model_count.get(place_key, 0) + place_count
        return to_delete, model_count, perms_needed, []

    def delete_model(self, request, obj):
        delete_saver_account(obj)

    def delete_queryset(self, request, queryset):
        with transaction.atomic():
            for user in list(queryset):
                delete_saver_account(user)


admin.site.unregister(User)
admin.site.register(User, ProtectedUserAdmin)
admin.site.unregister(Group)
