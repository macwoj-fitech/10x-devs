"""Fixture helpers for tests that do not care which place money lands in.

Goals and movements made through these helpers use the saver's default place, so balances and
caps behave as before places existed. Tests about places call ledger.goals with explicit places.
"""

from datetime import UTC, datetime, timedelta

from django.contrib.auth.models import AbstractBaseUser
from django.utils import timezone

from ledger import goals
from ledger.forms import ENTRY_TIME_ZONE
from ledger.models import Entry, Goal, Place, Transaction
from ledger.places import create_place

DEFAULT_PLACE_NAME = 'Default place'
# Fixture places open long before any test's entries, so back-dated entries are not refused for
# predating their place. Tests of the opening bound pass an explicit opened_at.
FIXTURE_OPENED_AT = datetime(2000, 1, 1, tzinfo=UTC)


def fixture_now() -> datetime:
    """The current time cut to the minute; services refuse a time after the current minute."""
    return timezone.now().replace(second=0, microsecond=0)


_clock = fixture_now() - timedelta(days=30)


def next_minute() -> datetime:
    """A fresh past minute, one later than the previous call.

    Entries in one scope must be a minute apart, so helpers that take no time use this instead of
    fixture_now(). It stays far enough in the past that a test's own fixture_now() is later.
    """
    global _clock
    _clock += timedelta(minutes=1)
    return _clock


def time_fields(when: datetime | None = None, field: str = 'occurred_at') -> dict[str, int]:
    """POST data for the entry-time widget; the current minute unless a time is given."""
    local = (when or fixture_now()).astimezone(ENTRY_TIME_ZONE)
    parts = (local.day, local.month, local.year, local.hour, local.minute)
    return {f'{field}_{index}': value for index, value in enumerate(parts)}


def make_place(saver: AbstractBaseUser, name: str, opened_at: datetime | None = None) -> Place:
    return create_place(saver, name, occurred_at=opened_at or FIXTURE_OPENED_AT)


def default_place(saver: AbstractBaseUser) -> Place:
    return (
        Place.objects.filter(saver=saver, name=DEFAULT_PLACE_NAME).first()
        or make_place(saver, DEFAULT_PLACE_NAME)
    )


def create_goal(
    saver: AbstractBaseUser,
    name: str,
    starting_minor: int = 0,
    created_at: datetime | None = None,
    place: Place | None = None,
) -> Goal:
    """Create a goal at the fixture creation time and deposit `starting_minor` at next_minute().

    The deposit goes to `place`, or to the saver's default place.
    """
    goal = goals.create_goal(saver, name, created_at or FIXTURE_OPENED_AT)
    if starting_minor > 0:
        goals.apply_movements(
            saver,
            {goal.pk: goals.Movement((place or default_place(saver)).pk, starting_minor)},
            {},
            next_minute(),
        )
    return goal


def apply_movements(
    saver: AbstractBaseUser,
    deposits: dict[int, int],
    withdrawals: dict[int, int],
    occurred_at: datetime | None = None,
    deposit_place: Place | None = None,
) -> None:
    """Withdrawals come from the default place; deposits go there too unless `deposit_place`.

    A deposit and a withdrawal in one place cannot share a minute, so a batch that holds both
    kinds needs a `deposit_place`.
    """
    place_id = default_place(saver).pk
    goals.apply_movements(
        saver,
        {
            goal_id: goals.Movement(deposit_place.pk if deposit_place else place_id, amount)
            for goal_id, amount in deposits.items()
        },
        {goal_id: goals.Movement(place_id, amount) for goal_id, amount in withdrawals.items()},
        occurred_at or next_minute(),
    )


def apply_interest(saver: AbstractBaseUser, amount_minor: int, occurred_at=None):
    return goals.apply_interest(
        saver, default_place(saver).pk, amount_minor, occurred_at or next_minute(),
    )


def apply_fee(saver: AbstractBaseUser, amount_minor: int, occurred_at=None):
    return goals.apply_fee(
        saver, default_place(saver).pk, amount_minor, occurred_at or next_minute(),
    )


def make_entry(**fields) -> Transaction:
    """Insert a transaction with its journal entry, stamped at next_minute().

    The place is the saver's default place unless given. Pass `entry=` to add a row to an existing
    entry (the rows of one interest or fee entry); the row then takes that entry's place and time.
    Otherwise an entry of the transaction's kind is created: a deposit or withdrawal names the goal,
    an interest or fee names only the place.
    """
    goal = fields['goal']
    entry = fields.pop('entry', None)
    if entry is None:
        kind = fields['kind']
        place = fields.get('place') or default_place(goal.saver)
        entry = Entry.objects.create(
            saver=goal.saver,
            kind=kind,
            occurred_at=next_minute(),
            place=place,
            goal=goal if kind in (Entry.Kind.DEPOSIT, Entry.Kind.WITHDRAWAL) else None,
        )
    fields['place'] = entry.place
    return Transaction.objects.create(entry=entry, occurred_at=entry.occurred_at, **fields)
