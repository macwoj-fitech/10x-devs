from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AbstractBaseUser
from django.db import transaction
from django.db.models import Count, Max, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from ledger.models import Entry, Goal, Place, PlaceStatusEvent, Transaction
from ledger.money import split_fee_oldest_first, split_proportionally

# Typed entry times are Polish local time; the stored values are UTC instants.
ENTRY_TIME_ZONE = ZoneInfo('Europe/Warsaw')


@dataclass(frozen=True)
class Movement:
    place_id: int
    amount_minor: int


MovementKind = Literal['deposit', 'withdrawal']


def format_local_time(moment: datetime) -> str:
    """A stored instant as Polish local `dd-mm-yyyy hh:mm`, the format the time widget uses."""
    return moment.astimezone(ENTRY_TIME_ZONE).strftime('%d-%m-%Y %H:%M')


class DepositTimeInFuture(Exception):
    def __init__(self, now: datetime) -> None:
        super().__init__(now)
        self.now = now


class EntryTimeTooEarly(Exception):
    """The typed time is not after `bound`, the latest of every bound that applies."""

    def __init__(self, bound: datetime, reason: str) -> None:
        super().__init__(bound, reason)
        self.bound = bound
        # Reads after "Enter a time after <bound>: ", without a final period.
        self.reason = reason


class EntryTimeTaken(Exception):
    """A deposit and a withdrawal would share a minute in one place."""

    def __init__(self, at: datetime, existing_kind: MovementKind, place_name: str) -> None:
        super().__init__(at, existing_kind, place_name)
        self.at = at
        self.existing_kind = existing_kind
        self.place_name = place_name


def checked_entry_time(
    saver: AbstractBaseUser,
    places: Mapping[int, Mapping[int, MovementKind] | None],
    occurred_at: datetime,
    *,
    closing_goal_id: int | None = None,
    status_place_id: int | None = None,
) -> datetime:
    """Return the time an entry is stamped with. Call first inside transaction.atomic().

    `places` maps each place the entry touches to `{goal_id: kind}` for the movements it records
    there, or to None when the entry changes the place as a whole (interest, fee, retire). A time
    must be at least a minute later than every bound that applies:
    - the creation time of a goal the entry names;
    - the place's latest opened or reactivated event;
    - for a goal-and-place pair: the latest entry of that goal in that place, or the latest
      interest or fee of the place (those reshaped every goal in it);
    - for a whole place: the latest entry of any kind in that place;
    - with `closing_goal_id`: that open goal's creation time and its latest entry in any place;
    - with `status_place_id`: that place's last status event.
    The bounds are strict and include closed goals, so two entries in one scope never share a
    minute and their time order is their entry order. All bounds are collected and the latest one
    is reported, so the time the saver is told to beat is always enough for every bound.

    A deposit and a withdrawal in one place may not share a minute either, even for different
    goals (their order would then depend on recording order). That is EntryTimeTaken. It is judged
    after the bounds: a time at or before the latest bound is EntryTimeTooEarly, which already
    covers a same-goal clash, and the saver is told to move past it before the minute clash
    matters.

    The saver row is locked before anything else, so the reads below cannot miss a concurrent
    commit. Every entry writer takes it before its goal and place locks. Server time is cut to the
    minute like typed times, so an entry typed for the current minute is never refused.
    """
    get_user_model().objects.select_for_update().get(pk=saver.pk)
    now = timezone.now().replace(second=0, microsecond=0)
    if occurred_at > now:
        raise DepositTimeInFuture(now)

    bounds: list[tuple[datetime, str]] = []
    place_ids = set(places)
    if status_place_id is not None:
        place_ids.add(status_place_id)
    place_by_pk = {
        place.pk: place for place in Place.objects.filter(saver=saver, pk__in=place_ids)
    }
    goal_ids_named = {goal_id for kinds in places.values() if kinds for goal_id in kinds}
    named = {
        goal.pk: goal for goal in Goal.objects.filter(saver=saver, pk__in=goal_ids_named)
    }
    for goal in named.values():
        # Cut to the minute, as typed times are, so the entry needs the minute after creation.
        bounds.append((_created_minute(goal), f'{goal.name} was created then'))

    for place_pk, kinds in places.items():
        place = place_by_pk.get(place_pk)
        if place is None:
            continue
        latest_open = (
            PlaceStatusEvent.objects.filter(
                place=place,
                kind__in=(PlaceStatusEvent.Kind.OPENED, PlaceStatusEvent.Kind.REACTIVATED),
            )
            .order_by('-occurred_at', '-id')
            .first()
        )
        if latest_open is not None:
            verb = 'opened' if latest_open.kind == PlaceStatusEvent.Kind.OPENED else 'reactivated'
            bounds.append((latest_open.occurred_at, f'{place.name} was {verb} then'))
        in_place = Transaction.objects.filter(place=place).order_by()
        if kinds is None:
            latest = in_place.aggregate(latest=Max('occurred_at'))['latest']
            if latest is not None:
                bounds.append((latest, f'the latest entry in {place.name} is then'))
            continue
        latest = in_place.filter(
            kind__in=(Transaction.Kind.INTEREST, Transaction.Kind.FEE),
        ).aggregate(latest=Max('occurred_at'))['latest']
        if latest is not None:
            bounds.append((latest, f'the latest interest or fee in {place.name} is then'))
        for row in in_place.filter(goal_id__in=kinds).values('goal_id').annotate(
            latest=Max('occurred_at'),
        ):
            name = named[row['goal_id']].name if row['goal_id'] in named else 'the goal'
            bounds.append((row['latest'], f'the latest entry of {name} in {place.name} is then'))

    if closing_goal_id is not None:
        closing = Goal.objects.filter(
            saver=saver, pk=closing_goal_id, closed_at__isnull=True,
        ).first()
        if closing is not None:
            bounds.append((_created_minute(closing), f'{closing.name} was created then'))
            # By time, not recording order, so a back-dated entry recorded last does not move it.
            latest = Transaction.objects.filter(goal=closing).order_by().aggregate(
                latest=Max('occurred_at'),
            )['latest']
            if latest is not None:
                bounds.append((latest, f'the latest entry of {closing.name} is then'))
    if status_place_id is not None and status_place_id in place_by_pk:
        status_place = place_by_pk[status_place_id]
        last_event = PlaceStatusEvent.objects.filter(place=status_place).aggregate(
            latest=Max('occurred_at'),
        )['latest']
        if last_event is not None:
            bounds.append((last_event, f'the last status change of {status_place.name} is then'))

    if bounds:
        # max() keeps the first of equal bounds, so a tie names the more specific source.
        binding, reason = max(bounds, key=lambda bound: bound[0])
        if occurred_at <= binding:
            raise EntryTimeTooEarly(binding, reason)

    for place_pk in sorted(places):
        kinds = places[place_pk]
        place = place_by_pk.get(place_pk)
        if kinds is None or place is None:
            continue
        present = set(kinds.values())
        if len(present) == 2:
            # One request holds both kinds for this place, so both land on this minute.
            raise EntryTimeTaken(occurred_at, 'withdrawal', place.name)
        for kind in present:
            opposite: MovementKind = 'withdrawal' if kind == 'deposit' else 'deposit'
            if Transaction.objects.filter(
                place=place, kind=opposite, occurred_at=occurred_at,
            ).exists():
                raise EntryTimeTaken(occurred_at, opposite, place.name)
    return occurred_at


