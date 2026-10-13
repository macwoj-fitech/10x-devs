from django.contrib.auth.models import AbstractBaseUser
from django.db import transaction
from django.db.models import Sum, Value
from django.db.models.functions import Coalesce

from ledger.models import Goal, Transaction


def create_goal(saver: AbstractBaseUser, name: str, starting_minor: int) -> Goal:
    with transaction.atomic():
        goal = Goal.objects.create(saver=saver, name=name)
        if starting_minor > 0:
            Transaction.objects.create(
                goal=goal, kind=Transaction.Kind.DEPOSIT, amount_minor=starting_minor,
            )
    return goal


def goals_with_balances(saver: AbstractBaseUser) -> list[Goal]:
    goals = Goal.objects.filter(saver=saver).annotate(
        balance_minor=Coalesce(Sum('transactions__amount_minor'), Value(0)),
    )
    return list(goals)
