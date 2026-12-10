from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AbstractBaseUser
from django.db import transaction
from django.db.models import Count, Max, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from ledger.models import Goal, Place, PlaceStatusEvent, Transaction
from ledger.money import split_fee_oldest_first, split_proportionally

# Typed entry times are Polish local time; the stored values are UTC instants.
ENTRY_TIME_ZONE = ZoneInfo('Europe/Warsaw')


@dataclass(frozen=True)
class Movement:
    place_id: int
    amount_minor: int


class DepositTimeInFuture(Exception):
    pass


class EntryTimeTooEarly(Exception):
    pass


class GoalRejected(Exception):
    pass


def _entry_time(
    saver: AbstractBaseUser,
    places: dict[int, set[int] | None],
    occurred_at: datetime | None,
) -> datetime:
    """Return the time an entry is stamped with. Call first inside transaction.atomic().

    `places` maps each place the entry touches to the goals it changes there, or to None when the
    entry changes the place as a whole (interest, fee). A time may not be earlier than:
    - the place's latest opened or reactivated event;
    - for a goal-and-place pair: the latest entry of that goal in that place, or the latest
      interest or fee of the place (those reshaped every goal in it);
    - for a whole place: the latest entry of any kind in that place.
    The bounds are inclusive and include closed goals. The saver row is locked before anything
    else, so the reads below cannot miss a concurrent commit. Every entry writer takes it before
    its goal and place locks. Server time is cut to the minute like typed times, so an entry typed
    for the current minute is never refused.
    """
    get_user_model().objects.select_for_update().get(pk=saver.pk)
    now = timezone.now().replace(second=0, microsecond=0)
    if occurred_at is None:
        return now
    if occurred_at > now:
        raise DepositTimeInFuture
    for place in Place.objects.filter(saver=saver, pk__in=places):
        opened_or_reactivated = PlaceStatusEvent.objects.filter(
            place=place, kind__in=(PlaceStatusEvent.Kind.OPENED, PlaceStatusEvent.Kind.REACTIVATED),
        ).aggregate(latest=Max('occurred_at'))['latest']
        if opened_or_reactivated is not None and occurred_at < opened_or_reactivated:
            raise EntryTimeTooEarly(
                f'The time cannot be earlier than {place.name} was opened or reactivated.',
            )
        later = Transaction.objects.filter(place=place, occurred_at__gt=occurred_at)
        goal_ids = places[place.pk]
        if goal_ids is None:
            if later.exists():
                raise EntryTimeTooEarly(
                    f'The time cannot be earlier than the latest entry in {place.name}.',
                )
            continue
        if later.filter(kind__in=(Transaction.Kind.INTEREST, Transaction.Kind.FEE)).exists():
            raise EntryTimeTooEarly(
                f'The time cannot be earlier than the latest interest or fee in {place.name}.',
            )
        own = later.filter(goal_id__in=goal_ids).select_related('goal').order_by('goal_id').first()
        if own is not None:
            raise EntryTimeTooEarly(
                f'The time cannot be earlier than the latest entry of {own.goal.name} '
                f'in {place.name}.',
            )
    return occurred_at


def _entry_place(saver: AbstractBaseUser, place_id: int, rejected: type[Exception]) -> Place:
    place = Place.objects.select_for_update().filter(saver=saver, pk=place_id).first()
    if place is None:
        raise rejected('Unknown place.')
    if place.retired_at is not None:
        raise rejected(f'{place.name} is retired.')
    return place


def _place_balances(place: Place, goals: list[Goal]) -> list[int]:
    totals = {
        row['goal_id']: row['total']
        for row in Transaction.objects.filter(place=place, goal_id__in=[goal.pk for goal in goals])
        .order_by()
        .values('goal_id')
        .annotate(total=Sum('amount_minor'))
    }
    return [totals.get(goal.pk, 0) for goal in goals]


def create_goal(
    saver: AbstractBaseUser,
    name: str,
    starting_minor: int,
    place_id: int | None = None,
    occurred_at: datetime | None = None,
) -> Goal:
    with transaction.atomic():
        entry_time = _entry_time(
            saver, {place_id: set()} if place_id is not None else {}, occurred_at,
        )
        goal = Goal.objects.create(saver=saver, name=name)
        if starting_minor > 0:
            if place_id is None:
                raise GoalRejected('Choose a place for the starting amount.')
            place = Place.objects.select_for_update().filter(saver=saver, pk=place_id).first()
            if place is None:
                raise GoalRejected('Unknown place.')
            if place.retired_at is not None:
                raise GoalRejected(f'{place.name} is retired.')
            Transaction.objects.create(
                goal=goal,
                kind=Transaction.Kind.DEPOSIT,
                amount_minor=starting_minor,
                place=place,
                occurred_at=entry_time,
            )
    return goal


