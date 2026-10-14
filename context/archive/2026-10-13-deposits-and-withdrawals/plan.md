# Deposits and withdrawals against a goal Implementation Plan

## Overview

A signed-in saver records deposits into, and withdrawals from, their goals. Entries are made on one home-page matrix: one row per goal, with a Deposit/Withdraw selector and an Amount field. The saver can fill in several cells and submit once with a single Apply button. Each submission is all-or-nothing. A withdrawal may never take a goal below zero, and that rule is enforced against the balance read from the database under a row lock, not the balance shown on the page.

This is roadmap slice S-04 (FR-010, FR-011). It is the first slice that enforces the non-negative guardrail, and it is the roadmap's named concurrency risk: a read-then-write across transactions lets two concurrent withdrawals both pass the cap on MariaDB `REPEATABLE-READ`.

## Current State Analysis

- `Transaction.Kind` has only `DEPOSIT`, and the check constraint `deposit_amount_positive` requires `amount_minor > 0` for every row (`ledger/models.py`, the `Transaction` class and its `constraints`). The field comment already says later withdrawals are negative.
- `goals_with_balances()` in `ledger/goals.py` sums `transactions__amount_minor` with `Coalesce`. A signed withdrawal row fits this query without change.
- `create_goal()` in `ledger/goals.py` uses `transaction.atomic()` for the write. No code in the repository calls `select_for_update()` yet.
- `HomeView` (`ledger/views.py`) renders the goal list and the create form. Its POST handles goal creation only.
- `GoalForm` (`ledger/forms.py`) converts input with `from_decimal` and reports duplicate names. `MovementsForm` follows that pattern.
- `money_allocation/settings.py` configures MariaDB only. Tests use `django.test.TestCase`, which wraps each test in a transaction.
- `ledger/admin.py` registers only the `User` model. `Goal` and `Transaction` are not registered, and the admin must stay that way.
- Existing home tests (`ledger/tests/test_home_goals.py`) assert the list text `Holiday: 12.50`. The table markup in this change replaces that text, so those assertions change.

### Key Discoveries:

- Balances are always recomputed from transactions, so a withdrawal row with a negative amount needs no schema change beyond the kind and the constraint. This is what the goals-with-balances archive planned (`context/archive/2026-10-13-goals-with-balances/plan-brief.md`).
- Under InnoDB `REPEATABLE-READ`, a locking read (`SELECT ... FOR UPDATE`) returns the latest committed row. A later plain read in the same transaction uses the snapshot taken at its first consistent read. If the goal row lock is the first statement, the balance sum that follows sees every deposit or withdrawal committed before the lock was granted.
- The roadmap requires a check against the database at update time. The balance shown on the page can be stale when the same saver signs in from another device.
- Lesson from `context/foundation/lessons.md`: enumerate what reused framework surfaces expose. The Django admin already exposes only `User`; this change must not add `Goal` or `Transaction` to it.

## Desired End State

