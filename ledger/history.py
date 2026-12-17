"""The account history as a pure read model: filter -> days -> lines and end-of-day summaries.

`build_history` follows the agreed history rules (see the goal-transaction-history plan):
independent filter axes, status filters by the status now, one line per receiving goal for an
interest or fee, only days with a shown line, and Goals / Places summaries that carry the
end-of-day balances. `history_json` writes the same days in the shape of the `history.json`
export. Nothing here knows about requests or HTML, and every read is scoped to the saver.

Status is the status now, with one refinement for the active place modes. Which places a mode
shows is always decided by their status now (a place retired now is never shown as active). But
with `include_earlier_active_history` unticked, an active mode also drops a place's money and
place-action lines from before its latest opened/reactivated time, and counts the place in a
day's summaries only from the day that time falls on. Retired modes and "all" are unaffected.
"""

import json
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from django.contrib.auth.models import AbstractBaseUser
from django.db.models import Max

from ledger.goals import ENTRY_TIME_ZONE
from ledger.models import Entry, Goal, Place, PlaceStatusEvent, Transaction
from ledger.money import format_minor
from ledger.places import polish_day_bounds

PlaceMode = Literal['all', 'all_active', 'all_retired', 'select_active', 'select_retired']
GoalMode = Literal['all', 'all_open', 'all_closed', 'select_open', 'select_closed']
LineCategory = Literal['Money change', 'Goal action', 'Place action']
LineAction = Literal[
    'deposit', 'withdrawal', 'interest', 'fee', 'open', 'close', 'retire', 'reactivate',
]

_Pair = tuple[int, int]  # (goal id, place id)

# Entry kind values (see Entry.Kind) -> the action a history line shows.
_GOAL_ACTIONS: dict[str, LineAction] = {'goal_opened': 'open', 'goal_closed': 'close'}
_PLACE_ACTIONS: dict[str, LineAction] = {
    'place_opened': 'open',
    'place_retired': 'retire',
    'place_reactivated': 'reactivate',
}


@dataclass(frozen=True)
class HistoryFilter:
    """What the History page asks for. Dates are inclusive Polish-local days (None = no limit).

    A `select_*` mode names exactly one place or goal in `place_id` / `goal_id`; the other modes
    ignore the id. The three booleans gate which lines are shown; the summaries ignore them.

    `include_earlier_active_history` matters only for `all_active` and `select_active`. Unticked,
    a place's history starts at its latest opened or reactivated time (earlier periods, from
    before it was last retired, are left out, in the lines and in the summaries). Ticked, the
    whole history of the active places shows. Goal actions are never affected.
    """

    place_mode: PlaceMode = 'all'
    place_id: int | None = None
    goal_mode: GoalMode = 'all'
    goal_id: int | None = None
    date_from: date | None = None
    date_to: date | None = None
    place_actions: bool = True
    goal_actions: bool = True
    money_changes: bool = True
    include_earlier_active_history: bool = False


@dataclass(frozen=True)
class HistoryLine:
    """One shown action. `amount_minor` is unsigned and set only for money changes."""

    occurred_at: datetime
    category: LineCategory
    goal_name: str | None
    place_name: str | None
    action: LineAction
    amount_minor: int | None
    message: str


@dataclass(frozen=True)
class PlaceBalance:
    """A named balance: a place under a goal, or a place in the Places summary."""

    place_name: str
    amount_minor: int


@dataclass(frozen=True)
class GoalSummaryRow:
    """A goal's end-of-day balance per shown place. `total_minor` is None for a single place."""

    goal_name: str
    places: tuple[PlaceBalance, ...]
    total_minor: int | None


@dataclass(frozen=True)
class PlaceSummary:
    """The Places summary rows of a day. `total_minor` is None when one place is selected."""

    rows: tuple[PlaceBalance, ...]
    total_minor: int | None


@dataclass(frozen=True)
class HistoryDay:
    day: date
    lines: tuple[HistoryLine, ...]
    goal_summary: tuple[GoalSummaryRow, ...]
    place_summary: PlaceSummary


def _goal_passes(goal: Goal, history_filter: HistoryFilter) -> bool:
    mode = history_filter.goal_mode
    if mode.startswith('select_') and goal.pk != history_filter.goal_id:
        return False
    if mode.endswith('_open'):
        return goal.closed_at is None
    if mode.endswith('_closed'):
        return goal.closed_at is not None
    return True


