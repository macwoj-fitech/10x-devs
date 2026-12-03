from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import AbstractBaseUser

from ledger.admin_identity import is_protected_admin
from ledger.goals import Movement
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
NO_PLACE_CHOICE = ('', '---------')
# Typed entry times are Polish local time; the stored values are UTC instants.
ENTRY_TIME_ZONE = ZoneInfo('Europe/Warsaw')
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
                'Enter the full date and time, or leave it blank.', code='incomplete',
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


class DepositLookupForm(forms.Form):
    date = DateOnlyField(label='Date (Polish time)', required=True)


DEPOSIT_TIME_LABEL = 'Deposit/withdraw date and time (Polish time, blank = now)'


def occurred_at_field(label: str = DEPOSIT_TIME_LABEL) -> DepositTimeField:
    return DepositTimeField(label=label, required=False)


def place_choices(places: list[Place]) -> list[tuple[str, str]]:
    return [NO_PLACE_CHOICE, *((place.pk, place.name) for place in places)]


class MovementsForm(forms.Form):
    """Per goal: an action, a place and an amount. Ids not in `goals` get no fields."""

    occurred_at = occurred_at_field()

    def __init__(self, *args, goals, places, **kwargs):
        super().__init__(*args, **kwargs)
        self.goal_ids = [goal.pk for goal in goals]
        choices = place_choices(places)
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

    def movements(self) -> tuple[dict[int, Movement], dict[int, Movement], datetime | None]:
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
        return deposits, withdrawals, self.cleaned_data.get('occurred_at')


class GoalForm(forms.Form):
    name = forms.CharField(max_length=100)
    starting_amount = forms.DecimalField(
        required=False, min_value=Decimal('0'), max_digits=14, decimal_places=2,
    )

    def __init__(self, *args, saver: AbstractBaseUser, places: list[Place], **kwargs):
        super().__init__(*args, **kwargs)
        self.saver = saver
        self.fields['place'] = forms.TypedChoiceField(
            label='Place for the starting amount',
            choices=place_choices(places),
            coerce=int,
            empty_value=None,
            required=False,
        )
        self.fields['occurred_at'] = occurred_at_field()

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('starting_amount', 0) > 0 and 'place' not in self.errors:
            if cleaned.get('place') is None:
                self.add_error('place', 'Choose a place for the starting amount.')
        return cleaned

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
    occurred_at = occurred_at_field(
        label='Interest or fee date and time (Polish time, blank = now)',
    )

    def __init__(self, *args, places: list[Place] | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['place'] = forms.TypedChoiceField(
            label='Place',
            choices=place_choices(places or []),
            coerce=int,
            empty_value=None,
            error_messages={'required': 'Choose a place.'},
        )
        self.order_fields(['entry_type', 'amount', 'place', 'occurred_at'])

    def amount_minor(self) -> int:
        return from_decimal(self.cleaned_data['amount'])
