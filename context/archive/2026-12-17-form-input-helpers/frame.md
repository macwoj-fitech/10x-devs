# Frame Brief: Form input helpers + History summary rules + roadmap cleanup

> Framing step before /10x-plan. This document captures what is *actually*
> at issue, separated from what was initially assumed.

## Reported Observation

1. The roadmap is stale: S-12 `transaction-message` is still `proposed` although S-11 delivered it.
2. Under History `Show places: All retired`, the first day (`01-01-2000` in `test-history-18-12-2026.json`) shows only
   two `Goal action / open` lines, yet it ends with a Goals summary (`test: Total 0.00`, `test2: Total 0.00`) and a
   Places summary that is a single `Total: 0.00` with no place rows.
3. Wanted: `Total` only when there is more than one place to count money in (Goals and Places summaries).
4. Wanted: a goal with no money to show gets `—` instead of `Total`, not bold.
5. Wanted: recommendations for simplifying `context/foundation/history-summaries.md`.

## Initial Framing (preserved)

- **User's stated cause or approach**: (2) is a bug in History under retired-place filters, unless the rules
  sanction it. (3) and (4) are rule changes. (1) is documentation drift.
- **User's proposed direction**: add all five to the open `form-input-helpers` slice. Renumber that slice to S-12,
  update the roadmap and `history-summaries.md`, fix (2) or agree new rules with the user, change the Total and dash
  rules.
