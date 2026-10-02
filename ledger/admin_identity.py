"""Single source of truth for which `auth.User` row is the protected admin account."""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured, PermissionDenied, ValidationError
from django.db import DatabaseError
from django.db.models import Q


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


def guard_admin_integrity(sender, instance, **kwargs):
    """`pre_save` receiver: stop the protected admin from being demoted/renamed away via
    an edit, and stop any other row from being renamed into the reserved admin username.

    Covers existing rows saved through `User.save()` only. `.update()`, `bulk_*`, data
    migrations and row creation skip it; `check_admin_in_sync` and `sync_admin_account` are
    the backstop for those."""
    if not instance.pk:
        return  # new rows: the add form's validator already blocks the reserved name

    try:
        old = sender.objects.using(instance._state.db).get(pk=instance.pk)
    except sender.DoesNotExist:
        return

    was_protected = is_protected_admin(old)
    becomes_reserved_name = is_protected_admin(instance)

    if was_protected and not becomes_reserved_name:
        raise PermissionDenied('The configured admin account cannot be renamed.')
    if was_protected and not (instance.is_staff and instance.is_superuser and instance.is_active):
        raise PermissionDenied('The configured admin account cannot be demoted.')
    if not was_protected and becomes_reserved_name:
        raise PermissionDenied('This username is reserved for the configured admin account.')
    # Gated on the transition so sync_admin_account's adopted row (protected by name) is unaffected.
    if not was_protected and (
        (instance.is_staff and not old.is_staff)
        or (instance.is_superuser and not old.is_superuser)
    ):
        raise PermissionDenied('Only the configured admin account may be staff or superuser.')


def check_admin_in_sync(using='default'):
    """Fail loudly at process boot (called from ``wsgi.py``) if the DB's privileged row
    doesn't match the configured admin username — i.e. DJANGO_ADMIN_USERNAME was rotated
    in the env file but `manage.py migrate` (which runs `sync_admin_account`) was never
    re-run afterwards. Serving traffic in that drifted state is unsafe: the guards above
    key off the *configured* username, not actual privilege, so a plain service restart
    silently strips deletion protection from the real (still-privileged) admin row and
    hands it to whatever unrelated account now happens to share the configured name."""
    User = get_user_model()
    username = get_admin_username()

    try:
        privileged_usernames = list(
            User.objects.using(using)
            .filter(Q(is_staff=True) | Q(is_superuser=True))
            .values_list('username', flat=True)
        )
    except DatabaseError as exc:
        raise ImproperlyConfigured(
            f'Could not verify the configured admin account against the database ({exc}). '
            'Run `manage.py migrate` before serving traffic.'
        ) from exc

    in_sync = len(privileged_usernames) == 1 and privileged_usernames[0].lower() == username.lower()
    if not in_sync:
        raise ImproperlyConfigured(
            f'DJANGO_ADMIN_USERNAME={username!r} does not match the privileged account(s) '
            f'currently in the database ({privileged_usernames!r}). DJANGO_ADMIN_USERNAME was '
            'changed without running `manage.py migrate` afterwards — migrate reconciles the '
            'admin account and must run before the service is restarted.'
        )


def sync_admin_account(using):
    User = get_user_model()
    username = get_admin_username()
    password = settings.ADMIN_PASSWORD

    user, created = User.objects.using(using).get_or_create(
        username__iexact=username,
        defaults={'username': username},
    )

    if not created and not (user.is_staff and user.is_superuser):
        # Adopting a pre-existing non-privileged row is only safe at first boot, before
        # any admin exists. Once one does, a username collision (e.g. DJANGO_ADMIN_USERNAME
        # rotated to match an ordinary saver) must never be silently turned into a takeover.
        admin_exists_elsewhere = (
            User.objects.using(using)
            .filter(Q(is_staff=True) | Q(is_superuser=True))
            .exclude(pk=user.pk)
            .exists()
        )
        if admin_exists_elsewhere:
            raise ImproperlyConfigured(
                f'DJANGO_ADMIN_USERNAME={username!r} collides with an existing, '
                'non-admin account. Refusing to silently promote it — rename or delete '
                'that account, or choose a different DJANGO_ADMIN_USERNAME.'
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

    # The PRD's two-role model means only this one row may ever be staff/superuser.
    # A prior DJANGO_ADMIN_USERNAME rotation can leave the old row behind under its
    # old name, still privileged — remove it rather than let it linger as a zombie.
    (
        User.objects.using(using)
        .filter(Q(is_staff=True) | Q(is_superuser=True))
        .exclude(pk=user.pk)
        .delete()
    )
