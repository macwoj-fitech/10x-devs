from decimal import Decimal

from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import AbstractBaseUser

from ledger.admin_identity import is_protected_admin
from ledger.models import Goal
from ledger.money import from_decimal


class SaverAuthenticationForm(AuthenticationForm):
    def confirm_login_allowed(self, user):
        # Same error as a wrong password, so the form doesn't reveal that the admin account exists.
        if is_protected_admin(user):
            raise self.get_invalid_login_error()
        super().confirm_login_allowed(user)


class GoalForm(forms.Form):
    name = forms.CharField(max_length=100)
    starting_amount = forms.DecimalField(
        required=False, min_value=Decimal('0'), max_digits=14, decimal_places=2,
    )

    def __init__(self, *args, saver: AbstractBaseUser, **kwargs):
        super().__init__(*args, **kwargs)
        self.saver = saver

    def clean_name(self) -> str:
        name = self.cleaned_data['name']
        if Goal.objects.filter(saver=self.saver, name__iexact=name).exists():
            raise forms.ValidationError('You already have a goal with this name.')
        return name

    def clean_starting_amount(self) -> int:
        amount = self.cleaned_data['starting_amount']
        if amount is None:
            return 0
        return from_decimal(amount)
