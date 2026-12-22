# History summaries: what they contain

Every day in the History page and in the downloaded `history.json` ends with two summaries: **Goals balance
summary** and **Places balance summary**. This document says exactly what goes into them, in every scenario.

Source of truth: [ledger/history.py](../../ledger/history.py) (`build_history`, `_end_of_day_balances`,
`_place_states`, `history_json`). The page ([ledger/views.py](../../ledger/views.py) `history_day_context`) and the
file both render from the same `HistoryDay` structure, so they always carry the same numbers. Original rules:
[goal-transaction-history plan](../archive/2026-12-14-goal-transaction-history/plan.md), simplified by
[form-input-helpers](../changes/form-input-helpers/frame.md) (S-16). Pinned by
[ledger/tests/test_history.py](../../ledger/tests/test_history.py).

## 1. The basics

- A summary is a **snapshot of balances at the end of a Polish-local day** (Europe/Warsaw, midnight to midnight),
  not a sum of that day's lines.
- Summaries exist **only for days that have at least one shown line**. A day with nothing shown gets no group and
  no summary. No lines at all gives an empty history (`[]` in the file, "No history matches these filters." on the
  page).
- A summary **lists only what there is to show**. A summary with no rows is empty (`No goals to show.` /
  `No places to show.` on the page, `[]` in the file) and has no `Total`. A day can survive only because of a goal
  action while both summaries are empty (for example `All retired` for a saver with no retired place).
- Balances are derived from `Transaction.amount_minor`: a running sum over **all** of the saver's transactions up
  to the end of the day. The date range and the three category boxes do not cut it (see section 4).
- Amounts are shown as exact two-decimal numbers (`1100.00`), built from integer minor units, never from floats.
  They can be zero but a shown balance is never negative.
- Every goal and place is named **as it is now**, not as it was on that day. A goal closed later shows up in
  earlier days as `goal 3 (closed on 2025-01-10)`.
- Everything is scoped to the logged-in saver. Another saver's data never appears.
- Order: goals and places are listed oldest first (`created_at`, then `id`).
- `Total` appears **only when a block lists 2 or more rows** (a goal block, or the Places summary), whatever the
  filter and even when every row is `0.00`. A single row never gets a `Total`.

## 2. Goals balance summary

One block per goal that has something to show. Each block lists that goal's balance per place, then a total when
it lists 2 or more places. Under `All` places only, an open goal that holds nothing gets one placeholder row
(`—`, `0.00`).

### Which goals get a block (day D)

A goal passes the **goal filter** (status now, see section 4) and has **at least one place row**, or, under `All`
places only, is **open on D** and gets the placeholder. Open on D means created before the end of D and not closed
by the end of D, so a goal not yet created, or closed on D or earlier, never gets the placeholder. A goal closed on D
that changed a place on D still shows, through its real rows.

### Which place rows a goal block carries

Candidate places are the places that pass the **place filter**. For each one the row `place name: amount` appears
when **either**:

1. the goal's balance in that place at the end of D is **not zero**, or
2. the goal had a **money change in that place during D** (deposit, withdrawal, or an interest or fee share),
   even if the balance ended at zero. A goal whose interest or fee share is zero gets no transaction, so it has no
   change.

So on the day a goal drops to `0.00` in a place the row is `place A: 0.00`, and from the next day it is gone.
Condition 2 looks at *all* of the day's money changes, whether or not the Money change box is ticked.

### The placeholder row

When an open goal has no place row on D, and `Show places` is `All`, its block is one row: place `—` (the page's
"not applicable" dash), amount `0.00`. It covers a fresh goal (from its creation day) and a goal emptied on an
earlier day (from the day after). One row, so it never has a `Total`. In the file it is
`{"goal": [{"—": 0.00}]}`. Under `All active now`, `All retired now` and every `Select ...` place mode there is no
placeholder: a goal with no row is left out, so `All retired now` can leave both summaries empty. A goal filter does
not change this (a selected goal gets the placeholder under `All` places).

### Total

The placeholder is a single row, so it has no `Total`.

| Rows in the block | Total line |
| --- | --- |
| 2 or more (any place filter, also when all are `0.00`) | bold `Total` = sum of the rows in this block |
| 1 (for example one place selected, or the placeholder) | **no Total** |

### Special cases