def goals_with_balances(saver: AbstractBaseUser) -> list[Goal]:
    goals = Goal.objects.filter(saver=saver, closed_at__isnull=True).annotate(
        balance_minor=Coalesce(Sum('transactions__amount_minor'), Value(0)),
    )
    return list(goals)


class MovementRejected(Exception):
    def __init__(self, errors: dict[int, str]) -> None:
        super().__init__(errors)
        self.errors = errors


class GoalNotFound(Exception):
    pass


class GoalNotEmpty(Exception):
    def __init__(self, balance_minor: int) -> None:
        super().__init__(balance_minor)
        self.balance_minor = balance_minor


def _balance_and_count(goal: Goal) -> tuple[int, int]:
    totals = Transaction.objects.filter(goal=goal).aggregate(
        balance=Coalesce(Sum('amount_minor'), Value(0)),
        count=Count('id'),
    )
    return totals['balance'], totals['count']


def goal_for_closing(saver: AbstractBaseUser, goal_id: int) -> tuple[Goal, int, int] | None:
    goal = Goal.objects.filter(saver=saver, pk=goal_id, closed_at__isnull=True).first()
    if goal is None:
        return None
    balance_minor, count = _balance_and_count(goal)
    return goal, balance_minor, count


def _free_closed_name(saver: AbstractBaseUser, base: str) -> str:
    candidate = base
    counter = 2
    while Goal.objects.filter(saver=saver, name__iexact=candidate).exists():
        candidate = f'{base} ({counter})'
        counter += 1
    return candidate


def close_goal(saver: AbstractBaseUser, goal_id: int, occurred_at: datetime | None = None) -> Goal:
    with transaction.atomic():
        # The saver lock comes first (see _entry_time), then the goal, as the money writers do.
        closed_at = _entry_time(saver, {}, occurred_at)
        goal = Goal.objects.select_for_update().filter(
            saver=saver, pk=goal_id, closed_at__isnull=True,
        ).first()
        if goal is None:
            raise GoalNotFound
        balance_minor, _ = _balance_and_count(goal)
        if balance_minor != 0:
            raise GoalNotEmpty(balance_minor)
        # The bound is the latest entry by time, not by recording order, so a back-dated entry
        # recorded last does not move it.
        latest = Transaction.objects.filter(goal=goal).aggregate(
            latest=Max('occurred_at'),
        )['latest']
        if latest is not None and closed_at < latest:
            raise EntryTimeTooEarly(
                f'The time cannot be earlier than the latest entry of {goal.name}.',
            )
        # Cut to the minute, as typed times are, so a goal can close in its creation minute.
        if closed_at < goal.created_at.replace(second=0, microsecond=0):
            raise EntryTimeTooEarly(
                f'The time cannot be earlier than {goal.name} was created.',
            )
        # Renaming frees the original name for reuse; the unique constraint stays as the backstop.
        base = f'{goal.name} (closed on {closed_at.astimezone(ENTRY_TIME_ZONE):%Y-%m-%d})'
        goal.name = _free_closed_name(saver, base)
        goal.closed_at = closed_at
        goal.save(update_fields=['name', 'closed_at'])
    return goal