def _place_passes(place: Place, history_filter: HistoryFilter) -> bool:
    mode = history_filter.place_mode
    if mode.startswith('select_') and place.pk != history_filter.place_id:
        return False
    if mode.endswith('_active'):
        return place.retired_at is None
    if mode.endswith('_retired'):
        return place.retired_at is not None
    return True


def _current_period_starts(
    place_ids: set[int], history_filter: HistoryFilter,
) -> dict[int, datetime]:
    """Each place's latest opened or reactivated time, when the active modes narrow to it.

    Empty (no narrowing) for every other mode, and when earlier active history is included.
    """
    narrows = (
        history_filter.place_mode in ('all_active', 'select_active')
        and not history_filter.include_earlier_active_history
    )
    if not narrows:
        return {}
    rows = (
        PlaceStatusEvent.objects.filter(
            place_id__in=place_ids,
            kind__in=(PlaceStatusEvent.Kind.OPENED, PlaceStatusEvent.Kind.REACTIVATED),
        )
        .order_by()
        .values('place_id')
        .annotate(latest=Max('occurred_at'))
    )
    return {row['place_id']: row['latest'] for row in rows}


def _local_day(moment: datetime) -> date:
    return moment.astimezone(ENTRY_TIME_ZONE).date()


def build_history(saver: AbstractBaseUser, history_filter: HistoryFilter) -> list[HistoryDay]:
    """The days with at least one shown line, newest first, each with both end-of-day summaries."""
    shown_goals = [
        goal for goal in Goal.objects.filter(saver=saver) if _goal_passes(goal, history_filter)
    ]
    shown_places = [
        place for place in Place.objects.filter(saver=saver) if _place_passes(place, history_filter)
    ]
    goal_ids = {goal.pk for goal in shown_goals}
    place_ids = {place.pk for place in shown_places}
    period_start = _current_period_starts(place_ids, history_filter)

    def in_current_period(place_id: int, occurred_at: datetime) -> bool:
        return place_id not in period_start or occurred_at >= period_start[place_id]

    range_start = (
        polish_day_bounds(history_filter.date_from)[0] if history_filter.date_from else None
    )
    range_end = polish_day_bounds(history_filter.date_to)[1] if history_filter.date_to else None
    in_range: dict[str, datetime] = {}
    if range_start is not None:
        in_range['occurred_at__gte'] = range_start
    if range_end is not None:
        in_range['occurred_at__lt'] = range_end

    keyed: list[tuple[tuple[datetime, int, int], HistoryLine]] = []
    if history_filter.money_changes:
        rows = Transaction.objects.filter(
            goal__saver=saver, goal_id__in=goal_ids, place_id__in=place_ids, **in_range,
        ).select_related('entry', 'goal', 'place')
        for row in rows:
            if not in_current_period(row.place_id, row.occurred_at):
                continue
            keyed.append((
                (row.occurred_at, row.entry_id, row.pk),
                HistoryLine(
                    occurred_at=row.occurred_at,
                    category='Money change',
                    goal_name=row.goal.name,
                    place_name=row.place.name,
                    action=row.kind,
                    amount_minor=abs(row.amount_minor),
                    message=row.entry.message,
                ),
            ))
    if history_filter.goal_actions:
        goal_entries = Entry.objects.filter(
            saver=saver, kind__in=list(_GOAL_ACTIONS), goal_id__in=goal_ids, **in_range,
        ).select_related('goal')
        for entry in goal_entries:
            keyed.append((
                (entry.occurred_at, entry.pk, 0),
                HistoryLine(
                    occurred_at=entry.occurred_at,
                    category='Goal action',
                    goal_name=entry.goal.name,
                    place_name=None,
                    action=_GOAL_ACTIONS[entry.kind],
                    amount_minor=None,
                    message=entry.message,
                ),
            ))
    if history_filter.place_actions:
        place_entries = Entry.objects.filter(
            saver=saver, kind__in=list(_PLACE_ACTIONS), place_id__in=place_ids, **in_range,
        ).select_related('place')
        for entry in place_entries:
            if not in_current_period(entry.place_id, entry.occurred_at):
                continue
            keyed.append((
                (entry.occurred_at, entry.pk, 0),
                HistoryLine(
                    occurred_at=entry.occurred_at,
                    category='Place action',
                    goal_name=None,
                    place_name=entry.place.name,
                    action=_PLACE_ACTIONS[entry.kind],
                    amount_minor=None,
                    message=entry.message,
                ),
            ))
    if not keyed:
        return []

    keyed.sort(key=lambda pair: pair[0], reverse=True)
    lines_by_day: dict[date, list[HistoryLine]] = {}
    for _, line in keyed:
        lines_by_day.setdefault(_local_day(line.occurred_at), []).append(line)

    days_ascending = sorted(lines_by_day)
    bounds = {day: polish_day_bounds(day) for day in days_ascending}
    balances, changed = _end_of_day_balances(saver, days_ascending, bounds)
    place_states = _place_states(saver, days_ascending, bounds)

    single_place = history_filter.place_mode.startswith('select_')
    single_goal = history_filter.goal_mode.startswith('select_')
    result: list[HistoryDay] = []
    for day in sorted(lines_by_day, reverse=True):
        start, end = bounds[day]
        day_balances = balances[day]
        day_changed = changed[day]
        # A place whose current period has not begun by the end of the day is not shown that day.
        day_places = [
            place for place in shown_places
            if place.pk not in period_start or period_start[place.pk] < end
        ]

        goal_rows: list[GoalSummaryRow] = []
        for goal in shown_goals:
            if goal.created_at >= end or (goal.closed_at is not None and goal.closed_at < start):
                continue
            place_lines = tuple(
                PlaceBalance(place.name, day_balances.get((goal.pk, place.pk), 0))
                for place in day_places
                if day_balances.get((goal.pk, place.pk), 0) != 0
                or (goal.pk, place.pk) in day_changed
            )
            if single_place and not place_lines:
                continue
            total = None if single_place else sum(line.amount_minor for line in place_lines)
            goal_rows.append(GoalSummaryRow(goal.name, place_lines, total))

        place_rows: list[PlaceBalance] = []
        for place in day_places:
            state = place_states[day].get(place.pk)
            if state is None or not (state.active or state.changed):
                continue
            if single_goal and all(
                day_balances.get((goal.pk, place.pk), 0) == 0
                and (goal.pk, place.pk) not in day_changed
                for goal in shown_goals
            ):
                continue
            value = sum(day_balances.get((goal.pk, place.pk), 0) for goal in shown_goals)
            place_rows.append(PlaceBalance(place.name, value))
        place_total = None if single_place else sum(row.amount_minor for row in place_rows)

        result.append(HistoryDay(
            day=day,
            lines=tuple(lines_by_day[day]),
            goal_summary=tuple(goal_rows),
            place_summary=PlaceSummary(tuple(place_rows), place_total),
        ))
    return result