| Scenario | What happens |
| --- | --- |
| Open goal holds nothing in every shown place and did not change any of them that day: just created, or emptied on an earlier day, or its money sits only in places the place filter hides | under `All` places: one `—` / `0.00` row, no `Total`; under any other place mode: **left out entirely** (no block, no `Total`) |
| Goal closed on D or earlier with no change on D | **left out entirely**, under every place mode |
| Goal deposited and withdrew everything the same day in two places | `place A: 0.00`, `place B: 0.00` and a bold `Total: 0.00`; from the next day the `—` / `0.00` placeholder (under `All` places) |
| Same, in one place only | `place A: 0.00` and no Total; from the next day the `—` / `0.00` placeholder (under `All` places) |
| Goal closed on D | listed on D only if it changed a place that day (its rows are zero, because closing needs a zero balance); gone on D+1 |
| One place selected and it does not exist on D (not yet opened, or already retired, section 3) | no goal blocks at all (`[]`) |

On the page the goal name appears on the first row of its block only; `Total` rows are styled as totals. In the file
each block is `{"goal name": [{"place A": 1100.00}, {"place B": 505.00}, {"Total": 1605.00}]}`.

## 3. Places balance summary

One row per place that exists on the day, each holding the **sum of the shown goals' balances** in that place at the
end of D, then a total when there are 2 or more rows.

### Which places get a row (day D)

A place passes the **place filter** and **exists on D**, whatever it holds. It exists from the day it was opened,
is still listed on the day it is retired, and is not listed after that:

| The place on D | Result |
| --- | --- |
| Opened by the end of D, and active at the end of D (opened, or reactivated, and not retired) | **listed**, even at `0.00` |
| Opened on D | **listed** (at `0.00` unless money moved) |
| Retired during D | **listed** (at `0.00`, since retiring needs an empty place) |
| Not yet opened at the end of D, or retired before D | **left out** |

A place retired before D and reactivated by the end of D counts as active, so it is listed again. This holds under
every place mode: `All retired` lists a place retired now from its opening day to its retiring day, not after.

### The value of a row

Sum of the end-of-day balances, in that place, of **the goals that pass the goal filter**:

- **All goals / all open / all closed:** the sum over the shown goals. Because of the status-now rule (section 4),
  `All open` leaves out the balances of goals that are closed now, even for a day when they still held money.
- **One goal selected:** only that goal's balance in the place. Places that goal never touched are still listed,
  at `0.00`.

### Total

| Rows in the summary | Total line |
| --- | --- |
| 2 or more (any place filter, also when all are `0.00`) | bold `Total` = sum of the listed place rows |
| 1 (for example one place selected) | **no Total** |
| 0 | the summary is empty (`No places to show.` / `[]`) |

On the page and in the file the rows look like `{"place A": 1200.00}, {"place B": 757.50}, {"Total": 1957.50}`.

## 4. What does and does not change a summary

| Control | Effect on summaries |
| --- | --- |
| Show goals (All / All open now / All closed now / Select open now / Select closed now) | **Yes.** Chooses which goals have blocks and which balances add into a place value |
| Show places (All / All active now / All retired now / Select active now / Select retired now) | **Yes.** Chooses which places are listed; selecting one leaves at most one row per block, so no `Total` |
| Places actions / Goals actions / Money change boxes | **No.** They only decide which lines (and therefore which days) are shown |
| Date from / Date to | Only chooses **which days** have a summary. Balances carry in from before the range, so the first day of a range shows full balances, not just the range's changes |

The Download button uses the same query as the page, so the file contains exactly the days and summaries on screen.
An active place always shows its whole history; `Date from` is the way to start later.

### Status is the status now

Filters use the *current* status of a goal or place, never its status on day D, on **every** day shown (the
drop-down options say "now"):

- A goal closed now is not shown under `All open now` or `Select open now`, on any day, even on days before it
  closed. Its balance on those days is not counted in a place value, so the summary can be lower than what the bank
  held. Example: goal 1 is open and holds 202.00 in place A; goal 2, closed on 10-01, held 303.00 in place A on
  05-01. On 05-01 the bank held 505.00 in place A, but under `All open now` goal 2 is left out and place A shows
  202.00. Use `All` or `All closed now` to see it.
- The same happens to places: a place retired now is never shown under `All active now` / `Select active now`, on
  any day, so its balances are missing from the goal blocks and their totals. A place active now is never shown
  under the retired modes.
- A `Select ...` mode whose chosen goal or place has the wrong status (or no id) shows nothing.

