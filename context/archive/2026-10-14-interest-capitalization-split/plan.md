# Interest Capitalization Split Across Goals Implementation Plan

## Overview

A saver records one interest capitalization (a positive amount their bank paid). The app splits it across all of their goals in proportion to each goal's balance at the moment of entry, so the shares sum exactly to the amount entered. This is roadmap slice S-05 (north star), covering PRD US-01 and FR-012.

## Current State Analysis

- `Transaction` (`ledger/models.py`) supports `deposit` and `withdrawal` kinds. The `amount_sign_matches_kind` check constraint requires deposits positive and withdrawals negative. Interest is positive, so the constraint needs an `interest` branch.
- Balances are derived by summing signed `Transaction.amount_minor` in `goals_with_balances()` (`ledger/goals.py`). Interest rows will be counted with no balance-logic change.
- `apply_movements()` (`ledger/goals.py`) is the locking and atomic write pattern to copy: `transaction.atomic()`, then `Goal.objects.select_for_update().filter(saver=..., pk__in=...).order_by('pk')` as the first read, then the balance is re-summed after the lock, then `bulk_create`. Rejections raise `MovementRejected`.
- `ledger/money.py` holds `from_decimal` and `to_decimal`. It is held to `disallow_untyped_defs` by mypy, so new money arithmetic belongs there.
- `MovementsForm` (`ledger/forms.py`) defines `MIN_AMOUNT = Decimal('0.01')` and the form pattern the new interest form will mirror.
- `MovementsView` and `home_context()` (`ledger/views.py`) implement POST, re-render on rejection, and PRG on success. The home template is `ledger/templates/ledger/home.html`.
- Migrations: `0001_initial`, `0002_withdrawal_kind`. The new migration is `0003`.

### Key Discoveries:

- PRD rule (authoritative, [prd.md](../../foundation/prd.md) Business Logic and FR-012): each share rounds down to the smallest unit, and the leftover remainder goes to the goal holding the largest balance. Shares must sum exactly to the amount entered.
- Balances resolve at entry time. Read them after the row lock, never from the page, so a stale page cannot change the split.
- A `SELECT ... FOR UPDATE` cannot carry an aggregate on MariaDB. The lock query must return goal rows, and the balance sum is a separate query issued after the lock inside the same transaction.
- The interview fixed one row per affected goal, with a shared entry id. The timestamp cannot link rows, because `created_at` is `auto_now_add` and set per row.
- Lessons (`context/foundation/lessons.md`): the tie-break must be explicit, not a hidden ordering. Here it is an explicit `pk` ordering in the input contract, with a test that pins it.

## What We're NOT Doing

- Maintenance fees and any negative split. That is S-06 (FR-013), which will reuse the pure split function from Phase 1.
- Transaction history rendering per goal. That is S-07. This plan writes the rows that S-07 will render.
- Editing or deleting interest entries. Transactions are append-only.
- Saver-supplied or back-dated timestamps. Every row takes its time from the database at creation.
- Entering interest through the goal matrix. The interest form is separate (interview decision).
- A threaded race test. Concurrency is verified manually with two MariaDB sessions, as in S-04.
- Any change to the Django admin. `Goal` and `Transaction` stay unregistered.
- Goal deletion (S-08), an idempotency token, and a success banner.

## Implementation Approach

Build bottom-up so each phase is testable before the next depends on it:

1. A pure, DB-free split function over integers. This carries the rounding and tie-break rules, which are the highest-risk part.
2. The schema change: the `interest` kind, the shared `entry_id`, and the sign constraint, delivered as migration 0003.
3. A service `apply_interest()` that locks goal rows, reads balances after the lock, rejects an all-zero total, calls the split, and writes rows atomically. This follows `apply_movements()`.
4. The interest form, view, route, and home template section. This is a thin layer over the service.

### Settled decisions for implementation

