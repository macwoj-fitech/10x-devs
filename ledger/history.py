"""The account history as a pure read model: filter -> days -> lines and end-of-day summaries.

`build_history` follows the agreed history rules (see the goal-transaction-history plan):
independent filter axes, status filters by the status now, one line per receiving goal for an
interest or fee, only days with a shown line, and Goals / Places summaries that carry the
end-of-day balances. `history_json` writes the same days in the shape of the `history.json`
export. Nothing here knows about requests or HTML, and every read is scoped to the saver.

Status is the status now: which places and goals a mode shows is decided by their status now (a
place retired now is never shown as active). An active place shows its whole history.

The summaries list only what there is to show. A goal's block lists its place rows (its balance in a
shown place is not zero, or it had a money change there that day). Under `All` places only, an open
goal with no place row (created before the end of the day, not closed by then) gets one placeholder
row, `NO_PLACE` at zero; under any other place mode a goal with no row has no block. A place is
listed on every day it exists (opened by the end of the day, and active at the end of it or
retired, reactivated or opened during it), whatever it holds. `Total` exists only over 2 or more
rows, even when all are zero (so never over the placeholder); a summary with no rows is empty.
"""

import json
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from django.contrib.auth.models import AbstractBaseUser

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

# The place shown for an open goal that holds nothing (the page's "not applicable" dash).
NO_PLACE = '\u2014'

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
    """A goal's end-of-day balance per place row. `total_minor` is None unless 2+ rows.

    An open goal with nothing in any place has the one placeholder row (`NO_PLACE`, zero) under
    `All` places and no block at all under any other place mode.
    """

    goal_name: str
    places: tuple[PlaceBalance, ...]
    total_minor: int | None


@dataclass(frozen=True)
class PlaceSummary:
    """The Places summary rows of a day. `total_minor` is None unless there are 2 or more rows."""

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


def _open_at(goal: Goal, moment: datetime) -> bool:
    """True if the goal was created before `moment` and not yet closed at it."""
    return goal.created_at < moment and (goal.closed_at is None or goal.closed_at >= moment)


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
            keyed.append((
                (row.occurred_at, row.entry.pk, row.pk),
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

    result: list[HistoryDay] = []
    for day in sorted(lines_by_day, reverse=True):
        day_balances = balances[day]
        day_changed = changed[day]
        day_end = bounds[day][1]

        goal_rows: list[GoalSummaryRow] = []
        for goal in shown_goals:
            place_lines = tuple(
                PlaceBalance(place.name, day_balances.get((goal.pk, place.pk), 0))
                for place in shown_places
                if day_balances.get((goal.pk, place.pk), 0) != 0
                or (goal.pk, place.pk) in day_changed
            )
            if not place_lines:
                # Only under All places does an open goal that holds nothing get its one row.
                if history_filter.place_mode != 'all' or not _open_at(goal, day_end):
                    continue
                place_lines = (PlaceBalance(NO_PLACE, 0),)
            goal_total = (
                sum(line.amount_minor for line in place_lines) if len(place_lines) >= 2 else None
            )
            goal_rows.append(GoalSummaryRow(goal.name, place_lines, goal_total))

        place_rows: list[PlaceBalance] = []
        for place in shown_places:
            state = place_states[day].get(place.pk)
            if state is None or not (state.active or state.changed):
                continue
            value = sum(day_balances.get((goal.pk, place.pk), 0) for goal in shown_goals)
            place_rows.append(PlaceBalance(place.name, value))
        place_total = sum(row.amount_minor for row in place_rows) if len(place_rows) >= 2 else None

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
