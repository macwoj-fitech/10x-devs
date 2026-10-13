from django.contrib.auth.views import LoginView, PasswordChangeDoneView, PasswordChangeView
from django.views.generic import TemplateView

from ledger.access import SaverRequiredMixin
from ledger.forms import SaverAuthenticationForm


class SaverLoginView(LoginView):
    authentication_form = SaverAuthenticationForm
    template_name = "ledger/auth/login.html"


class SaverPasswordChangeView(SaverRequiredMixin, PasswordChangeView):
    template_name = "ledger/auth/password_change.html"


class SaverPasswordChangeDoneView(SaverRequiredMixin, PasswordChangeDoneView):
    template_name = "ledger/auth/password_change_done.html"


class HomeView(SaverRequiredMixin, TemplateView):
    template_name = "ledger/home.html"
