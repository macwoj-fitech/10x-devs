"""Fixture helpers for tests that do not care which place money lands in.

Goals and movements made through these helpers use the saver's default place, so balances and
caps behave as before places existed. Tests about places call ledger.goals with explicit places.
"""

from datetime import UTC, datetime, timedelta

from django.contrib.auth.models import AbstractBaseUser
from django.utils import timezone

from ledger import goals
from ledger.forms import ENTRY_TIME_ZONE
from ledger.models import Goal, Place, Transaction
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
) -> None:
    place_id = default_place(saver).pk
    goals.apply_movements(
        saver,
        {goal_id: goals.Movement(place_id, amount) for goal_id, amount in deposits.items()},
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
    """Insert a transaction stamped at next_minute(), in the default place unless given."""
    if 'place' not in fields:
        fields['place'] = default_place(fields['goal'].saver)
    return Transaction.objects.create(occurred_at=next_minute(), **fields)
