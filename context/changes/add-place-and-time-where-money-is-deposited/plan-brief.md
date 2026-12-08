# Places, Saver-Entered Deposit Time and Place-Scoped Splits (S-07 + S-14) — Plan Brief

> Full plan: `context/changes/add-place-and-time-where-money-is-deposited/plan.md`
> Research: `context/changes/add-place-and-time-where-money-is-deposited/research.md`

## What & Why

Deposits and withdrawals gain a **place** from a saver-managed list, and a saver-entered date and time, and interest and fee entries are recorded against one place and split only across the
goals holding money there. Amended 2026-12-08: one "Places deposit lookup" page shows each place's largest
balance on a date, its status as of that date and its current balance; place and goal-close times are saver-entered.
This lets the pooled account mirror where money physically sits, which the spreadsheet did.

## Starting Point

The ledger has goals and transactions only. Balances are derived goal-wide sums, every entry is
server-timestamped, and interest/fee split across all goals. No place, per-place balance or saver time exists.

## Desired End State

A saver adds places (on the goal/place page), deposits into and withdraws from them (withdrawals capped per
place), records interest or a fee at a place, retires and reactivates places with entered times, looks up each
place's largest balance and status by date, closes goals with an entered time, and sees a goal × place matrix on
home. Existing data is reset by the migration.

## Key Decisions Made

| Decision | Choice | Why | Source |
| -------- | ------ | --- | ------ |
| Interim before S-14 | Fold S-14 into this change | Avoids a state where place-capped withdrawals meet unplaced fees | Plan |
| Time zone / future | Polish local time for typed times; future refused, back-dating bounded per goal and place (a place-wide interest/fee bounds the whole place); per-saver zone parked | Fixed zone, no new settings; the saver's ordering rule | Plan |
| Form shape | Place per row, one shared date/time, blank = now | One extra column, fits the existing table | Plan |
| Lookup meaning (amended) | Largest balance per place on a date, replayed in (`occurred_at`, `id`) order from the carried-in balance; `—` with no entry that day; replaces min/max deposits | User decision 2026-12-08 | Plan |
| Place status history | Append-only log of opened/retired/reactivated with entered times, strictly later than the previous event; backfilled for existing places | User decision | Plan |
| Status bounds | A retire is not earlier than the place's latest entry; entries are not earlier than its latest open/reactivate | User decision | Plan |
| Goal closing time | Entered on the confirmation page, not future, not before the goal's latest entry | User decision | Plan |
| Forms | No blank Place option (first active place preselected); Interest/Fee as one table row; Ocean Breeze table controls | User decision | Plan |
| Pages | Add place moves to Add goal/place (`goals-places/new/`); Places and Deposit lookup merge into `places/` (`places_lookup`); home button order fixed | User decision | Plan |
| Data reset | Delete goals, transactions and saver accounts; keep admin | User decision | Plan |
| Place visibility | Home goal × place matrix, all active places as columns | User decision | Plan |
| Place rules | Unique name per saver, retire only at zero, reactivate, no rename/delete | Mirrors goals; stays append-only | Research |
| Locking | Saver row, then goals, then places, pk order, everywhere | One order avoids deadlock; safe retire under REPEATABLE-READ | Research |
| Schema rollout | `place`/`occurred_at` nullable first, NOT NULL in Phase 4 | Keeps the suite green per phase | Plan |
| Tests | MariaDB service + HTTP tests, no threaded tests | Matches the existing suite | Plan |
| Roadmap | S-14 folded into S-07 and local time zone added to Parked (both already applied) | User decision | Plan |

## Scope

**In scope:** places; placed deposits, withdrawals, starting amounts; saver time; per-place cap; place-scoped
interest/fee; home matrix; data reset; place status log and times; goal closing time; reshaped money forms; Add
goal/place page; Places deposit lookup page; PRD, AGENTS.md and roadmap updates.

**Out of scope:** min/max deposit view, remembered last-used place, redirects from removed routes, renaming/deleting places, per-saver time zone, history view (S-11), messages (S-12),
backfill of old data, threaded concurrency tests, mobile layout.

## Architecture / Approach

Balances stay derived (`Sum` grouped by goal and place). Rules live in `ledger/goals.py` and a new
`ledger/places.py`; views translate exceptions. The pure split functions are reused unchanged with per-place
balances. Migrations: 0006 data reset, 0007 places and nullable columns, 0008 NOT NULL and deposit-time constraint.

## Phases at a Glance

| Phase | What it delivers | Key risk |
| ----- | ---------------- | -------- |
| 1. Reset, schema, place service | Reset migration, `Place`, nullable columns, service, deletion support | Reset must keep the admin |
| 2. Places page | Add, retire, reactivate | Retire racing a deposit |
| 3. Placed deposits/withdrawals | Place and time on money forms, per-place cap | 12 test modules change at once |
| 4. Place-scoped interest/fee | Per-place splits, NOT NULL migration | Reading a goal's total instead of its place balance |
| 5. Lookup and home matrix (built) | Per-date min/max page, goal × place matrix | Wide table, Polish-time day boundaries |
| 6. Place status log and times | `PlaceStatusEvent`, 0010 backfill, timed create/retire/reactivate, extended time rule | Bounds racing entries; backfill |
| 7. Goal closing time | Entered close time with bounds on the confirmation page | Suffix date moves to Polish time |
| 8. Money forms reshape | One-row Interest/Fee, no blank Place, styled table controls | Shared `place_choices` touches every form |
| 9. Add goal/place page | Two forms on one page, route rename | Two `name` fields, route rename |
| 10. Places deposit lookup | One table, largest balance replay, date-dependent columns, home button order | Replay ordering and day boundaries |
| 11. Docs, roadmap, verification | PRD, AGENTS.md, roadmap, end-to-end run (the former Phase 6) | Docs contradicting code |

**Prerequisites:** S-04 and S-13 done (they are); local MariaDB 10.5 via docker compose.
**Estimated effort:** ~11 sessions, one per phase (Phases 6–10 are the 2026-12-08 amendment).

## Open Risks & Assumptions

- Merging to `main` auto-deploys the irreversible reset and deletes saver accounts; the admin must recreate them.
- Typed times are Polish local time, so a saver elsewhere sees Polish calendar days; accepted and parked.
- The same-batch deposit+withdraw case exists only at the service level, not in the UI.
- Reactivations before migration 0010 are unknown, so a place reactivated earlier can read Retired for those days.
- Same-minute entries are replayed in recording order, deposits first within one Apply.

## Success Criteria (Summary)

- `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`.
- The saver can place deposits, record a place-scoped split that sums exactly, and read each place's largest balance and status on any date.
- No goal-place balance is ever negative.
