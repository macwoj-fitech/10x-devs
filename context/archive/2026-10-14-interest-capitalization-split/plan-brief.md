# Plan Brief: Interest capitalization split across goals

Full plan: [plan.md](plan.md)

## What & Why

A saver records one interest capitalization for the amount their bank paid. The app splits it across their goals in proportion to each goal's balance at the moment of entry, and the shares sum exactly to the amount entered. This is roadmap slice S-05, the north star of the product, covering PRD US-01 and FR-012.

## Starting Point

- `Transaction` supports deposits and withdrawals only. The `amount_sign_matches_kind` constraint must gain a positive `interest` branch.
- Balances are already sums of signed transactions (`goals_with_balances()` in `ledger/goals.py`), so interest rows need no balance logic.
- `apply_movements()` already shows the locking pattern: lock goals first with `select_for_update` ordered by `pk`, then read balances.
- No split or proportional code exists yet. `ledger/money.py` holds only the decimal/minor-unit conversions.

## Desired End State

- A separate interest form below the goal matrix. One amount is recorded, and every goal with a non-zero share gets a row.
- Each goal's balance rises by its share. The shares sum exactly to the amount entered, and rounding never creates or loses money.
- If every goal balance is zero, the entry is rejected with an explanation, and nothing is written.
- All rows of one entry share one `entry_id`, so S-07 can render the entry in each affected goal's history.

## Key Decisions

| Decision | Choice | Source |
| --- | --- | --- |
| Storage | One `Transaction` row per goal with a non-zero share, kind `interest` | User (interview) |
| Entry link | Shared nullable `entry_id` UUID, `NULL` for deposits and withdrawals | User (interview); id type chosen by Plan |
| Rounding | Each share rounds down with integer arithmetic; no floats | PRD Business Logic, FR-012 |
| Leftover cent | Goes to the largest balance, as the PRD requires | PRD Business Logic |
| Tie-break | Equal largest balances: earliest goal in `pk` order wins; no extra sort key | Plan (simplest rule; user asked for simplest) |
| Zero-share goals | No row written | Plan |
| All-zero total | Reject with `InterestRejected`; never clamp | PRD Business Logic, US-01 |
| Balance timing | Read after the row lock, at entry time | PRD; roadmap risk S-05 |
| Entry UI | Separate form below the matrix, not a matrix column | User (interview) |
| Form input | One positive amount, same validation as deposits | Plan |
| Fees | Out of scope; S-06 reuses the same split function | Roadmap |

## Scope

**In scope:** Pure split function; `interest` kind, `entry_id` and sign constraint (migration 0003); `apply_interest()` service with locks and rejection; interest form, view, route and home section; tests for split math, constraints, service rules, HTTP behavior and isolation; manual two-session MariaDB check.

**Out of scope:** Maintenance fees (S-06); transaction history view (S-07); goal deletion (S-08); editing or deleting entries; saver-supplied dates; the Django admin; threaded race tests.

## Architecture / Approach

```
Interest form (POST interest/)         ledger/goals.py: apply_interest()
 amount (minor units)                   atomic {
        │                                 lock goals (ORDER BY pk)      ← first read
        ▼                                 sum balances AFTER lock
 apply_interest() ───────────────────►    split_proportionally()        ← ledger/money.py
        │                                 bulk_create rows (shared entry_id)
        │ InterestRejected? ─► re-render  }
        ▼ no
   redirect home (PRG)
```

## Phases at a Glance

| Phase | Name | Output | Depends on |
| --- | --- | --- | --- |
| 1 | Proportional split function | Pure integer split with floor shares and leftover to largest balance; unit tests | — |
| 2 | Interest kind, shared entry id, migration 0003 | `INTEREST` kind, `entry_id`, sign constraint update, migration, model tests | 1 |
| 3 | Atomic apply service with locked balances | `apply_interest()`, `InterestRejected`, service tests, two-session manual check | 1, 2 |
| 4 | Interest form, view, route and home template | `InterestForm`, `InterestView`, `interest/` route, form section, HTTP tests | 3 |

**Prerequisites:** S-04 (deposits and withdrawals, with locking) is done. Local MariaDB 10.5 via `docker compose up -d`.
**Estimated effort:** Medium. Four phases, roughly one focused session each, plus a manual MariaDB check in Phase 3.

## Open Risks & Assumptions

- **Concurrency is not proven by an automated test.** Lock order is pinned by a test; the blocking behavior is verified manually with two MariaDB sessions in Phase 3.
- **Rounding puts the whole leftover on one goal.** That is what the PRD specifies, and the leftover is at most one cent per goal. The tie-break only affects which goal gets it when balances are exactly equal.
- **Assumption:** Existing rows are all deposits or withdrawals, so the new constraint applies without a backfill.
- **Assumption:** Savers have few goals, so one lock query and one sum per entry is negligible.

## Success Criteria (Summary)

- Phase 1: Shares sum exactly to the amount; leftover goes to the largest balance with ties to the earliest; `scripts/verify.sh` passes.
- Phase 2: Migration 0003 applies on MariaDB 10.5; interest must be positive; existing sign tests still pass.
- Phase 3: Balances split at entry time; all-zero totals are rejected with no writes; a forced failure writes nothing; the two-session check confirms the second entry waits and then uses the committed balance.
- Phase 4: Valid POST updates balances and redirects; rejected POST re-renders with an error; the form sits below the matrix; one saver never touches another's goals.