## 5. Scenarios at a glance

| # | Scenario | Goals summary | Places summary |
| --- | --- | --- | --- |
| 1 | All goals, all places, normal day | Per goal: each place with a balance or change, plus `Total` when the block has 2 or more rows | Every place that exists, plus `Total` when 2 or more |
| 2 | Goal drops to zero in a place on D | `place: 0.00` on D, then `—` / `0.00` from D+1 under `All` places (nothing under another place mode) | the place still listed (it exists) |
| 3 | Goal created, no money yet | under `All` places: `—` / `0.00`, no `Total`, from its creation day; under another place mode the goal is left out (its open line still shows) | no effect |
| 4 | Goal closed on D | listed on D only if it changed a place that day, gone from D+1; with no change it is left out (also under `All` places) | no effect |
| 5 | Place retired on D | on D a goal gets a `place: 0.00` row only if it changed that place on D; from D+1 the place has no row | place listed on D at `0.00`, gone from D+1 |
| 6 | Place reactivated | row returns when balance is non-zero or changed | place listed again from the reactivation day |
| 7 | Place opened on D | goal rows appear once money moves | listed on D at `0.00` |
| 8 | One place selected | only goals with a row for it, **no Total** | only that place (while it exists), **no Total** |
| 9 | One goal selected | only that goal's block (if it has a row) | every place that exists on D, at that goal's balance (`0.00` for places it never touched), plus `Total` when 2 or more |
| 10 | All retired places (retired now) | a goal shows the retired places where it held money or changed that day; a goal with no such row is left out | the places retired now, from their opening day to their retiring day, at the balances held; for a saver with no retired place both summaries are empty, with no `Total` |
| 11 | Date range set | balances carry in from before the range | same |
| 12 | Category boxes unticked | unchanged (but days with no shown line vanish) | unchanged |
| 13 | Interest / fee on D | goals that received a share count it as a change; balance includes the share | the place's value includes it |
| 14 | Day with only goal actions and nothing to list under the place filter | empty (`No goals to show.` / `[]`) | empty (`No places to show.` / `[]`) |
| 15 | No shown lines in the filter | no days, no summaries | no days, no summaries |
| 16 | Goal or place has a Polish name or quotes | names kept readable in the file, quotes escaped | same |

Rows 5 and 13 deserve a note: an interest or fee entry writes one transaction per receiving goal, and goals whose
share is zero get no transaction. So a zero-share goal has no "change" that day (see "Which place rows a goal block carries" in section 2).

## 6. Format: page versus file

| Item | Page | `history.json` |
| --- | --- | --- |
| Day heading | `DD-MM-YYYY` | key `"DD-MM-YYYY"` |
| Summary position | after the day's lines | last two items of the day's list: `Goals balance summary`, `Places balance summary` |
| Summary amounts | two decimals in a table cell | numeric token, e.g. `1100.00` (never `1100.0`, never quoted) |
| Line amounts | table cell | **string** key, e.g. `"100.00"` (not part of the summaries) |
| Totals | row with `Place: Total`, styled | `{"Total": 1605.00}` |
| Empty goals summary | `No goals to show.` | `[]` |
| Empty places summary | `No places to show.` | `[]` |
| Download name | | `<username>-history-DD-MM-YYYY.json` (today, Polish time) |

Example of one day's summaries in the file (all goals, all places; goal 3 was closed on an earlier day, so it has no
block; goal 4 is open and holds nothing, so it has the placeholder):

```json
{"Goals balance summary": [
    {"goal 1": [{"place A": 1100.00}, {"place B": 505.00}, {"Total": 1605.00}]},
    {"goal 2": [{"place A": 100.00}, {"place B": 252.50}, {"Total": 352.50}]},
    {"goal 4": [{"—": 0.00}]}
]},
{"Places balance summary": [
    {"place A": 1200.00}, {"place B": 757.50}, {"place C": 0.00}, {"Total": 1957.50}
]}
```

With one place selected the same day reads (one row each, so no `Total`):

```json
{"Goals balance summary": [
    {"goal 1": [{"place A": 1100.00}]},
    {"goal 2": [{"place A": 100.00}]}
]},
{"Places balance summary": [{"place A": 1200.00}]}
```

With nothing to list (for example `All retired now` for a saver with no retired place) both summaries are empty:

```json
{"Goals balance summary": []},
{"Places balance summary": []}
```