- **Storage:** one `Transaction` row per goal whose share is greater than zero, `kind='interest'`, `amount_minor` positive. All rows of one entry share one `entry_id`.
- **Entry id type:** a UUID4 generated in Python per entry. It is a nullable `UUIDField`, `NULL` for deposits and withdrawals. This avoids a counter and any lookup.
- **Zero-share goals get no row.** Only goals with a share greater than zero receive a row. Zero shares are not "affected", and the positive-amount constraint would reject a zero row anyway.
- **Leftover cent (tie-break):** the leftover goes to the goal with the largest balance, as the PRD requires. If several goals tie for the largest balance, the earliest goal in input order wins. The input is ordered by `pk`, so this is the lowest `pk`. This is the simplest rule that meets the PRD. Where the leftover cent lands is otherwise not material, so no extra sort key or special case is added.
- **Rejection:** if the total of goal balances is zero (equivalent to every balance being zero, since balances cannot go negative), reject with `InterestRejected`. Nothing is clamped or approximated. A saver with no goals is rejected by the same rule.
- **Form input:** a single positive amount, validated like deposits (two decimal places, minimum `0.01`).

## Phase 1: Proportional Split Function

### Overview

Add a pure, integer-only function that returns the per-goal shares for an amount. It has no database access, so the rounding and tie-break rules can be tested exhaustively and cheaply.

### Changes Required:

#### 1. Split function

**File**: `ledger/money.py`

**Intent**: Distribute a positive integer amount across goal balances in proportion to each balance, rounding each share down, and give the leftover to the largest balance.

**Contract**: `split_proportionally(amount_minor: int, balances_minor: list[int]) -> list[int]`. Shares are returned in the same order as the input, and they sum to `amount_minor`. Preconditions: `amount_minor > 0`, every balance is `>= 0`, and the sum of balances is `> 0`. The caller (Phase 3) enforces the zero-total rejection. Arithmetic is integer only (`amount * balance // total`). The leftover is `amount_minor - sum(shares)`, and it is added to the index of the largest balance. Where several balances are equal and largest, the first index wins, which is the earliest `pk` for an input ordered by `pk`. The function's docstring states the ordering precondition, because the tie-break depends on it.

### Success Criteria:

#### Automated Verification:

- Split tests pass: shares sum exactly to the amount for varied balances, including one goal, equal balances, and amounts that do not divide evenly
- Split tests pass: the leftover goes to the largest balance, and when balances tie for largest the earlier index receives it
- Split tests pass: a goal with a zero balance receives a zero share
- `scripts/verify.sh` prints `VERDICT: ALL GATES PASSED`, which includes mypy strict on `ledger/money.py`

#### Manual Verification:

- Reviewer confirms the split path uses only integers, with no `float` and no `Decimal` rounding

**Implementation Note**: Pause for manual confirmation before Phase 2.

---

## Phase 2: Interest Kind, Shared Entry Id and Migration 0003

### Overview

Extend the `Transaction` model to represent interest rows. The sign rule becomes per-kind, and each interest row carries its entry id.

### Changes Required:

#### 1. Model fields and constraint

**File**: `ledger/models.py`

**Intent**: Add the `interest` kind, an `entry_id` that links the rows of one entry, and a sign rule that requires interest to be positive.

**Contract**: `Transaction.Kind` gains `INTEREST = 'interest'`. A new field `entry_id = UUIDField(null=True, blank=True, editable=False, db_index=True)` holds the shared id, and it is `NULL` for deposits and withdrawals. The check constraint `amount_sign_matches_kind` gains a branch: `interest` requires `amount_minor > 0`, while deposits stay positive and withdrawals stay negative. The constraint keeps its name.

#### 2. Migration

**File**: `ledger/migrations/0003_interest_kind.py`

**Intent**: Apply the field and constraint change on MariaDB 10.5 without data loss. Existing rows are unaffected because all of them are deposits or withdrawals.

