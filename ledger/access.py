"""Access rule shared by every saver view: the admin's session cookie is valid on saver URLs."""

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.utils.cache import add_never_cache_headers

from ledger.admin_identity import is_protected_admin


class SaverRequiredMixin:
    """Anonymous -> login redirect; the protected admin -> 403; savers proceed.

    Saver responses are never cached, so the back button after sign-out shows nothing."""

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if is_protected_admin(request.user):
            raise PermissionDenied
        response = super().dispatch(request, *args, **kwargs)
        add_never_cache_headers(response)
        return response
