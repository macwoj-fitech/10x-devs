"""Access rule shared by every saver view: the admin's session cookie is valid on saver URLs."""

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied

from ledger.admin_identity import is_protected_admin


class SaverRequiredMixin:
    """Anonymous -> login redirect; the protected admin -> 403; savers proceed.

    Must precede the stock auth view in the MRO so the 403 fires before its `login_required`."""

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if is_protected_admin(request.user):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)
