from django.contrib.auth.forms import AuthenticationForm

from ledger.admin_identity import is_protected_admin


class SaverAuthenticationForm(AuthenticationForm):
    def confirm_login_allowed(self, user):
        # Same error as a wrong password, so the form doesn't reveal that the admin account exists.
        if is_protected_admin(user):
            raise self.get_invalid_login_error()
        super().confirm_login_allowed(user)
