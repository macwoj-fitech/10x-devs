"""Single source of truth for which `auth.User` row is the protected admin account."""

from django.conf import settings
from django.contrib.auth import get_user_model


def get_admin_username():
    return settings.ADMIN_USERNAME


def is_protected_admin(user):
    return user.get_username().lower() == get_admin_username().lower()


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
