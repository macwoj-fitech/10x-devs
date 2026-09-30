"""Single source of truth for which `auth.User` row is the protected admin account."""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError


def get_admin_username():
    return settings.ADMIN_USERNAME


def is_protected_admin(user):
    return user.get_username().lower() == get_admin_username().lower()


def validate_not_admin_username(value):
    """Form/field validator: reject a candidate username matching the configured admin."""
    if value.lower() == get_admin_username().lower():
        raise ValidationError(
            'This username is reserved for the configured admin account.',
            code='reserved_admin_username',
        )


def guard_admin_deletion(sender, instance, **kwargs):
    """`pre_delete` receiver: block deletion of the protected admin from any code path."""
    if is_protected_admin(instance):
        raise PermissionDenied('The configured admin account cannot be deleted.')


def sync_admin_account(using):
    User = get_user_model()
    username = get_admin_username()
    password = settings.ADMIN_PASSWORD

    user, created = User.objects.using(using).get_or_create(
        username__iexact=username,
        defaults={'username': username},
    )

    changed = created
    if not user.is_staff:
        user.is_staff = True
        changed = True
    if not user.is_superuser:
        user.is_superuser = True
        changed = True
    if not user.is_active:
        user.is_active = True
        changed = True
    if not user.check_password(password):
        user.set_password(password)
        changed = True

    if changed:
        user.save(using=using)