- The home page shows a matrix with one row per goal. The columns are Goal, Balance, Deposit/Withdraw and Amount. The Deposit/Withdraw selector has three options: `-` (default, do not edit), Deposit, and Withdraw. Amount is disabled while the selector is `-`. One Apply button records every row that is not `-` at once. With no goals, the page shows the empty state and no matrix.
- A batch is applied in one database transaction. If any row fails, nothing is written and the form redisplays the errors, each on its own row.
- A withdrawal above the goal's balance, read under lock, is rejected with the generic message `Withdrawal exceeds the goal's balance.`
- A withdrawal of exactly the balance is accepted. A goal at zero rejects any withdrawal.
- Deposits and withdrawals are stored as transactions with `kind` set to `deposit` or `withdrawal`. Deposits are positive. Withdrawals are negative. The database enforces these signs.
- Verification: `scripts/verify.sh` prints `VERDICT: ALL GATES PASSED`. The manual checks in Phases 2 and 3 pass.

## What We're NOT Doing

- No threaded race test. The single-thread tests cover the boundary rules. The concurrency claim is verified manually in Phase 2 with two MariaDB sessions.
- No idempotency token. Double-click protection is limited to disabling the Apply button after the first submit. It is best effort and does not guarantee a single entry.
- No transaction history view (S-07), no goal deletion (S-08), no interest or fee splits (S-05, S-06).
- No editing or deleting of transactions. The history stays append-only.
- No success banner. The updated balances on the page confirm the change.
- No new settings, environment variables or dependencies.
- No change to the Django admin.

## Implementation Approach

The matrix form lives on the home page and posts to a separate `movements/` route. The view builds the form from the signed-in saver's goals only. The service in `ledger/goals.py` owns the write. It locks the affected goal rows, reads each withdrawn goal's balance from the database, checks the cap, and inserts all rows in one transaction. The form and view convert amounts with `ledger/money.py` at the boundary. The template performs no arithmetic.

## Critical Implementation Details

- **State sequencing:** Take the goal row locks as the first statement inside the transaction. Compute the balance sum only after the locks are held. Any non-locking read earlier in the same transaction pins the snapshot and makes the cap check stale.
- **Lock ordering:** Lock goals in ascending primary-key order, so two overlapping Apply submissions cannot deadlock.
- **Same-batch rule:** A withdrawal is checked against the balance read under lock, before this batch's deposits. A deposit entered in the same Apply does not raise the withdrawal cap.

## Phase 1: Transaction kinds, sign constraint and migration

### Overview

Extend the `Transaction` model so withdrawals can be stored, and replace the deposit-only constraint with one that binds each kind to its sign.

### Changes Required:

#### 1. Transaction model

**File**: `ledger/models.py`

**Intent**: Add the withdrawal kind and make the database enforce sign by kind.

**Contract**: `Transaction.Kind` gains `WITHDRAWAL = 'withdrawal'` (label `Withdrawal`). The constraint `deposit_amount_positive` is removed and replaced by `amount_sign_matches_kind`: `(kind='deposit' AND amount_minor > 0) OR (kind='withdrawal' AND amount_minor < 0)`. The `amount_minor` comment changes to say deposits are positive and withdrawals negative.

#### 2. Migration 0002

**File**: `ledger/migrations/0002_withdrawal_kind.py`

**Intent**: Record the choice change, the constraint swap and nothing else. Generate it with `makemigrations` and review it.

**Contract**: Contains `RemoveConstraint` for `deposit_amount_positive`, `AlterField` for `kind` choices, and `AddConstraint` for `amount_sign_matches_kind`, in that order. The old constraint is dropped before `kind` changes, and the new one is added last. Existing rows are positive deposits, so the new constraint holds on current data and no data migration is needed.

#### 3. Model tests

**File**: `ledger/tests/test_goal_models.py`

**Intent**: Pin the sign rules at the database level.

**Contract**: Extend the existing test class. A withdrawal with a negative amount is accepted. A withdrawal with zero or positive amount raises `IntegrityError`. A deposit with a negative amount still raises `IntegrityError`. A goal's balance equals the signed sum of its deposits and withdrawals.

### Success Criteria:

#### Automated Verification:

- Migration 0002 applies on MariaDB 10.5 and `makemigrations --check` reports no further changes.
- Model sign-rule tests pass.
- `scripts/verify.sh` prints `VERDICT: ALL GATES PASSED`.

**Implementation Note**: Pause for manual confirmation before Phase 2. Phase 1 has no manual step.

---

## Phase 2: Atomic apply service with locked balance check

### Overview

Add the single write path for movements. Every rule that decides whether an entry is accepted lives here, so the form and the view cannot bypass it.

### Changes Required:

#### 1. Apply service

**File**: `ledger/goals.py`

**Intent**: Write a batch of deposits and withdrawals atomically, with each withdrawal checked against the balance read under lock.

**Contract**: Add `class MovementRejected(Exception)` carrying `errors: dict[int, str]`, keyed by goal id. Add `apply_movements(saver, deposits: dict[int, int], withdrawals: dict[int, int]) -> None`, where amounts are positive integer minor units keyed by goal id. Inside `transaction.atomic()`:
1. Lock the goals named in either dict with `Goal.objects.select_for_update().filter(saver=saver, pk__in=ids).order_by('pk')`. A requested id that is not returned yields an error `Unknown goal.`
2. For each withdrawal, sum that goal's transactions and reject the row with `Withdrawal exceeds the goal's balance.` if the amount is greater than that sum. Deposits in the same call are excluded from the sum.
3. If any errors were collected, raise `MovementRejected` and write nothing.
4. Otherwise `bulk_create` one `Transaction` per entry: deposits with the positive amount, withdrawals with the negated amount.

#### 2. Service tests

**File**: `ledger/tests/test_movements.py`

**Intent**: Pin the boundary and atomicity rules that the UI depends on.

