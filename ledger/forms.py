from datetime import date, datetime
from decimal import Decimal

from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import AbstractBaseUser

from ledger.admin_identity import is_protected_admin
from ledger.goals import ENTRY_TIME_ZONE, Movement
from ledger.history import GoalMode, HistoryFilter, PlaceMode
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


PLACE_MODE_CHOICES = [
    ('all', 'All'),
    ('all_active', 'All active'),
    ('all_retired', 'All retired'),
    ('select_active', 'Select active'),
    ('select_retired', 'Select retired'),
]
GOAL_MODE_CHOICES = [
    ('all', 'All'),
    ('all_open', 'All open'),
    ('all_closed', 'All closed'),
    ('select_open', 'Select open'),
    ('select_closed', 'Select closed'),
]
ACTIVE_PLACE_MODES = ('all_active', 'select_active')
CATEGORY_FIELDS = ('place_actions', 'goal_actions', 'money_changes')


class StatusSelect(forms.Select):
    """A select whose options carry `data-status`, so the page script can rebuild the list."""

    statuses: dict[str, str] = {}

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        status = self.statuses.get(str(value))
        if status:
            option['attrs']['data-status'] = status
        return option


class ModeSelect(forms.Select):
    """The "Show places" / "Show goals" select. Options in `disabled_values` are greyed out."""

    disabled_values: frozenset[str] = frozenset()

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        if str(value) in self.disabled_values:
            option['attrs']['disabled'] = True
        return option


class HistoryFilterForm(forms.Form):
    """The History filter grid. Read from GET, validated here so the page works without script.

    Row 1 holds the three drop-downs/dates, row 2 the id lists, row 3 the category boxes. The id
    list is disabled for the "All ..." modes, where it shows the same label as the mode list, and
    the fourth box is disabled (and ignored) unless the places mode is an active one. A "Select ..."
    mode with no place or goal of that status stays in its list, greyed out.
    """

    places = forms.ChoiceField(
        label='Show places', choices=PLACE_MODE_CHOICES, initial='all', widget=ModeSelect,
        error_messages={'required': 'Choose which places to show.'},
    )
    place = forms.TypedChoiceField(
        label='Place', required=False, coerce=int, empty_value=None, choices=[],
        widget=StatusSelect(attrs={'aria-label': 'Place'}),
    )
    goals = forms.ChoiceField(
        label='Show goals', choices=GOAL_MODE_CHOICES, initial='all', widget=ModeSelect,
        error_messages={'required': 'Choose which goals to show.'},
    )
    goal = forms.TypedChoiceField(
        label='Goal', required=False, coerce=int, empty_value=None, choices=[],
        widget=StatusSelect(attrs={'aria-label': 'Goal'}),
    )
    date_from = DateOnlyField(label='Date from', required=False)
    date_to = DateOnlyField(label='Date to', required=False)
    place_actions = forms.BooleanField(label='Places actions', required=False, initial=True)
    goal_actions = forms.BooleanField(label='Goals actions', required=False, initial=True)
    money_changes = forms.BooleanField(label='Money change', required=False, initial=True)
    include_earlier_active_history = forms.BooleanField(
        label='Include earlier history of active places', required=False, initial=False,
    )

    def __init__(self, *args, saver: AbstractBaseUser, **kwargs):
        super().__init__(*args, **kwargs)
        places = list(Place.objects.filter(saver=saver))
        goals = list(Goal.objects.filter(saver=saver))
        self._place_status = {
            place.pk: 'retired' if place.retired_at else 'active' for place in places
        }
        self._goal_status = {
            goal.pk: 'closed' if goal.closed_at else 'open' for goal in goals
        }
        for field_name, rows, statuses in (
            ('place', places, self._place_status), ('goal', goals, self._goal_status),
        ):
            field = self.fields[field_name]
            field.choices = [(row.pk, row.name) for row in rows]
            field.widget.statuses = {str(pk): status for pk, status in statuses.items()}

        # The same rules the page script applies live; the server renders them on every load.
        place_mode = self.data.get('places', 'all') if self.is_bound else 'all'
        goal_mode = self.data.get('goals', 'all') if self.is_bound else 'all'
        for field_name, mode, mode_field, mode_choices, statuses in (
            ('place', place_mode, 'places', PLACE_MODE_CHOICES, self._place_status),
            ('goal', goal_mode, 'goals', GOAL_MODE_CHOICES, self._goal_status),
        ):
            field = self.fields[field_name]
            field.disabled = not mode.startswith('select_')
            if field.disabled:
                # Greyed out, it shows the same label as the mode list above it.
                field.choices = [('', dict(mode_choices).get(mode, 'All')), *field.choices]
            present = set(statuses.values())
            self.fields[mode_field].widget.disabled_values = frozenset(
                value for value, _ in mode_choices
                if value.startswith('select_') and value.removeprefix('select_') not in present
            )
        self.fields['include_earlier_active_history'].disabled = (
            place_mode not in ACTIVE_PLACE_MODES
        )

    def any_category_ticked(self) -> bool:
        return any(self[name].value() for name in CATEGORY_FIELDS)

    def _check_selection(
        self, cleaned: dict, mode_key: str, id_key: str, statuses: dict, noun: str,
    ):
        mode = cleaned.get(mode_key)
        if not mode or not mode.startswith('select_') or id_key in self.errors:
            return
        chosen = cleaned.get(id_key)
        wanted = mode.removeprefix('select_')
        if chosen is None:
            self.add_error(id_key, f'Choose a {noun}.')
        elif statuses.get(chosen) != wanted:
            article = 'an' if wanted[0] in 'aeiou' else 'a'
            self.add_error(id_key, f'Choose {article} {wanted} {noun}.')

    def clean(self):
        cleaned = super().clean()
        self._check_selection(cleaned, 'places', 'place', self._place_status, 'place')
        self._check_selection(cleaned, 'goals', 'goal', self._goal_status, 'goal')
        if not any(cleaned.get(name) for name in CATEGORY_FIELDS):
            self.add_error(
                None, 'Tick at least one of Places actions, Goals actions or Money change.',
            )
        date_from, date_to = cleaned.get('date_from'), cleaned.get('date_to')
        if date_from and date_to and date_from > date_to:
            self.add_error('date_to', 'Date to cannot be before date from.')
        return cleaned

    def to_filter(self) -> HistoryFilter:
        cleaned = self.cleaned_data
        place_mode: PlaceMode = cleaned['places']
        goal_mode: GoalMode = cleaned['goals']
        return HistoryFilter(
            place_mode=place_mode,
            place_id=cleaned.get('place'),
            goal_mode=goal_mode,
            goal_id=cleaned.get('goal'),
            date_from=cleaned.get('date_from'),
            date_to=cleaned.get('date_to'),
            place_actions=cleaned['place_actions'],
            goal_actions=cleaned['goal_actions'],
            money_changes=cleaned['money_changes'],
            include_earlier_active_history=(
                place_mode in ACTIVE_PLACE_MODES and cleaned['include_earlier_active_history']
            ),
        )