def apply_movements(
    saver: AbstractBaseUser,
    deposits: dict[int, Movement],
    withdrawals: dict[int, Movement],
    occurred_at: datetime | None = None,
) -> None:
    requested = set(deposits) | set(withdrawals)
    place_ids = {movement.place_id for movement in (*deposits.values(), *withdrawals.values())}
    goals_by_place: dict[int, set[int] | None] = {place_id: set() for place_id in place_ids}
    for goal_id, movement in (*deposits.items(), *withdrawals.items()):
        goal_ids = goals_by_place[movement.place_id]
        assert goal_ids is not None
        goal_ids.add(goal_id)
    errors: dict[int, str] = {}
    with transaction.atomic():
        entry_time = _entry_time(saver, goals_by_place, occurred_at)
        # Goals then places, the same order retire_place takes them in.
        locked = Goal.objects.select_for_update().filter(
            saver=saver, pk__in=requested, closed_at__isnull=True,
        ).order_by('pk')
        found = {goal.pk for goal in locked}
        places = {
            place.pk: place
            for place in Place.objects.select_for_update().filter(
                saver=saver, pk__in=place_ids,
            ).order_by('pk')
        }
        for goal_id in requested - found:
            errors[goal_id] = 'Unknown goal.'

        for amounts in (deposits, withdrawals):
            for goal_id, movement in amounts.items():
                if goal_id not in found:
                    continue
                place = places.get(movement.place_id)
                if place is None:
                    errors.setdefault(goal_id, 'Unknown place.')
                elif place.retired_at is not None:
                    errors.setdefault(goal_id, f'{place.name} is retired.')
                if movement.amount_minor <= 0:
                    errors.setdefault(goal_id, 'Amount must be positive.')

        for goal_id, movement in withdrawals.items():
            place = places.get(movement.place_id)
            if goal_id not in found or place is None:
                continue
            balance = Transaction.objects.filter(goal_id=goal_id, place=place).aggregate(
                total=Coalesce(Sum('amount_minor'), Value(0)),
            )['total']
            if movement.amount_minor > balance:
                errors.setdefault(
                    goal_id, f"Withdrawal exceeds the goal's balance in {place.name}.",
                )

        if errors:
            raise MovementRejected(errors)

        Transaction.objects.bulk_create(
            [
                Transaction(
                    goal_id=goal_id,
                    kind=Transaction.Kind.DEPOSIT,
                    amount_minor=movement.amount_minor,
                    place_id=movement.place_id,
                    occurred_at=entry_time,
                )
                for goal_id, movement in deposits.items()
            ]
            + [
                Transaction(
                    goal_id=goal_id,
                    kind=Transaction.Kind.WITHDRAWAL,
                    amount_minor=-movement.amount_minor,
                    place_id=movement.place_id,
                    occurred_at=entry_time,
                )
                for goal_id, movement in withdrawals.items()
            ],
        )


class InterestRejected(Exception):
    pass


def apply_interest(
    saver: AbstractBaseUser, place_id: int, amount_minor: int, occurred_at: datetime | None = None,
) -> UUID:
    if amount_minor <= 0:
        raise InterestRejected('Interest must be positive.')
    with transaction.atomic():
        entry_time = _entry_time(saver, {place_id: None}, occurred_at)
        # Locks come first, so the balances read below cannot be stale against a concurrent write.
        # Goals then the place, the order retire_place takes them in.
        goals = list(
            Goal.objects.select_for_update().filter(
                saver=saver, closed_at__isnull=True,
            ).order_by('pk'),
        )
        place = _entry_place(saver, place_id, InterestRejected)
        balances = _place_balances(place, goals)
        if sum(balances) == 0:
            raise InterestRejected('No goal has a balance in this place to receive interest.')

        shares = split_proportionally(amount_minor, balances)
        entry_id = uuid4()
        Transaction.objects.bulk_create(
            [
                Transaction(
                    goal_id=goal.pk,
                    kind=Transaction.Kind.INTEREST,
                    amount_minor=share,
                    entry_id=entry_id,
                    place=place,
                    occurred_at=entry_time,
                )
                for goal, share in zip(goals, shares, strict=True)
                if share > 0
            ],
        )
    return entry_id


class FeeRejected(Exception):
    pass


def apply_fee(
    saver: AbstractBaseUser, place_id: int, amount_minor: int, occurred_at: datetime | None = None,
) -> UUID:
    if amount_minor <= 0:
        raise FeeRejected('Fee must be positive.')
    with transaction.atomic():
        entry_time = _entry_time(saver, {place_id: None}, occurred_at)
        # Lock in pk order, like the other paths, so lock acquisition cannot deadlock against them.
        # The split then runs oldest first, which is the fee rule's meaning of "oldest".
        locked = Goal.objects.select_for_update().filter(
            saver=saver, closed_at__isnull=True,
        ).order_by('pk')
        goals = sorted(locked, key=lambda goal: (goal.created_at, goal.pk))
        place = _entry_place(saver, place_id, FeeRejected)
        balances = _place_balances(place, goals)
        total = sum(balances)
        if total == 0:
            raise FeeRejected('There is no balance in this place to take a fee from.')
        if amount_minor > total:
            raise FeeRejected('The fee is more than the money in this place.')

        takes = split_fee_oldest_first(amount_minor, balances)
        entry_id = uuid4()
        Transaction.objects.bulk_create(
            [
                Transaction(
                    goal_id=goal.pk,
                    kind=Transaction.Kind.FEE,
                    amount_minor=-take,
                    entry_id=entry_id,
                    place=place,
                    occurred_at=entry_time,
                )
                for goal, take in zip(goals, takes, strict=True)
                if take > 0
            ],
        )
    return entry_id
