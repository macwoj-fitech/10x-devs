# History summaries: what they contain

Every day in the History page and in the downloaded `history.json` ends with two summaries: **Goals balance
summary** and **Places balance summary**. This document says exactly what goes into them, in every scenario.

Source of truth: [ledger/history.py](../../ledger/history.py) (`build_history`, `_end_of_day_balances`,
`_place_states`, `history_json`). The page ([ledger/views.py](../../ledger/views.py) `history_day_context`) and the
file both render from the same `HistoryDay` structure, so they always carry the same numbers. Agreed rules:
[goal-transaction-history plan](../changes/goal-transaction-history/plan.md). Pinned by
[ledger/tests/test_history.py](../../ledger/tests/test_history.py). A hand-made example file is
[history.json](../../history.json).

## 1. The basics

- A summary is a **snapshot of balances at the end of a Polish-local day** (Europe/Warsaw, midnight to midnight),
  not a sum of that day's lines.
- Summaries exist **only for days that have at least one shown line**. A day with nothing shown gets no group and
  no summary. No lines at all gives an empty history (`[]` in the file, "No history matches these filters." on the
  page).
- Balances are derived from `Transaction.amount_minor`: a running sum over **all** of the saver's transactions up
  to the end of the day. The date range and the three category boxes do not cut it (see section 4).
- Amounts are shown as exact two-decimal numbers (`1100.00`), built from integer minor units, never from floats.
  They can be zero but a shown balance is never negative.
- Every goal and place is named **as it is now**, not as it was on that day. A goal closed later shows up in
  earlier days as `goal 3 (closed on 2025-01-10)`.
- Everything is scoped to the logged-in saver. Another saver's data never appears.
- Order: goals and places are listed oldest first (`created_at`, then `id`).

## 2. Goals balance summary

One block per goal. Each block lists that goal's balance per place, then optionally a total.

### Which goals get a block (day D)

A goal passes the **goal filter** (status now, see section 3) and:

| Condition | Result |
| --- | --- |
| Created before the end of D | candidate (a goal created later is not in D's summary) |
| Closed before the start of D | **left out** (it is gone from the day after it closed) |
| Closed during D | **included** (it is still listed on its closing day) |
| Open now | included from its creation day on |

In addition, when exactly **one place is selected**, a goal with no line for that place is left out (see below).

### Which place lines a goal block carries

Candidate places are the shown places that are visible that day (section 3 and 5). For each such place the line
`place name: amount` appears when **either**:

1. the goal's balance in that place at the end of D is **not zero**, or
2. the goal had a **money change in that place during D** (deposit, withdrawal, interest or fee), even if the
   balance ended at zero.

So on the day a goal drops to `0.00` in a place the line is `place A: 0.00`, and from the next day it is gone.
Condition 2 looks at *all* of the day's money changes, whether or not the Money change box is ticked.

### Total

| Place filter | Total line |
| --- | --- |
| All places, All active, All retired (several places) | `Total` = sum of the place lines in this block |
| One place selected (`Select active` / `Select retired`) | **no Total** |

### Special cases

| Scenario | What the block shows |
| --- | --- |
| Goal holds nothing (zero balance) in every shown place and did not change any of them that day: just created, or emptied on an earlier day, or only retired places are shown (`All retired`) | several places: only `Total: 0.00`; one place selected: the goal is **left out** |
| Goal deposited and withdrew everything the same day | `place A: 0.00` (plus `Total: 0.00` with several places); from the next day it falls under the row above |
| Goal closed on D | listed on D with its balances (zero, because closing needs a zero balance), gone on D+1 |
| One place selected and it is not yet visible on D (section 5) | no goal blocks at all (`[]`) |
| A fee takes a goal's whole balance in a place (e.g. place A holds 3.00 of goal 1 and 2.00 of goal 2, and a fee of 5.00 is recorded) | the fee share counts as a change, so each goal lists `place A: 0.00` that day and loses the line the next day. Interest never leaves a zero balance, so it does not need this rule |

On the page the goal name appears on the first row of its block only; `Total` rows are styled as totals. In the file
each block is `{"goal name": [{"place A": 1100.00}, {"place B": 505.00}, {"Total": 1605.00}]}`.

## 3. Places balance summary

One row per place, each holding the **sum of the shown goals' balances** in that place at the end of D, then
optionally a total.

### Which places get a row (day D)

A place passes the **place filter** and was opened by the end of D (a place opened later is never listed). Then
what matters is its status at the end of D:

| Status at the end of D | Result |
| --- | --- |
| Active (opened, or reactivated, and not retired) | **listed**, even at `0.00` (all-goals view) |
| Retired during D | **listed** (at `0.00`, since retiring needs an empty place) |
| Retired before D | **left out** |

A place retired before D and reactivated by the end of D counts as active, so it is listed again.

### The value of a row

Sum of the end-of-day balances, in that place, of **the goals that pass the goal filter**:

- **All goals / all open / all closed:** the sum over the shown goals. Because of the status-now rule below, `All
  open` leaves out the balances of goals that are closed now, even for a day when they still held money.
- **One goal selected:** only that goal's balance in the place.

### One goal selected

A place is left out when that goal has a **zero balance and no money change in it on D**. A place that goal
changed on D is listed even at `0.00`. With all goals there is no such cut, so every active place shows, even an
empty one.

### Total

| Place filter | Total line |
| --- | --- |
| Several places | `Total` = sum of the listed place rows |
| One place selected | **no Total** |

The total only sums the **listed** rows. A place that was cut from the list does not contribute (its value is
zero anyway, under the rules above).

On the page and in the file the rows look like `{"place A": 1200.00}, {"place B": 757.50}, {"Total": 1957.50}`.

## 4. What does and does not change a summary

| Control | Effect on summaries |
| --- | --- |
| Show goals (All / All open / All closed / Select open / Select closed) | **Yes.** Chooses which goals have blocks and which balances add into a place value |
| Show places (All / All active / All retired / Select active / Select retired) | **Yes.** Chooses which places are listed; selecting one removes the Totals |
| Places actions / Goals actions / Money change boxes | **No.** They only decide which lines (and therefore which days) are shown |
| Date from / Date to | Only chooses **which days** have a summary. Balances carry in from before the range, so the first day of a range shows full balances, not just the range's changes |
| Include earlier history of active places | **Yes, for active modes only** (section 5) |

The Download button uses the same query as the page, so the file contains exactly the days and summaries on screen.

### Status is the status now

Filters use the *current* status of a goal or place, never its status on day D:

- A goal closed now is not shown under `All open` or `Select open`, on **any** day, even on days before it closed
  (and its balance on those days is not counted in a place value under `All open`). Use `All` or `All closed` to see
  it.
- A place retired now is never shown under `All active` / `Select active`, and a place active now is never shown
  under the retired modes.
- A `Select ...` mode whose chosen goal or place has the wrong status (or no id) shows nothing.

## 5. Earlier history of active places

Applies **only** to `All active` and `Select active`, with the box `Include earlier history of active places`
**unticked** (the default). It is greyed out and ignored in `All`, `All retired` and `Select retired`.

Unticked, each active place's history starts at its **latest opened or reactivated time** (the time the current
active period began):

