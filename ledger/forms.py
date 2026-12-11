from datetime import date, datetime
from decimal import Decimal

from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import AbstractBaseUser

from ledger.admin_identity import is_protected_admin
from ledger.goals import ENTRY_TIME_ZONE, Movement
from ledger.models import Goal, Place
from ledger.money import from_decimal
from ledger.places import polish_today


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
# Disabled inputs are not submitted, so an amount or place on a `-` row never reaches the server.
TOGGLE_AMOUNT = (
    f"const row = this.closest('tr'); const off = this.value === '{NO_MOVEMENT}';"
    " row.querySelector('input[type=number]').disabled = off;"
    " row.querySelector('select[name^=place_]').disabled = off;"
)


def _time_part(placeholder: str, label: str, low: int, high: int) -> forms.NumberInput:
    attrs = {'placeholder': placeholder, 'aria-label': label, 'min': low, 'max': high}
    return forms.NumberInput(attrs=attrs)


class DepositTimeWidget(forms.MultiWidget):
    """Five number inputs (arrows step them); the separators are plain text: dd-mm-yyyy, hh:mm."""

    template_name = 'ledger/widgets/deposit_time.html'

    def __init__(self, attrs=None):
        widgets = [
            _time_part('dd', 'Day', 1, 31),
            _time_part('mm', 'Month', 1, 12),
            _time_part('yyyy', 'Year', 1900, 9999),
            _time_part('hh', 'Hour', 0, 23),
            _time_part('mm', 'Minute', 0, 59),
        ]
        super().__init__(widgets, attrs)

    def decompress(self, value):
        return [None] * 5


class DepositTimeField(forms.MultiValueField):
    """An entry time typed as dd-mm-yyyy, hh:mm (Polish local time). Blank parts mean no time."""

    def __init__(self, **kwargs):
        fields = (
            forms.IntegerField(min_value=1, max_value=31, required=False),
            forms.IntegerField(min_value=1, max_value=12, required=False),
            forms.IntegerField(min_value=1900, max_value=9999, required=False),
            forms.IntegerField(min_value=0, max_value=23, required=False),
            forms.IntegerField(min_value=0, max_value=59, required=False),
        )
        super().__init__(
            fields=fields, widget=DepositTimeWidget, require_all_fields=False, **kwargs,
        )

    def compress(self, data_list):
        if not data_list:
            return None
        if any(part is None for part in data_list):
            raise forms.ValidationError(
                'Enter the full date and time.', code='incomplete',
            )
        day, month, year, hour, minute = data_list
        try:
            return datetime(year, month, day, hour, minute, tzinfo=ENTRY_TIME_ZONE)
        except ValueError:
            raise forms.ValidationError('Enter a real date and time.', code='invalid') from None


class DateOnlyWidget(forms.MultiWidget):
    """Three number inputs for dd-mm-yyyy; the separators are plain text, arrows step each part."""

    template_name = 'ledger/widgets/date_parts.html'

    def __init__(self, attrs=None):
        widgets = [
            _time_part('dd', 'Day', 1, 31),
            _time_part('mm', 'Month', 1, 12),
            _time_part('yyyy', 'Year', 1900, 9999),
        ]
        super().__init__(widgets, attrs)

    def decompress(self, value):
        if value is None:
            return [None] * 3
        return [value.day, value.month, value.year]


class DateOnlyField(forms.MultiValueField):
    def __init__(self, **kwargs):
        fields = (
            forms.IntegerField(min_value=1, max_value=31),
            forms.IntegerField(min_value=1, max_value=12),
            forms.IntegerField(min_value=1900, max_value=9999),
        )
        super().__init__(fields=fields, widget=DateOnlyWidget, **kwargs)

    def compress(self, data_list):
        if not data_list:
            return None
        if any(part is None for part in data_list):
            raise forms.ValidationError('Enter the full date.', code='incomplete')
        day, month, year = data_list
        try:
            return date(year, month, day)
        except ValueError:
            raise forms.ValidationError('Enter a real date.', code='invalid') from None


LOOKUP_ALL = 'all'
LOOKUP_ACTIVE = 'active'
LOOKUP_INACTIVE = 'inactive'


class PlacesLookupForm(forms.Form):
    date = DateOnlyField(label='Date (Polish time)', required=True)
    status = forms.ChoiceField(
        choices=[(LOOKUP_ALL, 'All'), (LOOKUP_ACTIVE, 'Active'), (LOOKUP_INACTIVE, 'Inactive')],
        initial=LOOKUP_ALL,
        error_messages={
            'required': 'Choose All, Active or Inactive.',
            'invalid_choice': 'Choose All, Active or Inactive.',
        },
    )

    def clean_date(self):
        day = self.cleaned_data['date']
        if day > polish_today():
            raise forms.ValidationError('The date cannot be in the future.', code='future')
        return day


DEPOSIT_TIME_LABEL = 'Deposit/withdraw date and time'


