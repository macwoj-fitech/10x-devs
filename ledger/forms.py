from datetime import date, datetime
from decimal import Decimal

from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import AbstractBaseUser

from ledger.admin_identity import is_protected_admin
from ledger.goals import ENTRY_TIME_ZONE, Movement
from ledger.models import Goal, Place
from ledger.money import from_decimal, to_decimal
from ledger.places import polish_today


class SaverAuthenticationForm(AuthenticationForm):
    def confirm_login_allowed(self, user):
        # Same error as a wrong password, so the form doesn't reveal that the admin account exists.
        if is_protected_admin(user):
            raise self.get_invalid_login_error()
        super().confirm_login_allowed(user)


DEPOSIT = 'deposit'
WITHDRAWAL = 'withdrawal'
MIN_AMOUNT = Decimal('0.01')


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
    """An entry time typed as dd-mm-yyyy, hh:mm (Polish local time). A blank time is refused."""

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
        today = polish_today()
        if day > today:
            raise forms.ValidationError(
                f'The date cannot be in the future. Today is {today:%d-%m-%Y}.', code='future',
            )
        return day


DEPOSIT_TIME_LABEL = 'Deposit/withdraw date and time'


def occurred_at_field(label: str = DEPOSIT_TIME_LABEL) -> DepositTimeField:
    return DepositTimeField(
        label=label, required=True, error_messages={'required': 'Enter the date and time.'},
    )


MESSAGE_MAX_LENGTH = 200


def message_field() -> forms.CharField:
    """The optional note stored on the journal entry of an action."""
    return forms.CharField(
        label='Message', max_length=MESSAGE_MAX_LENGTH, required=False,
        widget=forms.TextInput(attrs={'aria-label': 'Message'}),
    )


def place_choices(places: list[Place]) -> list[tuple[str, str]]:
    return [(place.pk, place.name) for place in places]


def first_place_id(places: list[Place]) -> int | None:
    return places[0].pk if places else None


class MovementsForm(forms.Form):
    """One deposit or withdrawal for one goal and one place, at one typed time."""

    action = forms.ChoiceField(
        label='Deposit/Withdraw',
        choices=[(DEPOSIT, 'Deposit'), (WITHDRAWAL, 'Withdraw')],
        initial=DEPOSIT,
        widget=forms.Select(attrs={'aria-label': 'Deposit/Withdraw'}),
    )
    amount = forms.DecimalField(
        label='Amount', max_digits=14, decimal_places=2, min_value=MIN_AMOUNT,
        error_messages={
            'required': 'Enter an amount.',
            'min_value': 'Amount must be at least 0.01.',
        },
        widget=forms.NumberInput(attrs={'aria-label': 'Amount'}),
    )
    occurred_at = occurred_at_field()
    message = message_field()

    def __init__(self, *args, goals: list[Goal], places: list[Place], **kwargs):
        super().__init__(*args, **kwargs)
        # Only the saver's own active goals are choices, so another saver's id is refused.
        self.fields['goal'] = forms.TypedChoiceField(
            label='Goal',
            choices=[
                (goal.pk, f'{goal.name} (balance {to_decimal(goal.balance_minor)})')
                for goal in goals
            ],
            coerce=int,
            empty_value=None,
            initial=goals[0].pk if goals else None,
            error_messages={'required': 'Choose a goal.'},
            widget=forms.Select(attrs={'aria-label': 'Goal'}),
        )
        self.fields['place'] = forms.TypedChoiceField(
            label='Place',
            choices=place_choices(places),
            coerce=int,
            empty_value=None,
            initial=first_place_id(places),
            error_messages={'required': 'Choose a place.'},
            widget=forms.Select(attrs={'aria-label': 'Place'}),
        )
        self.order_fields(['goal', 'action', 'place', 'amount', 'occurred_at', 'message'])

    def movements(self) -> tuple[dict[int, Movement], dict[int, Movement], datetime]:
        movement = Movement(
            place_id=self.cleaned_data['place'],
            amount_minor=from_decimal(self.cleaned_data['amount']),
        )
        goal_id = self.cleaned_data['goal']
        if self.cleaned_data['action'] == DEPOSIT:
            return {goal_id: movement}, {}, self.cleaned_data['occurred_at']
        return {}, {goal_id: movement}, self.cleaned_data['occurred_at']


class GoalForm(forms.Form):
    name = forms.CharField(max_length=100)
    created_at = occurred_at_field(label='Creation date and time')
    message = message_field()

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
    message = message_field()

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
    message = message_field()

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
        self.order_fields(['entry_type', 'place', 'amount', 'occurred_at', 'message'])

    def amount_minor(self) -> int:
        return from_decimal(self.cleaned_data['amount'])


class GoalCloseForm(forms.Form):
    occurred_at = occurred_at_field(label='Closing date and time')
    message = message_field()


class PlaceRetireForm(forms.Form):
    occurred_at = occurred_at_field(label='Retiring date and time')
    message = message_field()


class PlaceReactivateForm(forms.Form):
    occurred_at = occurred_at_field(label='Reactivating date and time')
    message = message_field()