def _end_of_day_balances(
    saver: AbstractBaseUser,
    days: list[date],
    bounds: dict[date, tuple[datetime, datetime]],
) -> tuple[dict[date, dict[_Pair, int]], dict[date, set[_Pair]]]:
    """Each day's end balances per (goal, place), and the pairs with a money change that day.

    One ordered pass over the saver's transactions up to the end of the latest day. Every goal
    counts, closed ones too, so a place's value is the sum of the balances of the goals asked for.
    """
    rows = (
        Transaction.objects.filter(goal__saver=saver, occurred_at__lt=bounds[days[-1]][1])
        .order_by('occurred_at', 'id')
        .values_list('goal_id', 'place_id', 'occurred_at', 'amount_minor')
    )
    running: dict[_Pair, int] = {}
    balances: dict[date, dict[_Pair, int]] = {}
    changed: dict[date, set[_Pair]] = {day: set() for day in days}
    index = 0
    for goal_id, place_id, occurred_at, amount_minor in rows:
        # The query stops before the latest day's end, so a day always remains here.
        while occurred_at >= bounds[days[index]][1]:
            balances[days[index]] = dict(running)
            index += 1
        if occurred_at >= bounds[days[index]][0]:
            changed[days[index]].add((goal_id, place_id))
        running[(goal_id, place_id)] = running.get((goal_id, place_id), 0) + amount_minor
    for day in days[index:]:
        balances[day] = dict(running)
    return balances, changed


