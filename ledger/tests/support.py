"""Fixture helpers for tests that do not care which place money lands in.

Goals and movements made through these helpers use the saver's default place, so balances and
caps behave as before places existed. Tests about places call ledger.goals with explicit places.
"""

from django.contrib.auth.models import AbstractBaseUser

from ledger import goals
from ledger.models import Place
from ledger.places import create_place

DEFAULT_PLACE_NAME = 'Default place'


def make_place(saver: AbstractBaseUser, name: str) -> Place:
    return create_place(saver, name)


def default_place(saver: AbstractBaseUser) -> Place:
    return Place.objects.get_or_create(saver=saver, name=DEFAULT_PLACE_NAME)[0]


def create_goal(saver: AbstractBaseUser, name: str, starting_minor: int):
    place_id = default_place(saver).pk if starting_minor > 0 else None
    return goals.create_goal(saver, name, starting_minor, place_id=place_id)


def apply_movements(
    saver: AbstractBaseUser,
    deposits: dict[int, int],
    withdrawals: dict[int, int],
) -> None:
    place_id = default_place(saver).pk
    goals.apply_movements(
        saver,
        {goal_id: goals.Movement(place_id, amount) for goal_id, amount in deposits.items()},
        {goal_id: goals.Movement(place_id, amount) for goal_id, amount in withdrawals.items()},
    )
