# Close a Zero-Balance Goal Instead of Deleting It — Plan Brief

> Full plan: `context/changes/close-goal-instead-of-delete/plan.md`

## What & Why

Roadmap S-13 (FR-007, MS-02). A saver closes a goal whose balance is zero instead of deleting it. The
goal leaves the active list and accepts no new entries; its transactions stay on record. This must
land before S-07, because a per-place deposit lookup that also covers past places would silently
lose a deleted goal's deposits.

## Starting Point

Saver-side deletion exists (`delete_goal`, `GoalDeleteView`, a Delete column on home). It erases the
goal's transactions, the one saver-side exception to append-only. `Goal` has no closed state, and
every goal read assumes all goals are active.

## Desired End State

Home offers a Close link on zero-balance rows and a disabled button on the rest. Confirming closes the
goal: it is renamed `<name> (closed on <UTC date>)`, stamped `closed_at`, hidden from the home list,
the money-change form and every interest/fee split, and refused for any further entry. Its
transactions remain in the database. No delete route exists.

## Key Decisions Made

| Decision | Choice | Why (1 sentence) | Source |
| --- | --- | --- | --- |
| Closed marker | Nullable server-set `closed_at` on `Goal` | Active reads become `closed_at IS NULL`; no saver-supplied date | Plan |
| Name of a closed goal | Renamed to `<name> (closed on <date>)`; original name freed | Lets savers reuse a name and keeps history views free of duplicates | User |
| Same-day collision | Append ` (2)`, ` (3)` … | Always unique without blocking the close | User |
| Long names | Widen `Goal.name` to 150, form stays at 100 | Suffix always fits and the saver's name is never truncated | User |
| Reopen | Not possible | Matches the roadmap assumption; one state transition | User |
| Closed goals in UI | Not shown anywhere | S-12 owns the history view | User |
| Close flow | Confirmation page (GET) then POST, as delete did | Reuses the proven pattern; works without JavaScript | User |
| Old delete route | Removed, no redirect | Nothing may still delete a goal | Plan |
| Unique constraint | Unchanged | Renaming on close frees the name; MariaDB 10.5 has no partial index | Plan |
| Doc changes | PRD FR-007 and non-goal, AGENTS.md, test-plan risk #1 | Roadmap open question 5 requires the rule changes inside this plan | Plan |

## Scope

**In scope:** `closed_at` and name widening (one migration), `close_goal` service, active-only filters
in four service paths, close view/route/templates, home and kitchen-sink Close column, removal of the
deletion code and tests, PRD / AGENTS.md / test-plan updates.

**Out of scope:** reopening, any closed-goal UI or history, closing a non-zero goal, admin deletion
changes (S-09), a constraint change, truncating names.

## Architecture / Approach

`close_goal` is the single write path: lock the goal, require a zero balance, rename, stamp
`closed_at`, all in one atomic block. Every goal read (`goals_with_balances`, `apply_movements`,
`apply_interest`, `apply_fee`) filters closed goals out, so a stale form against a closed goal gets the
existing "Unknown goal." refusal. The UI swaps delete for close with the same two-step flow and
server-side refusals (404 for missing, foreign or already-closed goals).

## Phases at a Glance

| Phase | What it delivers | Key risk |
| --- | --- | --- |
| 1. Closed state and close service | `closed_at`, wider name, migration, `close_goal`, active filters, service tests | A missed active filter lets a closed goal take a share or an entry |
| 2. Close flow in the UI | Close view, route, templates, home/kitchen-sink column, deletion code removed, view tests | Leaving any delete path reachable |
| 3. Docs and verification | PRD, AGENTS.md, test-plan updated; full gate | Docs drifting from shipped behaviour |

**Prerequisites:** S-08 is done; MariaDB 10.5 up via `docker compose up -d`.
**Estimated effort:** Small; about 2 sessions across 3 phases.

## Open Risks & Assumptions

- Assumes the saver's closed name `(closed on <date>)` is acceptable as the only trace in later history
  views; S-12 may want a dedicated flag, which `closed_at` already provides.
- A concurrent create of a goal named exactly like the renamed value would hit the unique constraint
  as a backstop; not handled beyond that.

## Success Criteria (Summary)

- A zero-balance goal can be closed from home, vanishes from active views, and keeps its transactions.
- A closed goal receives no deposit, withdrawal, interest or fee, and its original name can be reused.
- `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`.
