from datetime import datetime

from django.contrib.auth.models import AbstractBaseUser
from django.db import transaction
from django.db.models import Max, Min, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from ledger.models import Goal, Place, Transaction


class PlaceNotFound(Exception):
    pass


class PlaceNotEmpty(Exception):
    def __init__(self, total_minor: int) -> None:
        super().__init__(total_minor)
        self.total_minor = total_minor


def create_place(saver: AbstractBaseUser, name: str) -> Place:
    return Place.objects.create(saver=saver, name=name)


def places_with_totals(saver: AbstractBaseUser) -> list[Place]:
    places = Place.objects.filter(saver=saver).annotate(
        total_minor=Coalesce(Sum('transactions__amount_minor'), Value(0)),
    )
    return list(places)


def active_places(saver: AbstractBaseUser) -> list[Place]:
    return list(Place.objects.filter(saver=saver, retired_at__isnull=True))


def goal_place_balances(saver: AbstractBaseUser) -> dict[tuple[int, int], int]:
    rows = (
        Transaction.objects.filter(
            goal__saver=saver, goal__closed_at__isnull=True, place__isnull=False,
        )
        .order_by()
        .values('goal_id', 'place_id')
        .annotate(total=Sum('amount_minor'))
    )
    return {(row['goal_id'], row['place_id']): row['total'] for row in rows}


def deposit_extremes(saver: AbstractBaseUser, start: datetime, end: datetime) -> list[dict]:
    """Smallest and largest single deposit per place for deposits in [start, end).

    Deposits only: starting amounts count, interest, fees and withdrawals do not. Closed goals and
    retired places are included. Places with no deposit in the range are left out.
    """
    rows = (
        Transaction.objects.filter(
            goal__saver=saver,
            kind=Transaction.Kind.DEPOSIT,
            occurred_at__gte=start,
            occurred_at__lt=end,
        )
        .order_by()
        .values('place_id', 'place__name', 'place__retired_at')
        .annotate(smallest=Min('amount_minor'), largest=Max('amount_minor'))
        .order_by('place__name')
    )
    return [
        {
            'name': row['place__name'],
            'retired': row['place__retired_at'] is not None,
            'smallest': row['smallest'],
            'largest': row['largest'],
        }
        for row in rows
    ]


def retire_place(saver: AbstractBaseUser, place_id: int) -> Place:
    with transaction.atomic():
        # Same lock order as the money writers (goals in pk order, then the place), so the
        # retire-at-zero check cannot race a concurrent deposit under REPEATABLE-READ.
        list(
            Goal.objects.select_for_update().filter(
                saver=saver, closed_at__isnull=True,
            ).order_by('pk'),
        )
        place = Place.objects.select_for_update().filter(
            saver=saver, pk=place_id, retired_at__isnull=True,
        ).first()
        if place is None:
            raise PlaceNotFound
        total = Transaction.objects.filter(place=place).aggregate(
            total=Coalesce(Sum('amount_minor'), Value(0)),
        )['total']
        if total != 0:
            raise PlaceNotEmpty(total)
        place.retired_at = timezone.now()
        place.save(update_fields=['retired_at'])
    return place


def reactivate_place(saver: AbstractBaseUser, place_id: int) -> Place:
    with transaction.atomic():
        place = Place.objects.select_for_update().filter(
            saver=saver, pk=place_id, retired_at__isnull=False,
        ).first()
        if place is None:
            raise PlaceNotFound
        place.retired_at = None
        place.save(update_fields=['retired_at'])
    return place
