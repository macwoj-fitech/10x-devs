# Plan Brief: Deposits and withdrawals against a goal

Full plan: [plan.md](plan.md)

## What & Why

A saver records deposits into, and withdrawals from, their goals from one matrix on the home page, with a single Apply. A withdrawal can never take a goal below zero. The cap is checked against the database balance under a row lock, so two entries (or two devices) cannot both pass it. This is roadmap slice S-04, covering PRD FR-010 and FR-011.

## Starting Point

- `Transaction` supports only deposits. The `deposit_amount_positive` constraint requires every row to be positive.
- Balances are already derived by summing signed transactions (`goals_with_balances()` in `ledger/goals.py`), so withdrawals need no new balance logic.
- The home page supports goal creation only. No code uses `select_for_update()` yet.
- The Django admin shows only `User`. `Goal` and `Transaction` must stay unregistered.

## Desired End State

- One matrix with a row per goal and columns for deposit and withdrawal. One Apply records every filled cell.
- The batch is all-or-nothing. Any failing row writes nothing and shows its error on its own row.
- Withdrawals are checked against the locked database balance. A withdrawal equal to the balance is accepted. One minor unit more is rejected.
- Database constraints bind each kind to its sign: deposits positive, withdrawals negative.

## Key Decisions

| Decision | Choice | Source |
| --- | --- | --- |
| Entry UI | One N×3 matrix (Goal, Balance, Deposit, Withdraw) with a single Apply, not a per-goal form | User decision (interview) |
| Write path | Single `apply_movements` service, all-or-nothing, in `ledger/goals.py` | Plan |
| Concurrency guard | Lock goal rows first with `select_for_update`, ordered by primary key; sum balance after the lock | Roadmap risk S-04; plan |
| Stale-page protection | Balance is read from the database at update time, so a change from another device is rejected | User decision; roadmap |
| Same-batch rule | Withdrawal is checked against the pre-batch balance; a deposit in the same batch does not raise the cap | Plan |
| Storage model | Append-only `Transaction` rows; withdrawals stored as negative `amount_minor` | PRD Business Logic; plan |
| Sign enforcement | Replace `deposit_amount_positive` with `amount_sign_matches_kind` | Plan |
| Overdraw message | Generic: `Withdrawal exceeds the goal's balance.` | User decision (interview) |
| Post-submit flow | Post-Redirect-Get on success; re-render with errors on failure | User decision (interview) |
| Double-click | Disable Apply on submit; best effort, no idempotency token | User decision (interview) |
| Concurrency testing | Single-thread tests plus a manual two-session MariaDB check; no threaded test | User decision (interview) |

## Scope

**In:** Withdrawal kind and sign constraint (migration 0002); `apply_movements` service; matrix form, view, route and template; tests for boundary, atomicity, stale balance, lock ordering, isolation and admin privacy.

**Out:** Transaction history view (S-07); goal deletion (S-08); interest and fee splits (S-05, S-06); editing or deleting transactions; idempotency tokens; success banner; threaded race tests; any change to the Django admin.

## Architecture / Approach

```
Home page matrix (GET)           movements/ (POST)                ledger/goals.py
 goal rows + balances  ───►  MovementsForm (goal ids from       apply_movements():
 deposit/withdraw inputs      saver's goals only)                 atomic {
                                  │                                lock goals (ORDER BY pk)
                                  ▼                                sum balance AFTER lock
                              MovementRejected? ─► re-render        check each withdrawal
                                  │ no                              bulk_create transactions
                                  ▼                               }
                              redirect home (PRG)
```

The lock must be the first statement in the transaction. A non-locking read earlier in the same transaction would fix the snapshot and make the cap check stale.

## Phases at a Glance

| Phase | Name | Output | Depends on |
| --- | --- | --- | --- |
| 1 | Transaction kinds, sign constraint and migration | `WITHDRAWAL` kind, `amount_sign_matches_kind`, migration 0002, model tests | — |
| 2 | Atomic apply service with locked balance check | `apply_movements`, `MovementRejected`, service tests, two-session manual check | 1 |
| 3 | Matrix form, view, route and home template | `MovementsForm`, `MovementsView`, `movements/` route, matrix template, HTTP tests | 2 |
| 4 | Isolation and admin-privacy tests | Movement isolation cases; admin registration check | 3 |

**Prerequisites:** S-03 (goals and balances) is done. Local MariaDB 10.5 via `docker compose up -d`.
**Estimated effort:** Medium. Four phases, roughly one focused session each, plus a manual MariaDB check.

## Open Risks & Assumptions

- **Concurrency is not proven by an automated test.** The single-thread tests cover boundaries and the stale-balance case. The lock and snapshot behavior is verified manually in Phase 2 with two MariaDB sessions. If the manual check is skipped, the roadmap's main risk remains unverified.
- **Double-submit is best effort.** Disabling the button stops most accidental duplicates, but a slow page can still submit twice.
- **Existing home tests change.** Assertions on `Holiday: 12.50` are rewritten to match the table markup. Behavior is unchanged.
- **Assumption:** Existing rows are all positive deposits, so the new sign constraint applies to current data without a backfill.

## Success Criteria Summary

- Phase 1: Migration 0002 applies and sign-rule tests pass; `scripts/verify.sh` passes.
- Phase 2: Boundary, atomicity, same-batch, stale-balance and lock-order tests pass; the two-session MariaDB check confirms the second locking read waits and then sees the committed withdrawal.
- Phase 3: Matrix HTTP tests pass; a mixed batch updates balances and the total in the browser; double-click disables Apply.
- Phase 4: Movement isolation and admin-privacy tests pass; `scripts/verify.sh` prints `VERDICT: ALL GATES PASSED`.