**Contract**: Django requires removing and re-adding a constraint with the same name, so the migration performs `RemoveConstraint` then `AddConstraint`, plus `AddField` for `entry_id`. The migration is generated with `makemigrations`, then reviewed.

### Success Criteria:

#### Automated Verification:

- Migration applies on the MariaDB 10.5 container: `scripts/check.sh` and `uv run python manage.py migrate` succeed
- `makemigrations --check` reports no pending model changes
- Model tests pass: a positive `interest` row is accepted, a zero or negative `interest` row is rejected by the constraint
- Model tests pass: two interest rows with the same `entry_id` are accepted, and deposits or withdrawals with `entry_id` `NULL` are accepted
- Existing deposit and withdrawal sign tests still pass unchanged
- `scripts/verify.sh` prints `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- Reviewer reads `sqlmigrate ledger 0003` output against MariaDB 10.5 and confirms the constraint and the nullable UUID column

**Implementation Note**: Pause for manual confirmation before Phase 3.

---

## Phase 3: Atomic Apply Service with Locked Balances

### Overview

Add `apply_interest()` to `ledger/goals.py`. It follows the locking pattern of `apply_movements()`, so balances used for the split are current and taken under the lock.

### Changes Required:

#### 1. Interest service

**File**: `ledger/goals.py`

**Intent**: Record one interest entry for a saver. Lock the saver's goals, read balances after the lock, reject an all-zero total, split the amount, and write all rows in one transaction.

**Contract**: `apply_interest(saver: AbstractBaseUser, amount_minor: int) -> UUID`. Returns the shared `entry_id`. The lock query `Goal.objects.select_for_update().filter(saver=saver).order_by('pk')` is the first read in the transaction. The balance sum follows it, as a separate query over the locked goal ids, because MariaDB does not allow `FOR UPDATE` with an aggregate. Goals with a zero share get no row. Rows are written with `bulk_create` and `kind=INTEREST`, the shared `entry_id`, and positive `amount_minor` equal to each share. The service raises a new exception `InterestRejected(Exception)` with a message when the total balance is zero. `transaction.atomic()` wraps everything, so a failure writes no rows.

**Note on lock ordering:** the balance read must come after the lock. Earlier reads in the same transaction would fix the snapshot and let a stale balance split the amount. The Phase 3 test pins this order.

### Success Criteria:

#### Automated Verification:

- Service test passes: the stored interest shares sum exactly to the amount, and each goal balance rises by its share
- Service test passes: the split uses balances written before the call, including a balance changed by a deposit made earlier, which proves the balance is read at entry time
- Service test passes: an all-zero total raises `InterestRejected`, and no rows are written
- Service test passes: a goal with a zero share gets no row
- Service test passes: every row of one entry shares one `entry_id`, and two entries get different ids
- Service test passes: a forced failure during writes leaves no rows (atomicity)
- Lock-order test passes: the locking query runs before the balance sum, mirroring the existing test in `ledger/tests/test_movements.py`
- `scripts/verify.sh` prints `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- Two MariaDB sessions: session A opens `apply_interest` and holds its lock, then session B runs `apply_interest` on the same saver and blocks; after A commits, B proceeds and splits using A's committed result

**Implementation Note**: Pause for manual confirmation before Phase 4.

---

## Phase 4: Interest Form, View, Route and Home Template

### Overview

Expose the service through a separate form below the goal matrix, following the same POST, re-render and PRG flow as the movements matrix.

### Changes Required:

#### 1. Interest form

**File**: `ledger/forms.py`

**Intent**: Validate a single positive amount for interest, using the same rules as deposits.

**Contract**: `InterestForm(forms.Form)` with one `amount` field. It uses `MIN_AMOUNT` and the same two-decimal validation as `MovementsForm`, then converts with `from_decimal` to `amount_minor`.

#### 2. View and route

**File**: `ledger/views.py`, `ledger/urls.py`