@dataclass(frozen=True)
class _PlaceState:
    active: bool  # not retired at the end of the day
    changed: bool  # opened, retired or reactivated during the day


def _place_states(
    saver: AbstractBaseUser,
    days: list[date],
    bounds: dict[date, tuple[datetime, datetime]],
) -> dict[date, dict[int, _PlaceState]]:
    """The places opened before the end of each day, with their status at that moment."""
    events: dict[int, list[tuple[str, datetime]]] = {}
    rows = (
        PlaceStatusEvent.objects.filter(place__saver=saver, occurred_at__lt=bounds[days[-1]][1])
        .order_by('occurred_at', 'id')
        .values_list('place_id', 'kind', 'occurred_at')
    )
    for place_id, kind, occurred_at in rows:
        events.setdefault(place_id, []).append((kind, occurred_at))

    states: dict[date, dict[int, _PlaceState]] = {}
    for day in days:
        start, end = bounds[day]
        day_states: dict[int, _PlaceState] = {}
        for place_id, place_events in events.items():
            until_end = [(kind, at) for kind, at in place_events if at < end]
            if not any(kind == PlaceStatusEvent.Kind.OPENED for kind, _ in until_end):
                continue
            day_states[place_id] = _PlaceState(
                active=until_end[-1][0] != PlaceStatusEvent.Kind.RETIRED,
                changed=any(at >= start for _, at in until_end),
            )
        states[day] = day_states
    return states


class _Token:
    """Pre-formatted JSON text, so a number is written exactly as given (never via a float)."""

    def __init__(self, text: str) -> None:
        self.text = text


def _number(minor_units: int) -> _Token:
    return _Token(format_minor(minor_units))


def _line_json(line: HistoryLine) -> dict[str, object]:
    local = line.occurred_at.astimezone(ENTRY_TIME_ZONE)
    if line.category == 'Money change':
        assert line.goal_name is not None
        assert line.place_name is not None
        assert line.amount_minor is not None
        body: dict[str, object] = {
            line.goal_name: {
                line.place_name: {
                    line.action: {format_minor(line.amount_minor): line.message},
                },
            },
        }
    elif line.category == 'Goal action':
        assert line.goal_name is not None
        body = {line.goal_name: {line.action: line.message}}
    else:
        assert line.place_name is not None
        body = {line.place_name: {line.action: line.message}}
    return {f'{local:%H-%M}': {line.category: body}}


def _day_json(day: HistoryDay) -> dict[str, object]:
    goal_summary: list[object] = []
    for goal_row in day.goal_summary:
        entries: list[object] = [
            {balance.place_name: _number(balance.amount_minor)} for balance in goal_row.places
        ]
        if goal_row.total_minor is not None:
            entries.append({'Total': _number(goal_row.total_minor)})
        goal_summary.append({goal_row.goal_name: entries})
    place_summary: list[object] = [
        {balance.place_name: _number(balance.amount_minor)} for balance in day.place_summary.rows
    ]
    if day.place_summary.total_minor is not None:
        place_summary.append({'Total': _number(day.place_summary.total_minor)})
    items: list[object] = [_line_json(line) for line in day.lines]
    items.append({'Goals balance summary': goal_summary})
    items.append({'Places balance summary': place_summary})
    return {f'{day.day:%d-%m-%Y}': items}


def _encode(value: object, depth: int = 0) -> str:
    if isinstance(value, _Token):
        return value.text
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    inner = '    ' * (depth + 1)
    outer = '    ' * depth
    if isinstance(value, dict):
        if not value:
            return '{}'
        members = [
            f'{inner}{json.dumps(key, ensure_ascii=False)}: {_encode(item, depth + 1)}'
            for key, item in value.items()
        ]
        return '{\n' + ',\n'.join(members) + f'\n{outer}}}'
    if isinstance(value, list):
        if not value:
            return '[]'
        elements = [f'{inner}{_encode(item, depth + 1)}' for item in value]
        return '[\n' + ',\n'.join(elements) + f'\n{outer}]'
    raise TypeError(f'Cannot encode {type(value).__name__} as history JSON.')


def history_json(days: list[HistoryDay]) -> str:
    """The days as the `history.json` export: UTF-8 text, balances as exact two-decimal numbers."""
    return _encode([_day_json(day) for day in days])