- **Pre-dispatch narrowing** (user's answers):
  - (2) The day itself is fine. The strange `Total` writing is the problem. "Places 'Total' with no places is
    nonsense, it should be filtered out… just like places and goals filters filter out money change actions, the
    summaries should be filtered similarly — if there is nothing to show, the Goals balance summary and Places
    balance summary can be empty."
  - (3) and (4) "should be resolved by" that answer.
  - Follow-up: a goal with no place rows is **left out** (no `—`). A goal with rows `A: 0.00`, `B: 0.00` still gets
    a bold **`Total: 0.00`**.
  - (1) Slice ID: **next free ID, S-16**. S-12 is not reused.

## Dimension Map

The observation in (2) could come from any of these:

1. **Day inclusion.** Goal actions ignore the place filter, so a day with only goal actions exists under any place
   mode.
2. **Goal-block rule.** A goal with no place row still gets a block, with `Total: 0.00`.
3. **Places Total over zero rows.** The Places summary sums zero listed rows and still writes a Total. ← the
   user's leading concern after narrowing
4. **Data / reproduction.** The file might come from a corrupted or unusual dataset rather than from the rules.

## Hypothesis Investigation

| Hypothesis | Evidence | Verdict |
| --- | --- | --- |
| 1. Day exists only because of goal actions | `ledger/history.py` `build_history`: goal entries are filtered by `goal_ids` only, never by place. `history-summaries.md` §4 and the archived plan make filter axes independent. Per the rules, so not a defect. The user accepted this. | NONE (as a defect) |
| 2. Goal shows only `Total: 0.00` | Explicitly sanctioned: `history-summaries.md` §2 "Special cases", first row (names `All retired`), §6 row 10. PRD FR-019: "a goal with no place line shows only `Total: 0.00`". Code: `total = None if single_place else sum(...)` over an empty tuple. | STRONG (rule-driven, now to change) |
| 3. Places `Total` with no rows | `place_total = None if single_place else sum(...)` gives 0 over zero rows. The view then renders a one-row table instead of "No places to show.". Contradicts `history-summaries.md` §7 ("Empty places summary → `No places to show.` / `[]`") and §5 ("both summaries empty"). §3's Total row is the only text that allows it. The rules contradict themselves here. | STRONG (gap/contradiction) |
| 4. Unusual data | Reproduced on the local `test` saver: its only place `bank` is active now, so `All retired` gives `place_ids = ∅`. Every remaining day has goal actions only, and every one shows the same pattern (`build_history(..., HistoryFilter(place_mode='all_retired'))`). Any saver with no retired place, or any day before its first one, gets it. | NONE |

## Narrowing Signals

- The user ruled out day inclusion (dimension 1). Goal actions stay an independent axis, so days with only goal
  actions remain.
- The user picked one inclusion rule for both summaries: show a row only when there is something to show. A
  summary with nothing in it is empty (`No goals to show.` / `No places to show.` on the page, `[]` in the file).
- The Total rule depends only on row count: **Total exactly when a block lists 2 or more rows**, whatever the
  amounts or the filter mode. `—` is never introduced, so item 4 is resolved without a dash.
- Bold already applies only to Total rows (`.is-total td { font-weight: 600 }`, `components.css`). Nothing else is
  bold, and nothing to change there.
- Language switch: first asked for inside this slice, then moved by the user to the roadmap's Parked list
  (2026-12-22). It is not part of this brief.

## Cross-System Convention

The archived `goal-transaction-history` plan deliberately chose "Total under multi-place modes" and "goal with no
line → `Total: 0.00`". The new rules generalise the single-place behaviour that already exists, where a goal with no
row is left out and there is no Total, to every mode. They do not invent a new mechanism. Roadmap convention
(S-14 folded and never reused) agrees with the user's choice of S-16 over reusing S-12. S-12 is also cited as
`transaction-message` in `prd.md:206` and about a dozen archive docs.

## Reframed (or Confirmed) Problem Statement

> **The actual problem to plan around is**: the History summary rules decide `Total` by filter mode and list empty
> goal blocks. That produces a Total over nothing (`Total: 0.00` with zero rows). The rules should decide both by
> what is actually listed: a goal or place appears only with something to show, and `Total` appears only over 2+
> rows.

Item 2 is not a code bug against the written rules. It is a rule defect: §2 sanctions it, and §3 and §7 contradict
each other. Items 3 and 4 are the fix for it, so items 2–4 collapse into one rule change. Item 1 stays separate
documentation drift (S-12 → done/folded, this slice → S-16, stale Backlog Handoff and Stream notes).

New rules as agreed (to be written into `history-summaries.md`, PRD FR-019 and the tests):

- Goal block: listed only if it has ≥1 place row (row rule unchanged: balance ≠ 0 or money change on D). This
  replaces the "Total: 0.00 only" case and the single-place-only exclusion.
- Places summary: a place row shows when, and only when, its amount is not 0.00 or it changed on D (money, or an
  open / retire / reactivate). This replaces "every active place, even at 0.00" and the one-goal-selected
  exception, so all goals and one goal select places the same way. A summary with no rows is empty.
- The "which goals / places are candidates on D" tables (created before the end of D, closed before the start of D,
  opened by the end of D, retired before D) are dropped. The row rule implies them: a goal not yet created or
  already closed, and a place not yet opened or already retired, have 0.00 and no change, so they get no row.
  Closing and retiring need a zero balance and take no later entries, so no output changes from this part.
- `Total` exactly when a block (goal block or Places summary) lists ≥2 rows, bold, even if every row is `0.00`.
  The "one place selected → no Total" rule falls out of this.
- Visible consequences: a just-created goal with no money (§6 row 3), and a zero-balance goal on its closing day
  with no change (§6 row 4), drop out of the Goals summary. Their open/close line still shows. Under `All retired`
  goals with money only in active places disappear (§6 row 10). An empty active place with no change that day no
  longer shows at `0.00`, and a reactivated empty place shows only on its reactivation day. With one goal selected,
  a place opened that day now shows at `0.00` (today it is dropped).
- The option "Include earlier history of active places" is removed (see track 5), which removes the only
  mode-dependent time cut from the summaries.

## Confidence

**HIGH**: reproduced locally, code and doc lines identified, and the user made the decisive rule choices.

## What Changes for /10x-plan

The slice is no longer only form helpers. The plan should carry five tracks (tracks 2 and 5 touch the same
History code and tests, so they are planned together):

1. The original JS form helpers.
2. The History summary rule change: `ledger/history.py` `build_history` (goal-row and total logic) and
   `views.history_day_context`; tests `ledger/tests/test_history.py` (~68 Total/summary assertions, e.g. lines
   387–534, 643–681, 814–844) and `test_history_http.py`; PRD FR-019; `history-summaries.md` §2, §3, §6, §7.
   Extended with simplification candidates 1 and 2 (adopted 2026-12-22): one row rule for goal and place rows, and
   the candidate tables removed. In code this drops the `created_at` / `closed_at` checks and the "active at the end
   of the day" test (the place status events stay, because open / retire / reactivate is still a change).
3. Docs: roadmap S-12 `done` (folded into S-11) and a new S-16 row for this slice, plus `change.md` title and notes.
4. **Say "status now" where the choice is made** (agreed 2026-12-18). The status filters judge goals and places by
   their status today, on every day shown. So a goal closed today or a place retired today is left out of earlier
   days too, and balances there can be lower than what the bank held. Example: under `All open`, a goal closed on
   10-01 vanishes from 05-01, and place A shows 202.00 where the bank held 505.00. Under `All active`, the same
   happens for a place retired now. Scope:
   - The History drop-down options say "now", no brackets: `All open now`, `All closed now`, `Select open now`,
     `Select closed now`, `All active now`, `All retired now`, `Select active now`, `Select retired now`. `All`
     stays plain. Labels live in `PLACE_MODE_CHOICES` / `GOAL_MODE_CHOICES` (`ledger/forms.py:319-328`). The mode
     values do not change, so URLs keep working.
   - `history-summaries.md` §4 states the rule once, for goals **and** places, with the bank-mismatch example. The
     goal-only parenthesis in §3 goes. PRD FR-019 gets the same wording (FR-020 is removed by track 5).
   - Out of scope: the page intro sentence stays as it is. A longer explanation and a filter record in the download
     are parked in the roadmap ("Help" button on History; download records its filter).
5. **Remove the option "Include earlier history of active places"** (simplification candidate 3, adopted
   2026-12-22). Scope: the form field and its `disabled` logic (`ledger/forms.py:390`, `:428`, `:476`), the
   template line (`history.html:48`) and the kitchen-sink samples (`kitchen_sink.html:46`, `:230`), the greying-out
   in `ledger/static/ledger/history.js:83`, the `HistoryFilter` field and the period-start narrowing in
   `ledger/history.py` (`_current_period_starts`, `in_current_period`, the `day_places` cut), the tests that pin it
   (`test_history.py` ~738–912, `test_history_http.py` ~73–176), PRD FR-020, `history-summaries.md` §4 table, §5 and
   §6 rows 14–15, the mention in `roadmap.md:483` and the History intro text if it names the option. Archived plans
   are left unchanged.
   - **Decided 2026-12-22 (user): the whole history stays.** Removing the box leaves today's ticked behaviour for
     All active / Select active: an active place shows all its lines, including from before it was last retired,
     and is counted on every day it exists. `Date from` is the way to start later. Today's unticked default (a
     place's history starts at its latest opening or reactivation) goes with the box.
   - Side effect: the "day with both summaries empty because of an earlier period" case (§5) disappears.

Decide in planning whether S-16 joins milestone M-1, which would reopen its "every S-NN done" condition.

## Simplification candidates (item 5)

Candidates 1–3 were adopted on 2026-12-22 (rule text under "New rules as agreed", scope in tracks 2 and 5 above).
Candidate 5 is not decided.

1. **One row rule for both summaries** — adopted. A goal×place or place row shows when, and only when, its value is
   not 0 or it changed on D (money or status). This drops "every active place even at 0.00" and the
   one-goal-selected exception.
2. **Drop the creation/closing and place-status tables (§2, §3)** — adopted. Under the row rule they are implied: a
   goal not yet created, or closed earlier, has zero balance and no change, and so does a place retired earlier.
   The goal half stands alone; the place half depends on candidate 1.
3. **Remove "Include earlier history of active places" (§5, FR-020)** — adopted as a removal, not a narrowing. It is
   the only time cut that depends on mode and place, and the only way to get a day with both summaries empty.
   `Date from` covers most of its use. The whole history stays (decided 2026-12-22, track 5).
4. **State "status now" once**, including its cost: under `All open`, place values leave out goals closed now, and
   under `All active` goal and place totals leave out places retired now. Adopted as track 4 above.
5. Fix the dead link to the example `history.json` in `history-summaries.md` (the file is not in the repo).

## References

- `ledger/history.py` (`build_history`: goal rows and `total`, `place_total`), `ledger/views.py:506`
  (`history_day_context`), `ledger/templates/ledger/includes/history_day.html`, `ledger/static/ledger/components.css`
  (`.is-total`)
- `context/foundation/history-summaries.md` §2, §3, §5, §6, §7; `context/foundation/prd.md` FR-019 (line 208),
  line 206
- `context/foundation/roadmap.md` lines 105, 116, 496–515, 534–536
- Reproduction: local `test` saver, `HistoryFilter(place_mode='all_retired')`; `test-history-18-12-2026.json`