**Intent**: Accept the POST, call `apply_interest`, redirect on success, and re-render with the error on rejection. Only signed-in savers may post.

**Contract**: `InterestView(SaverRequiredMixin, View)` with `post` only. Success redirects to `home` (PRG). `InterestRejected` re-renders the home page with the interest form error. `home_context()` gains an optional `interest_form` argument, mirroring `movements_form`. The route is `interest/`, named `interest`, under the existing ledger URL configuration.

#### 3. Home template

**File**: `ledger/templates/ledger/home.html`

**Intent**: Render the interest form below the goal matrix, with the same disabled-on-submit behavior as the matrix form.

**Contract**: A separate `<form method="post" action="{% url 'interest' %}">` after the matrix, with one amount input and one Apply control. It is not a column in the matrix.

### Success Criteria:

#### Automated Verification:

- Form tests pass: zero, negative, and more-than-two-decimal amounts are rejected; a valid amount converts to the expected minor units
- HTTP test passes: a valid POST redirects (302) and writes interest rows, and the home page shows the new balances
- HTTP test passes: a POST rejected because every balance is zero re-renders the page (200) with the error and writes no rows
- HTTP test passes: anonymous POST to `interest` is refused, and the request writes nothing
- HTTP test passes: the home page renders the interest form, positioned after the matrix
- HTTP test passes: a saver's interest never changes another saver's goals
- `scripts/verify.sh` prints `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- In a browser, with two goals holding non-zero balances, recording an interest amount raises both balances, and the increases sum to the amount entered
- Double-clicking Apply records the entry once, or at least the button is disabled after the first click (best effort, as with the matrix)
- The matrix and interest form both render correctly on a narrow window

---

## Testing Strategy

### Unit Tests:

- Split function: exact sums, uneven division, one goal, equal balances, zero balance goal, leftover to largest, tie to earliest index
- Model constraint: interest positive, zero and negative rejected; `entry_id` nullable

### Integration Tests:

- `apply_interest` against MariaDB: sums, zero-share rows, balance-at-entry, zero-total rejection, atomicity, lock order
- HTTP: valid POST, rejected POST, anonymous POST, home rendering, isolation between savers

### Manual Testing Steps:

1. Start the database and migrate: `docker compose up -d`, then `scripts/check.sh` and `migrate`.
2. Create a saver with two goals of different balances, record interest, and confirm the increases sum to the amount.
3. Create a saver with all goals at zero and record interest. Confirm the entry is rejected with the explanation and no balance changes.
4. Run the two-session MariaDB check from Phase 3.

## Performance Considerations

Each entry issues one locking query, one sum query, and one `bulk_create`. Savers have a small number of goals, so this is negligible. No index beyond `entry_id` is needed.

## Migration Notes

Migration 0003 is additive for existing data. Existing rows keep their `NULL` `entry_id`. The constraint is replaced, so existing deposits and withdrawals are checked by the same rules as before. There is no backfill.

## References

- Roadmap slice: `context/foundation/roadmap.md` (S-05)
- PRD: `context/foundation/prd.md` (US-01, FR-012, Business Logic)
- Precedent plan: `context/archive/2026-10-13-deposits-and-withdrawals/plan.md`
- Plan brief: `context/changes/interest-capitalization-split/plan-brief.md`

## Progress

> Convention: `- [ ]` pending, `- [x]` done. Append ` — <commit sha>` when a step lands. Do not rename step titles. See `references/progress-format.md`.

### Phase 1: Proportional Split Function

#### Automated

- [x] 1.1 Split tests pass: shares sum exactly to the amount for varied balances, including one goal, equal balances, and amounts that do not divide evenly — b10e743
- [x] 1.2 Split tests pass: the leftover goes to the largest balance, and when balances tie for largest the earlier index receives it — b10e743
- [x] 1.3 Split tests pass: a goal with a zero balance receives a zero share — b10e743
- [x] 1.4 `scripts/verify.sh` prints `VERDICT: ALL GATES PASSED`, which includes mypy strict on `ledger/money.py` — b10e743

#### Manual

- [x] 1.5 Reviewer confirms the split path uses only integers, with no `float` and no `Decimal` rounding — b10e743

### Phase 2: Interest Kind, Shared Entry Id and Migration 0003

#### Automated

- [x] 2.1 Migration applies on the MariaDB 10.5 container: `scripts/check.sh` and `uv run python manage.py migrate` succeed — 3b6ef9e
- [x] 2.2 `makemigrations --check` reports no pending model changes — 3b6ef9e
- [x] 2.3 Model tests pass: a positive `interest` row is accepted, a zero or negative `interest` row is rejected by the constraint — 3b6ef9e
- [x] 2.4 Model tests pass: two interest rows with the same `entry_id` are accepted, and deposits or withdrawals with `entry_id` `NULL` are accepted — 3b6ef9e
- [x] 2.5 Existing deposit and withdrawal sign tests still pass unchanged — 3b6ef9e
- [x] 2.6 `scripts/verify.sh` prints `VERDICT: ALL GATES PASSED` — 3b6ef9e

#### Manual

- [x] 2.7 Reviewer reads `sqlmigrate ledger 0003` output against MariaDB 10.5 and confirms the constraint and the nullable UUID column — 3b6ef9e

### Phase 3: Atomic Apply Service with Locked Balances

#### Automated

- [x] 3.1 Service test passes: the stored interest shares sum exactly to the amount, and each goal balance rises by its share — f131029
- [x] 3.2 Service test passes: the split uses balances written before the call, including a balance changed by a deposit made earlier — f131029
- [x] 3.3 Service test passes: an all-zero total raises `InterestRejected`, and no rows are written — f131029
- [x] 3.4 Service test passes: a goal with a zero share gets no row — f131029
- [x] 3.5 Service test passes: every row of one entry shares one `entry_id`, and two entries get different ids — f131029
- [x] 3.6 Service test passes: a forced failure during writes leaves no rows (atomicity) — f131029
- [x] 3.7 Lock-order test passes: the locking query runs before the balance sum, mirroring the existing test in `ledger/tests/test_movements.py` — f131029
- [x] 3.8 `scripts/verify.sh` prints `VERDICT: ALL GATES PASSED` — f131029

#### Manual

- [x] 3.9 Two MariaDB sessions: session B blocks on the lock held by session A, then proceeds after A commits and splits using A's committed result — f131029

### Phase 4: Interest Form, View, Route and Home Template

#### Automated

- [x] 4.1 Form tests pass: zero, negative, and more-than-two-decimal amounts are rejected; a valid amount converts to the expected minor units — 2b19375
- [x] 4.2 HTTP test passes: a valid POST redirects (302) and writes interest rows, and the home page shows the new balances — 2b19375
- [x] 4.3 HTTP test passes: a POST rejected because every balance is zero re-renders the page (200) with the error and writes no rows — 2b19375
- [x] 4.4 HTTP test passes: anonymous POST to `interest` is refused, and the request writes nothing — 2b19375
- [x] 4.5 HTTP test passes: the home page renders the interest form, positioned after the matrix — 2b19375
- [x] 4.6 HTTP test passes: a saver's interest never changes another saver's goals — 2b19375
- [x] 4.7 `scripts/verify.sh` prints `VERDICT: ALL GATES PASSED` — 2b19375

#### Manual

- [x] 4.8 In a browser, with two goals holding non-zero balances, recording an interest amount raises both balances, and the increases sum to the amount entered — 2b19375
- [x] 4.9 Double-clicking Apply records the entry once, or the button is disabled after the first click (best effort, as with the matrix) — 2b19375
- [x] 4.10 The matrix and interest form both render correctly on a narrow window — 2b19375
