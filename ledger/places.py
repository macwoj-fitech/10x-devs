from datetime import date, datetime, time, timedelta

from django.contrib.auth.models import AbstractBaseUser
from django.db import transaction
from django.db.models import Max, Min, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from ledger.goals import ENTRY_TIME_ZONE, EntryTimeTooEarly, checked_entry_time
from ledger.models import Goal, Place, PlaceStatusEvent, Transaction


class PlaceNotFound(Exception):
    pass


class PlaceNotEmpty(Exception):
    def __init__(self, total_minor: int) -> None:
        super().__init__(total_minor)
        self.total_minor = total_minor


def _require_after_last_event(place: Place, occurred_at: datetime) -> None:
    latest = PlaceStatusEvent.objects.filter(place=place).aggregate(
        latest=Max('occurred_at'),
    )['latest']
    if latest is not None and occurred_at <= latest:
        raise EntryTimeTooEarly(
            f'The time must be later than the last status change of {place.name}.',
        )


def create_place(saver: AbstractBaseUser, name: str, occurred_at: datetime) -> Place:
    with transaction.atomic():
        entry_time = checked_entry_time(saver, {}, occurred_at)
        place = Place.objects.create(saver=saver, name=name)
        PlaceStatusEvent.objects.create(
            place=place, kind=PlaceStatusEvent.Kind.OPENED, occurred_at=entry_time,
        )
    return place


def places_with_totals(saver: AbstractBaseUser) -> list[Place]:
    places = Place.objects.filter(saver=saver).annotate(
        total_minor=Coalesce(Sum('transactions__amount_minor'), Value(0)),
    )
    return list(places)


def active_places(saver: AbstractBaseUser) -> list[Place]:
    return list(Place.objects.filter(saver=saver, retired_at__isnull=True))


def place_for_status_change(
    saver: AbstractBaseUser, place_id: int, *, retiring: bool,
) -> tuple[Place, int] | None:
    """The place and its current total, if it can be retired (active) or reactivated (retired)."""
    place = Place.objects.filter(
        saver=saver, pk=place_id, retired_at__isnull=retiring,
    ).first()
    if place is None:
        return None
    total = Transaction.objects.filter(place=place).aggregate(
        total=Coalesce(Sum('amount_minor'), Value(0)),
    )['total']
    return place, total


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


def polish_today() -> date:
    return timezone.now().astimezone(ENTRY_TIME_ZONE).date()


def polish_day_bounds(day: date) -> tuple[datetime, datetime]:
    """The half-open instant range of a Polish-local calendar day."""
    start = datetime.combine(day, time.min, tzinfo=ENTRY_TIME_ZONE)
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=ENTRY_TIME_ZONE)
    return start, end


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


def retire_place(saver: AbstractBaseUser, place_id: int, occurred_at: datetime) -> Place:
    with transaction.atomic():
        # The saver lock comes first (see checked_entry_time), then the goals in pk order and the
        # place, the same order the money writers take them in, so the retire-at-zero check cannot
        # race a concurrent deposit under REPEATABLE-READ.
        entry_time = checked_entry_time(saver, {place_id: None}, occurred_at)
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
        _require_after_last_event(place, entry_time)
        place.retired_at = entry_time
        place.save(update_fields=['retired_at'])
        PlaceStatusEvent.objects.create(
            place=place, kind=PlaceStatusEvent.Kind.RETIRED, occurred_at=entry_time,
        )
    return place


def reactivate_place(saver: AbstractBaseUser, place_id: int, occurred_at: datetime) -> Place:
    with transaction.atomic():
        entry_time = checked_entry_time(saver, {}, occurred_at)
        place = Place.objects.select_for_update().filter(
            saver=saver, pk=place_id, retired_at__isnull=False,
        ).first()
        if place is None:
            raise PlaceNotFound
        _require_after_last_event(place, entry_time)
        place.retired_at = None
        place.save(update_fields=['retired_at'])
        PlaceStatusEvent.objects.create(
            place=place, kind=PlaceStatusEvent.Kind.REACTIVATED, occurred_at=entry_time,
        )
    return place