- Lines of that place before that time are dropped (money changes and place actions; goal actions are never
  affected).
- In the summaries the place is counted **from the day that time falls on**. On earlier days it is not a candidate
  place, so it has no row in the Places summary and no line in any goal block.
- The balance it shows is still the real balance at the end of the day, including money carried in from before.
- On the day of the reactivation, lines of that place from before the reactivation time are dropped and later ones
  (and the reactivation line itself) are kept.
- A place that was never retired starts at its opening time, so nothing is narrowed.

Ticked, the active place shows its whole history and is counted on every day.

Consequence: a day can survive only because of a goal action, with both summaries empty (`No goals to show.` /
`No places to show.` on the page, `[]` in the file). This happens when a single active place is selected and the
day is before its current period.

## 6. Scenarios at a glance

| # | Scenario | Goals summary | Places summary |
| --- | --- | --- | --- |
| 1 | All goals, all places, normal day | Per goal: each place with a balance or change, plus `Total` | Each active place, plus `Total` |
| 2 | Goal drops to zero in a place on D | `place: 0.00` on D, gone on D+1 | the place still listed (active) |
| 3 | Goal created, no money yet | `Total: 0.00` only | no effect |
| 4 | Goal closed on D | listed on D, gone from D+1 | no effect |
| 5 | Place retired on D | on D a goal gets a `place: 0.00` line only if it changed that place on D; from D+1 the place has no line | place listed on D at `0.00`, gone from D+1 |
| 6 | Place reactivated | line returns when balance is non-zero or changed | place listed again from the reactivation day |
| 7 | Place opened on D | goal lines appear once money moves | listed on D at `0.00` |
| 8 | One place selected | only goals with a line for it, **no Total** | only that place, **no Total** |
| 9 | One goal selected | only that goal's block | places where the goal has money or a change on D |
| 10 | All retired places (retired now) | a goal shows the retired places where it held money or changed that day, else only `Total: 0.00` | the places retired now, at the balances held that day, until the day they retired |
| 11 | Date range set | balances carry in from before the range | same |
| 12 | Category boxes unticked | unchanged (but days with no shown line vanish) | unchanged |
| 13 | Interest / fee on D | goals that received a share count it as a change; balance includes the share | the place's value includes it |
| 14 | Active mode, earlier history unticked | place counted only from its current period's day | same |
| 15 | Active mode, earlier history ticked | place counted on every day | same |
| 16 | No shown lines in the filter | no days, no summaries | no days, no summaries |
| 17 | Goal or place has a Polish name or quotes | names kept readable in the file, quotes escaped | same |

Rows 5 and 13 deserve a note: an interest or fee entry writes one transaction per receiving goal, and goals whose
share is zero get no transaction. So a zero-share goal has no "change" that day for the purposes of section 2.

## 7. Format: page versus file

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

Example of one day's summaries in the file (all goals, all places):

```json
{"Goals balance summary": [
    {"goal 1": [{"place A": 1100.00}, {"place B": 505.00}, {"Total": 1605.00}]},
    {"goal 2": [{"place A": 100.00}, {"place B": 252.50}, {"Total": 352.50}]},
    {"goal 3 (closed on 2025-01-10)": [{"Total": 0.00}]}
]},
{"Places balance summary": [
    {"place A": 1200.00}, {"place B": 757.50}, {"place C": 0.00}, {"Total": 1957.50}
]}
```

With one place selected the same day reads:

```json
{"Goals balance summary": [
    {"goal 1": [{"place A": 1100.00}]},
    {"goal 2": [{"place A": 100.00}]}
]},
{"Places balance summary": [{"place A": 1200.00}]}
```