def _created_minute(goal: Goal) -> datetime:
    return goal.created_at.replace(second=0, microsecond=0)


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
    saver: AbstractBaseUser, name: str, created_at: datetime, *, message: str = '',
) -> Goal:
    with transaction.atomic():
        created = checked_entry_time(saver, {}, created_at)
        goal = Goal.objects.create(saver=saver, name=name, created_at=created)
        Entry.objects.create(
            saver=saver, kind=Entry.Kind.GOAL_OPENED, occurred_at=created, message=message,
            goal=goal,
        )
        return goal


def goals_with_balances(saver: AbstractBaseUser) -> list[Goal]:
    # Explicit: Django drops Meta.ordering from a grouped (aggregate) query.
    goals = (
        Goal.objects.filter(saver=saver, closed_at__isnull=True)
        .annotate(balance_minor=Coalesce(Sum('transactions__amount_minor'), Value(0)))
        .order_by('created_at', 'id')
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


def close_goal(
    saver: AbstractBaseUser, goal_id: int, occurred_at: datetime, *, message: str = '',
) -> Goal:
    with transaction.atomic():
        # Saver lock first (see checked_entry_time), then the goal, as the money writers do.
        closed_at = checked_entry_time(saver, {}, occurred_at, closing_goal_id=goal_id)
        goal = Goal.objects.select_for_update().filter(
            saver=saver, pk=goal_id, closed_at__isnull=True,
        ).first()
        if goal is None:
            raise GoalNotFound
        balance_minor, _ = _balance_and_count(goal)
        if balance_minor != 0:
            raise GoalNotEmpty(balance_minor)
        # Renaming frees the original name for reuse; the unique constraint stays as the backstop.
        base = f'{goal.name} (closed on {closed_at.astimezone(ENTRY_TIME_ZONE):%Y-%m-%d})'
        goal.name = _free_closed_name(saver, base)
        goal.closed_at = closed_at
        goal.save(update_fields=['name', 'closed_at'])
        Entry.objects.create(
            saver=saver, kind=Entry.Kind.GOAL_CLOSED, occurred_at=closed_at, message=message,
            goal=goal,
        )
    return goal


def apply_movements(
    saver: AbstractBaseUser,
    deposits: dict[int, Movement],
    withdrawals: dict[int, Movement],
    occurred_at: datetime,
    *,
    message: str = '',
) -> None:
    requested = set(deposits) | set(withdrawals)
    place_ids = {movement.place_id for movement in (*deposits.values(), *withdrawals.values())}
    kinds_by_place: dict[int, dict[int, MovementKind]] = {place_id: {} for place_id in place_ids}
    both_kinds: tuple[int, int] | None = None
    by_kind: list[tuple[MovementKind, dict[int, Movement]]] = [
        ('deposit', deposits), ('withdrawal', withdrawals),
    ]
    for movement_kind, kind_movements in by_kind:
        for goal_id, movement in kind_movements.items():
            kinds = kinds_by_place[movement.place_id]
            if goal_id in kinds:
                # The same goal both deposits and withdraws in one place, which a {goal: kind} map
                # cannot hold. It is a mixed-kind minute all the same; raised once the time is
                # checked, so the saver lock and the strict bounds come first.
                both_kinds = (goal_id, movement.place_id)
                continue
            kinds[goal_id] = movement_kind
    errors: dict[int, str] = {}
    with transaction.atomic():
        entry_time = checked_entry_time(saver, kinds_by_place, occurred_at)
        if both_kinds is not None:
            clash_place = Place.objects.filter(saver=saver, pk=both_kinds[1]).first()
            if clash_place is not None:
                raise EntryTimeTaken(entry_time, 'withdrawal', clash_place.name)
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

        # One entry per movement. Each is created on its own (bulk_create does not reliably
        # return ids on MariaDB), after the saver lock, so entry ids follow the recording order.
        rows = []
        for kind, movements, sign in (
            (Entry.Kind.DEPOSIT, deposits, 1),
            (Entry.Kind.WITHDRAWAL, withdrawals, -1),
        ):
            for goal_id, movement in movements.items():
                entry = Entry.objects.create(
                    saver=saver, kind=kind, occurred_at=entry_time, message=message,
                    goal_id=goal_id, place_id=movement.place_id,
                )
                rows.append(
                    Transaction(
                        entry=entry,
                        goal_id=goal_id,
                        kind=kind,
                        amount_minor=sign * movement.amount_minor,
                        place_id=movement.place_id,
                        occurred_at=entry_time,
                    ),
                )
        Transaction.objects.bulk_create(rows)


class InterestRejected(Exception):
    pass


def apply_interest(
    saver: AbstractBaseUser, place_id: int, amount_minor: int, occurred_at: datetime,
    *, message: str = '',
) -> Entry:
    if amount_minor <= 0:
        raise InterestRejected('Interest must be positive.')
    with transaction.atomic():
        entry_time = checked_entry_time(saver, {place_id: None}, occurred_at)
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
        entry = Entry.objects.create(
            saver=saver, kind=Entry.Kind.INTEREST, occurred_at=entry_time, message=message,
            place=place,
        )
        Transaction.objects.bulk_create(
            [
                Transaction(
                    entry=entry,
                    goal_id=goal.pk,
                    kind=Transaction.Kind.INTEREST,
                    amount_minor=share,
                    place=place,
                    occurred_at=entry_time,
                )
                for goal, share in zip(goals, shares, strict=True)
                if share > 0
            ],
        )
    return entry


class FeeRejected(Exception):
    pass


def apply_fee(
    saver: AbstractBaseUser, place_id: int, amount_minor: int, occurred_at: datetime,
    *, message: str = '',
) -> Entry:
    if amount_minor <= 0:
        raise FeeRejected('Fee must be positive.')
    with transaction.atomic():
        entry_time = checked_entry_time(saver, {place_id: None}, occurred_at)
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
        entry = Entry.objects.create(
            saver=saver, kind=Entry.Kind.FEE, occurred_at=entry_time, message=message,
            place=place,
        )
        Transaction.objects.bulk_create(
            [
                Transaction(
                    entry=entry,
                    goal_id=goal.pk,
                    kind=Transaction.Kind.FEE,
                    amount_minor=-take,
                    place=place,
                    occurred_at=entry_time,
                )
                for goal, take in zip(goals, takes, strict=True)
                if take > 0
            ],
        )
    return entry