**Contract**: New `TestCase` class. Cover: a withdrawal equal to the balance is accepted, and one minor unit more is rejected; a withdrawal from a zero-balance goal is rejected; a deposit and a withdrawal on the same goal in one call check the withdrawal against the pre-batch balance; one invalid row in a batch writes no rows from the batch; an id belonging to another saver raises `MovementRejected` and writes nothing. Add a stale-balance test: insert a withdrawal directly through the ORM after the balance was read, then call `apply_movements` with a withdrawal that fitted the old balance and assert it is rejected. Add a lock test: capture queries with `CaptureQueriesContext`, and assert that a `FOR UPDATE` statement on `ledger_goal` is issued before the balance sum for the same goal.

### Success Criteria:

#### Automated Verification:

- Service tests for boundary, atomicity, same-batch rule, stale balance and lock ordering pass.
- `scripts/verify.sh` prints `VERDICT: ALL GATES PASSED`.

#### Manual Verification:

- Using `docker compose exec` and the `mysql` client, open two sessions on the local MariaDB. In session 1, begin a transaction, run `SELECT ... FROM ledger_goal WHERE id = <goal> FOR UPDATE`, and insert a withdrawal that uses the whole balance but do not commit. In session 2, run the same locking select and confirm it blocks. Commit session 1, then confirm session 2 proceeds and its balance sum includes the committed withdrawal.

**Implementation Note**: Pause for manual confirmation before Phase 3.

---

## Phase 3: Matrix form, view, route and home template

### Overview

Expose the atomic service through a single matrix on the home page, with per-row errors, and prevent accidental double submission.

### Changes Required:

#### 1. Matrix form

**File**: `ledger/forms.py`

**Intent**: Build one pair of amount fields per goal, and convert the entered values for the service.

**Contract**: `MovementsForm(forms.Form)` takes `goals` in `__init__`. For each goal it adds `action_<pk>` as a `ChoiceField` with choices `none` (`-`, the default), `deposit` and `withdrawal`, and `amount_<pk>` as `DecimalField(required=False, max_digits=14, decimal_places=2)`. A row with `none` is ignored. A row with an action needs an amount of at least 0.01. A method returns `(deposits, withdrawals)` as dicts of goal id to minor units via `from_decimal`. Fields for any other id are never created, so a forged field is ignored.

#### 2. Movements view

**File**: `ledger/views.py`

**Intent**: Accept the matrix submission and turn its outcome into a redirect or a re-rendered page with errors.

**Contract**: Add `MovementsView(SaverRequiredMixin, View)` with a POST handler only. Move the context building from `HomeView.get` into a shared helper so both views render the same matrix. Invalid form or a `MovementRejected` re-renders the home template with status 200. Each error attaches to the `amount_<id>` field of its row. Success redirects to `home`. The view passes the form's goals as the signed-in saver's goals only.

#### 3. Route

**File**: `ledger/urls.py`

**Intent**: Add the route for the matrix submission.

**Contract**: `path("movements/", MovementsView.as_view(), name="movements")`.

#### 4. Home template

**File**: `ledger/templates/ledger/home.html`

**Intent**: Replace the goal list with the matrix, and keep the existing empty state and total.

**Contract**: The goal list becomes a table with columns Goal, Balance, Deposit/Withdraw and Amount, with a fixed table layout so error text in a cell does not move the headers. The form posts to `{% url 'movements' %}`. It has one Apply button, and its `onsubmit` disables that button once the form is submitted. With no goals, the template keeps `You have no goals yet.` and renders no matrix. The total stays. The balance cell uses the value from the view.

#### 5. Home tests

**File**: `ledger/tests/test_home_goals.py` and `ledger/tests/test_home_movements.py`

**Intent**: Update the assertions that depended on the old list markup, and cover the matrix over HTTP.

**Contract**: Replace the `Holiday: 12.50` assertions with assertions on the balance cell and the goal name. New tests in `test_home_movements.py` cover: a valid batch redirects home and updates balances; an invalid row returns 200, names the field, and writes nothing; a goal id not owned by the saver is ignored; the empty state shows no matrix; the Apply button carries the disable handler. The existing markup-escaping test still passes.

### Success Criteria:

#### Automated Verification:

- HTTP tests for the matrix, invalid batch, empty state and forged goal id pass.
- `scripts/verify.sh` prints `VERDICT: ALL GATES PASSED`.

#### Manual Verification:

- Sign in as a saver with two goals. Enter a deposit on one goal and a withdrawal on the other in one submission. Both balances and the total update.
- Double-click Apply on a valid batch. The button is disabled after the first click, and the balances change once. This is best effort: a slow browser can still submit twice.

**Implementation Note**: Pause for manual confirmation before Phase 4.

---

## Phase 4: Isolation and admin-privacy tests

### Overview

Extend the existing isolation coverage to movements, and confirm the admin still shows nothing about goals or transactions.

