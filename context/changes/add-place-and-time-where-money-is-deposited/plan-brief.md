# Places, Saver-Entered Deposit Time and Place-Scoped Splits (S-07 + S-14) — Plan Brief

> Full plan: `context/changes/add-place-and-time-where-money-is-deposited/plan.md`
> Research: `context/changes/add-place-and-time-where-money-is-deposited/research.md`

## What & Why

Deposits and withdrawals gain a **place** from a saver-managed list, and a saver-entered date and time, and interest and fee entries are recorded against one place and split only across the
goals holding money there. The saver can look up the smallest and largest deposit per place on a date.
This lets the pooled account mirror where money physically sits, which the spreadsheet did.

## Starting Point

The ledger has goals and transactions only. Balances are derived goal-wide sums, every entry is
server-timestamped, and interest/fee split across all goals. No place, per-place balance or saver time exists.

## Desired End State

A saver adds places, deposits into and withdraws from them (withdrawals capped per place), records interest
or a fee at a place, looks up min/max deposits by date, and sees a goal × place matrix on home. Existing data
is reset by the migration.

## Key Decisions Made

| Decision | Choice | Why | Source |
| -------- | ------ | --- | ------ |
| Interim before S-14 | Fold S-14 into this change | Avoids a state where place-capped withdrawals meet unplaced fees | Plan |
| Time zone / future | Polish local time for typed times; future refused, back-dating bounded per goal and place (a place-wide interest/fee bounds the whole place); per-saver zone parked | Fixed zone, no new settings; the saver's ordering rule | Plan |
| Form shape | Place per row, one shared date/time, blank = now | One extra column, fits the existing table | Plan |
| Min/max meaning | Smallest/largest single deposit per place, all goals, starting amounts and closed goals included | Matches roadmap reading | Plan |
| Data reset | Delete goals, transactions and saver accounts; keep admin | User decision | Plan |
| Place visibility | Home goal × place matrix, all active places as columns | User decision | Plan |
| Place rules | Unique name per saver, retire only at zero, reactivate, no rename/delete | Mirrors goals; stays append-only | Research |
| Locking | Saver row, then goals, then places, pk order, everywhere | One order avoids deadlock; safe retire under REPEATABLE-READ | Research |
| Schema rollout | `place`/`occurred_at` nullable first, NOT NULL in Phase 4 | Keeps the suite green per phase | Plan |
| Tests | MariaDB service + HTTP tests, no threaded tests | Matches the existing suite | Plan |
| Roadmap | S-14 folded into S-07 and local time zone added to Parked (both already applied) | User decision | Plan |

## Scope

**In scope:** places and Places page; placed deposits, withdrawals, starting amounts; saver time; per-place
cap; place-scoped interest/fee; deposit lookup; home matrix; data reset; PRD, AGENTS.md and roadmap updates.

**Out of scope:** renaming/deleting places, per-saver time zone, history view (S-11), messages (S-12),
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
| 5. Lookup and home matrix | Per-date min/max page, goal × place matrix | Wide table, Polish-time day boundaries |
| 6. Docs, roadmap, verification | PRD, AGENTS.md, roadmap fold, end-to-end run | Docs contradicting code |

**Prerequisites:** S-04 and S-13 done (they are); local MariaDB 10.5 via docker compose.
**Estimated effort:** ~6 sessions, one per phase.

## Open Risks & Assumptions

- Merging to `main` auto-deploys the irreversible reset and deletes saver accounts; the admin must recreate them.
- Typed times are Polish local time, so a saver elsewhere sees Polish calendar days; accepted and parked.
- The same-batch deposit+withdraw case exists only at the service level, not in the UI.

## Success Criteria (Summary)

- `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`.
- The saver can place deposits, record a place-scoped split that sums exactly, and find min/max deposits by date.
- No goal-place balance is ever negative.
