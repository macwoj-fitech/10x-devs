from decimal import Decimal

from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import AbstractBaseUser

from ledger.admin_identity import is_protected_admin
from ledger.models import Goal, Place
from ledger.money import from_decimal


class SaverAuthenticationForm(AuthenticationForm):
    def confirm_login_allowed(self, user):
        # Same error as a wrong password, so the form doesn't reveal that the admin account exists.
        if is_protected_admin(user):
            raise self.get_invalid_login_error()
        super().confirm_login_allowed(user)


NO_MOVEMENT = 'none'
DEPOSIT = 'deposit'
WITHDRAWAL = 'withdrawal'
MIN_AMOUNT = Decimal('0.01')
# Disabled inputs are not submitted, so an amount on a `-` row never reaches the server.
TOGGLE_AMOUNT = (
    f"this.closest('tr').querySelector('input[type=number]').disabled = "
    f"this.value === '{NO_MOVEMENT}';"
)


class MovementsForm(forms.Form):
    """Per goal: a `-`/Deposit/Withdraw action and an amount. Ids not in `goals` get no fields."""

    def __init__(self, *args, goals, **kwargs):
        super().__init__(*args, **kwargs)
        self.goal_ids = [goal.pk for goal in goals]
        for goal in goals:
            action_name = f'action_{goal.pk}'
            amount_name = f'amount_{goal.pk}'
            selected = self.data.get(action_name, NO_MOVEMENT)
            self.fields[action_name] = forms.ChoiceField(
                label=f'Deposit/Withdraw for {goal.name}',
                choices=[(NO_MOVEMENT, '-'), (DEPOSIT, 'Deposit'), (WITHDRAWAL, 'Withdraw')],
                initial=NO_MOVEMENT,
                widget=forms.Select(attrs={
                    'aria-label': f'Deposit/Withdraw for {goal.name}',
                    'onchange': TOGGLE_AMOUNT,
                }),
            )
            self.fields[amount_name] = forms.DecimalField(
                label=f'Amount for {goal.name}',
                required=False,
                max_digits=14,
                decimal_places=2,
                widget=forms.NumberInput(attrs={
                    'aria-label': f'Amount for {goal.name}',
                    'disabled': selected == NO_MOVEMENT,
                }),
            )

    def clean(self):
        cleaned = super().clean()
        for goal_id in self.goal_ids:
            amount_name = f'amount_{goal_id}'
            if cleaned.get(f'action_{goal_id}', NO_MOVEMENT) == NO_MOVEMENT:
                continue
            if amount_name in self.errors:
                continue
            amount = cleaned.get(amount_name)
            if amount is None:
                self.add_error(amount_name, 'Enter an amount.')
            elif amount < MIN_AMOUNT:
                self.add_error(amount_name, 'Amount must be at least 0.01.')
        return cleaned

    def movements(self) -> tuple[dict[int, int], dict[int, int]]:
        deposits: dict[int, int] = {}
        withdrawals: dict[int, int] = {}
        for goal_id in self.goal_ids:
            action = self.cleaned_data[f'action_{goal_id}']
            if action == NO_MOVEMENT:
                continue
            target = deposits if action == DEPOSIT else withdrawals
            target[goal_id] = from_decimal(self.cleaned_data[f'amount_{goal_id}'])
        return deposits, withdrawals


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


class PlaceForm(forms.Form):
    name = forms.CharField(max_length=100)

    def __init__(self, *args, saver: AbstractBaseUser, **kwargs):
        super().__init__(*args, **kwargs)
        self.saver = saver

    def clean_name(self) -> str:
        name = self.cleaned_data['name']
        # Retired places count too, since the unique constraint covers them.
        if Place.objects.filter(saver=self.saver, name__iexact=name).exists():
            raise forms.ValidationError('You already have a place with this name.')
        return name


ENTRY_TYPE_CHOICES = [('interest', 'Interest'), ('fee', 'Fee')]


class EntryForm(forms.Form):
    entry_type = forms.ChoiceField(
        label='Entry type', choices=ENTRY_TYPE_CHOICES, initial='interest',
    )
    amount = forms.DecimalField(
        label='Amount', max_digits=14, decimal_places=2, min_value=MIN_AMOUNT,
        error_messages={'min_value': 'Amount must be at least 0.01.'},
    )

    def amount_minor(self) -> int:
        return from_decimal(self.cleaned_data['amount'])