### Changes Required:

#### 1. Isolation tests

**File**: `ledger/tests/test_goal_isolation.py`

**Intent**: Prove a saver cannot record movements against another saver's goal, and that the admin cannot see movement data.

**Contract**: Add cases in the existing class. Saver A posts a deposit and a withdrawal for saver B's goal id; no transaction is created and B's balance is unchanged. The admin site has no registration for `Goal` or `Transaction`, asserted by checking `admin.site._registry`.

### Success Criteria:

#### Automated Verification:

- Isolation tests for movements and the admin registration pass.
- `scripts/verify.sh` prints `VERDICT: ALL GATES PASSED`.

**Implementation Note**: Phase 4 has no manual step. Complete this phase, then the change is ready for `/10x-impl-review`.

---

## Testing Strategy

### Unit Tests:

- Sign rules for each kind at the database level (Phase 1).
- Service boundary rules: exact balance, one minor unit over, zero balance, same-batch deposit, stale balance, lock ordering, unknown goal (Phase 2).

### Integration Tests:

- HTTP matrix flow: valid batch, invalid batch, empty state, forged goal id, double-submit button marker (Phase 3).
- Isolation between savers and admin privacy (Phase 4).

### Manual Testing Steps:

1. Sign in as a saver with two goals, submit a mixed deposit and withdrawal batch, and confirm the balances and total.
2. With two MariaDB sessions, confirm that the second locking read waits for the first commit and then sees the committed withdrawal.
3. Double-click Apply on a valid batch and confirm the button disables and the balances change once.

## Performance Considerations

Each Apply locks one row per affected goal and sums each withdrawn goal's transactions once. At the expected scale this is negligible. No index changes are needed beyond the existing foreign key on `Transaction.goal`.

## Migration Notes

Migration 0002 changes the `kind` choices and swaps the sign constraint. Existing rows are all positive deposits, so the new constraint holds without a data migration. The migration is additive in effect and does not rewrite existing rows.

## References

- Roadmap slice: `context/foundation/roadmap.md` (S-04)
- Change folder: `context/changes/deposits-and-withdrawals/change.md`
- Requirements: `context/foundation/prd.md` (FR-010, FR-011, Business Logic)
- Pattern: `context/archive/2026-10-13-goals-with-balances/plan-brief.md`

## Progress

> Convention: `- [ ]` pending, `- [x]` done. Append ` — <commit sha>` when a step lands. Do not rename step titles. See `references/progress-format.md`.

### Phase 1: Transaction kinds, sign constraint and migration

#### Automated

- [x] 1.1 Migration 0002 applies on MariaDB 10.5 and `makemigrations --check` reports no further changes. — a54ea64
- [x] 1.2 Model sign-rule tests pass. — a54ea64
- [x] 1.3 `scripts/verify.sh` prints `VERDICT: ALL GATES PASSED`. — a54ea64

### Phase 2: Atomic apply service with locked balance check

#### Automated

- [x] 2.1 Service tests for boundary, atomicity, same-batch rule, stale balance and lock ordering pass. — 9adc030
- [x] 2.2 `scripts/verify.sh` prints `VERDICT: ALL GATES PASSED`. — 9adc030

#### Manual

- [x] 2.3 Using `docker compose exec` and the `mysql` client, open two sessions on the local MariaDB. In session 1, begin a transaction, run `SELECT ... FROM ledger_goal WHERE id = <goal> FOR UPDATE`, and insert a withdrawal that uses the whole balance but do not commit. In session 2, run the same locking select and confirm it blocks. Commit session 1, then confirm session 2 proceeds and its balance sum includes the committed withdrawal. — 9adc030

### Phase 3: Matrix form, view, route and home template

#### Automated

- [x] 3.1 HTTP tests for the matrix, invalid batch, empty state and forged goal id pass. — cd1411a
- [x] 3.2 `scripts/verify.sh` prints `VERDICT: ALL GATES PASSED`. — cd1411a

#### Manual

- [x] 3.3 Sign in as a saver with two goals. Enter a deposit on one goal and a withdrawal on the other in one submission. Both balances and the total update. — cd1411a
- [x] 3.4 Double-click Apply on a valid batch. The button is disabled after the first click, and the balances change once. This is best effort: a slow browser can still submit twice. — cd1411a

### Phase 4: Isolation and admin-privacy tests

#### Automated

- [x] 4.1 Isolation tests for movements and the admin registration pass. — 3a5e44b
- [x] 4.2 `scripts/verify.sh` prints `VERDICT: ALL GATES PASSED`. — 3a5e44b