def occurred_at_field(label: str = DEPOSIT_TIME_LABEL) -> DepositTimeField:
    return DepositTimeField(
        label=label, required=True, error_messages={'required': 'Enter the date and time.'},
    )


def place_choices(places: list[Place]) -> list[tuple[str, str]]:
    return [(place.pk, place.name) for place in places]


def first_place_id(places: list[Place]) -> int | None:
    return places[0].pk if places else None


class MovementsForm(forms.Form):
    """Per goal: an action, a place and an amount. Ids not in `goals` get no fields."""

    occurred_at = occurred_at_field()

    def __init__(self, *args, goals, places, **kwargs):
        super().__init__(*args, **kwargs)
        self.goal_ids = [goal.pk for goal in goals]
        choices = place_choices(places)
        default_place_id = first_place_id(places)
        for goal in goals:
            action_name = f'action_{goal.pk}'
            amount_name = f'amount_{goal.pk}'
            place_name = f'place_{goal.pk}'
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
            self.fields[place_name] = forms.TypedChoiceField(
                label=f'Place for {goal.name}',
                choices=choices,
                coerce=int,
                empty_value=None,
                required=False,
                initial=default_place_id,
                widget=forms.Select(attrs={
                    'aria-label': f'Place for {goal.name}',
                    'disabled': selected == NO_MOVEMENT,
                }),
            )

    def clean(self):
        cleaned = super().clean()
        for goal_id in self.goal_ids:
            amount_name = f'amount_{goal_id}'
            place_name = f'place_{goal_id}'
            if cleaned.get(f'action_{goal_id}', NO_MOVEMENT) == NO_MOVEMENT:
                continue
            if place_name not in self.errors and cleaned.get(place_name) is None:
                self.add_error(place_name, 'Choose a place.')
            if amount_name in self.errors:
                continue
            amount = cleaned.get(amount_name)
            if amount is None:
                self.add_error(amount_name, 'Enter an amount.')
            elif amount < MIN_AMOUNT:
                self.add_error(amount_name, 'Amount must be at least 0.01.')
        return cleaned

    def movements(self) -> tuple[dict[int, Movement], dict[int, Movement], datetime]:
        deposits: dict[int, Movement] = {}
        withdrawals: dict[int, Movement] = {}
        for goal_id in self.goal_ids:
            action = self.cleaned_data[f'action_{goal_id}']
            if action == NO_MOVEMENT:
                continue
            movement = Movement(
                place_id=self.cleaned_data[f'place_{goal_id}'],
                amount_minor=from_decimal(self.cleaned_data[f'amount_{goal_id}']),
            )
            target = deposits if action == DEPOSIT else withdrawals
            target[goal_id] = movement
        return deposits, withdrawals, self.cleaned_data['occurred_at']


class GoalForm(forms.Form):
    name = forms.CharField(max_length=100)
    created_at = occurred_at_field(label='Creation date and time')

    def __init__(self, *args, saver: AbstractBaseUser, **kwargs):
        super().__init__(*args, **kwargs)
        self.saver = saver

    def clean_name(self) -> str:
        name = self.cleaned_data['name']
        if Goal.objects.filter(saver=self.saver, name__iexact=name).exists():
            raise forms.ValidationError('You already have a goal with this name.')
        return name


class PlaceForm(forms.Form):
    name = forms.CharField(max_length=100)
    occurred_at = occurred_at_field(label='Creation date and time')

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
        label='Interest/Fee', choices=ENTRY_TYPE_CHOICES, initial='interest',
        widget=forms.Select(attrs={'aria-label': 'Interest/Fee'}),
    )
    amount = forms.DecimalField(
        label='Amount', max_digits=14, decimal_places=2, min_value=MIN_AMOUNT,
        error_messages={'min_value': 'Amount must be at least 0.01.'},
        widget=forms.NumberInput(attrs={'aria-label': 'Amount'}),
    )
    occurred_at = occurred_at_field(
        label='Interest/fee date and time',
    )

    def __init__(self, *args, places: list[Place] | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        places = places or []
        self.fields['place'] = forms.TypedChoiceField(
            label='Place',
            choices=place_choices(places),
            coerce=int,
            empty_value=None,
            initial=first_place_id(places),
            error_messages={'required': 'Choose a place.'},
            widget=forms.Select(attrs={'aria-label': 'Place'}),
        )
        self.order_fields(['entry_type', 'place', 'amount', 'occurred_at'])

    def amount_minor(self) -> int:
        return from_decimal(self.cleaned_data['amount'])


class GoalCloseForm(forms.Form):
    occurred_at = occurred_at_field(label='Closing date and time')


class PlaceRetireForm(forms.Form):
    occurred_at = occurred_at_field(label='Retiring date and time')


class PlaceReactivateForm(forms.Form):
    occurred_at = occurred_at_field(label='Reactivating date and time')
