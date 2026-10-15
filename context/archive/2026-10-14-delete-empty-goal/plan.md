# Saver deletes a goal whose balance is zero — Implementation Plan

## Overview

Let a saver delete one of their goals, but only when its balance is zero (PRD FR-007, roadmap S-08).
Deletion is the one sanctioned exception to the append-only transaction rule, so the zero-balance
check is what bounds it. The flow is: Delete link on a zero-balance row → confirmation page showing
the goal name and how many transactions will be removed → POST removes the goal's transactions and
the goal in one atomic block → redirect home.

## Current State Analysis

- `Transaction.goal` is `on_delete=PROTECT` ([models.py](/home/macwoj/playground/10xdevs-delete-empty-goal/ledger/models.py)),
  so a plain `Goal.delete()` fails whenever the goal has any transactions, including a zero-balance
  goal that had a deposit and a withdrawal. The delete must remove those transactions first.
- Balance is `Coalesce(Sum('amount_minor'), 0)` over a goal's transactions; withdrawals are stored
  negative. A goal with no transactions has balance zero.
- `apply_movements` in [goals.py](/home/macwoj/playground/10xdevs-delete-empty-goal/ledger/goals.py)
  takes `select_for_update()` on the saver's goals before reading balances. Delete must use the same
  lock-first order so a concurrent deposit or withdrawal cannot slip between the balance check and
  the delete.
- `MovementsView` in [views.py](/home/macwoj/playground/10xdevs-delete-empty-goal/ledger/views.py)
  is the pattern for saver-only, POST-only views: `SaverRequiredMixin` (anonymous → login, protected
  admin → 403, never-cache headers), queries scoped to `request.user`, and a stale-page path that
  reports "Unknown goal." instead of crashing.
- `home_context` builds `movement_rows` for the goals table in
  [home.html](/home/macwoj/playground/10xdevs-delete-empty-goal/ledger/templates/ledger/home.html).
  The goals table is one `<form>` (movements), so the Delete control must be a link, not a nested form.
- `Goal` has `UniqueConstraint(saver, name)`, so deleting a goal frees its name for reuse.
- Goal and Transaction are not registered in Django admin (asserted in
  [test_goal_isolation.py](/home/macwoj/playground/10xdevs-delete-empty-goal/ledger/tests/test_goal_isolation.py)).
  Nothing in admin needs to change.
- AGENTS.md states transactions are append-only ([AGENTS.md](/home/macwoj/playground/10xdevs-delete-empty-goal/AGENTS.md) line 31).
  The new exception must be written there so future agents don't treat deletion as a bug.

### Key Discoveries:

- `Transaction.goal` PROTECT blocks a direct goal delete; transactions must be deleted first, inside
  the same `transaction.atomic()` block as the goal delete.
- `apply_movements` locks before reading balances. Mirror that order, scoped by `saver`.
- The goals table's movements form is the only `<form>` around the rows. A Delete link is a GET
  anchor and sits inside the table without nesting forms.
- Confirmation is a GET page, so the row control is a plain link. The POST is a separate form on
  the confirmation page.

## Desired End State

- A saver sees a Delete link only on goal rows whose balance is zero. Rows with a non-zero balance
  have no Delete link.
- Clicking Delete opens a confirmation page showing the goal name and the number of transactions
  that will be removed, with a Delete button and a Cancel link back to home.
- Confirming removes the goal and all its transactions, then redirects to home with no message.
  The table updates on that redirect, and deleting the last goal shows "You have no goals yet."
- The server refuses to delete a goal that is non-zero, missing, or owned by another saver. Nothing
  is written in those cases, and a stale page cannot bypass the rule.
- A failure partway through the delete leaves the goal and all its transactions intact.
- AGENTS.md documents deletion as the one exception to append-only, bounded by the zero-balance rule.

### How to verify it:

- `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`.
- The new tests in `ledger/tests/test_goal_deletion.py` and the additions in
  `ledger/tests/test_home_goals.py` pass.
- Manual check in a browser (see Manual Testing Steps).

## What We're NOT Doing

- No deletion of goals with a non-zero balance. The saver must withdraw first (PRD rule).
- No archive or soft-delete. History is discarded on delete, as FR-007 and the roadmap risk note state.
- No success message after delete. The redirect home shows the result.
- No JavaScript confirm dialog. Confirmation is the dedicated page.
- No change to `on_delete` on `Transaction.goal` or `Goal.saver`, and no migration. Deletion removes
  rows explicitly instead of relaxing the FK.
- No admin-side goal deletion. Admin account deletion is S-09.
- No editing or deleting individual transactions (still forbidden).
- No undo.

## Implementation Approach

Put the rule in the domain layer, not the view: a `delete_goal(saver, goal_id)` function in
`ledger/goals.py` that locks the saver's goal, re-reads its balance, and either refuses or deletes
transactions then the goal inside one atomic block. The view and template only ask it and show the
result. Refusals are typed exceptions, so the view can distinguish "not found" (404) from "not
empty" (refusal page).

## Critical Implementation Details

- Lock order matters: take `select_for_update()` on the goal (filtered by `saver`) before the
  balance read, exactly as `apply_movements` does. Otherwise a concurrent movement can commit between
  the balance check and the delete.
- Delete order matters: transactions first, then the goal, because the goal FK is PROTECT.
- Refused POSTs and GETs for non-zero goals return the same explanation page with HTTP 200, matching
  `MovementsView`'s existing convention for refusals. Missing or non-owned goals return 404 for both
  GET and POST, so one saver cannot probe another saver's goal ids.

## Phase 1: Deletion service and confirmation page

### Overview

Add the zero-balance-guarded delete in the domain layer, the GET confirmation page, and the POST
handler. No home-page change yet, so the feature is reachable by URL only until Phase 2.

### Changes Required:

#### 1. Deletion service

**File**: `ledger/goals.py`

**Intent**: Add a `delete_goal` operation that deletes one zero-balance goal and its transactions
atomically, with a saver-scoped lock taken before the balance read. Non-zero goals raise a refusal
that carries the balance. Missing or non-owned goals raise a not-found error. Keep the money
arithmetic (`Coalesce(Sum(...), 0)`) consistent with `apply_movements`.

**Contract**: `delete_goal(saver, goal_id) -> int` returns the number of transactions removed.
Raises `GoalNotFound` when no goal with `goal_id` belongs to `saver`, and `GoalNotEmpty(balance_minor)`
when the balance is non-zero. Neither exception writes anything. Both exception classes live in
`ledger/goals.py` next to `MovementRejected`.

#### 2. Goal balance and transaction count helper

**File**: `ledger/goals.py`

**Intent**: The confirmation page needs the goal's balance and transaction count for one goal. Add
a read helper that returns both for a goal owned by `saver`, returning `None` when not owned, so the
view can 404 without duplicating the query.

**Contract**: `goal_for_deletion(saver, goal_id) -> tuple[Goal, int, int] | None` returns the goal,
its balance in minor units, and its transaction count. Read-only; no lock.

#### 3. Confirmation and delete view

**File**: `ledger/views.py`

**Intent**: Add `GoalDeleteView(SaverRequiredMixin, View)` restricted to GET and POST. GET renders
the confirmation page. POST calls `delete_goal` and redirects home on success. On `GoalNotEmpty`,
re-render the same page with a refusal explanation and no Delete button, with HTTP 200. On
`GoalNotFound` and on a missing goal for GET, raise `Http404`.

**Contract**: Context keys: `goal` (name, pk), `balance` (decimal via `to_decimal`), `transaction_count`,
`can_delete` (boolean). The view reuses `SaverRequiredMixin` so anonymous users are redirected to
login and the protected admin gets 403 with no body.

#### 4. Route

**File**: `ledger/urls.py`

**Intent**: Add the confirmation route so the home page can link to it.

**Contract**: `path("goals/<int:pk>/delete/", GoalDeleteView.as_view(), name="goal_delete")`.

#### 5. Confirmation template

**File**: `ledger/templates/ledger/goal_delete.html` (new)

**Intent**: Extend `ledger/base.html`. When `can_delete` is true, show the goal name, the number of
transactions that will be removed, that this cannot be undone, a POST form with `{% csrf_token %}`
and a Delete button, and a Cancel link to home. When false, show the goal name and balance with a
statement that only zero-balance goals can be deleted, plus a link back to home. Match the
existing plain markup of `home.html`.

**Contract**: POST target is `{% url 'goal_delete' goal.pk %}`. No `onsubmit` JS is needed, since
the page has no double-submit-sensitive movement logic. Keep the existing submit-disable pattern
only if it is trivial to match.

#### 6. Tests for the service and view

**File**: `ledger/tests/test_goal_deletion.py` (new)

**Intent**: Cover the rules the spec names and the failure cases the lock and atomic block exist for.
Follow the setup style of `test_goal_isolation.py` (`sync_admin_account`, `override_settings`,
`force_login`).

**Contract**: Tests must cover: deleting a zero-balance goal with no history; deleting a zero-balance
goal with a deposit and a matching withdrawal removes the goal and its transactions and leaves other
goals untouched; a non-zero goal is not deleted by POST (goal and transactions intact, HTTP 200 with
the refusal text); a missing goal id returns 404 for GET and POST; another saver's goal returns 404
for GET and POST and writes nothing; GET on a zero-balance goal shows the name and transaction count
and deletes nothing; the deleted name can be created again; the protected admin gets 403 on GET and
POST; anonymous GET and POST redirect to login; and a failure inside the delete (patch `Goal.delete`
to raise) leaves the goal's transactions in place.

### Success Criteria:

#### Automated Verification:

- Lint passes: `scripts/lint.sh`
- Typecheck passes: `scripts/typecheck.sh`
- New tests pass: `scripts/test.sh ledger.tests.test_goal_deletion`
- Full gate passes: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- Visiting the confirmation URL for a zero-balance goal shows the name and transaction count, and
  deletes nothing until Delete is clicked.
- Visiting the confirmation URL for a goal with a balance shows the refusal and no Delete button.

**Implementation Note**: Pause after this phase for manual confirmation before Phase 2.

---

## Phase 2: Home page Delete link and AGENTS.md update

### Overview

Surface the feature on the home page for zero-balance rows and document the exception in AGENTS.md.

### Changes Required:

#### 1. Row data for the Delete link

**File**: `ledger/views.py`

**Intent**: `home_context` needs each row's pk and whether it is zero-balance, so the template can
show the Delete link only where deletion will succeed. The zero-balance check here is for display
only; the server re-checks in `delete_goal`.

**Contract**: `movement_rows` items gain `pk` (int) and `deletable` (bool, `balance_minor == 0`).
No other context keys change.

#### 2. Delete column in the goals table

**File**: `ledger/templates/ledger/home.html`

**Intent**: Add a "Delete" column header and a cell per row. Zero-balance rows get a link to the
confirmation page. Non-zero rows get an empty cell. The link sits inside the movements `<form>`,
which is fine because a link is not a form control.

**Contract**: Link target is `{% url 'goal_delete' row.pk %}` with the text "Delete". Only rendered
when `row.deletable` is true. The table keeps `table-layout: fixed`, so keep the new column narrow.

#### 3. Home tests

**File**: `ledger/tests/test_home_goals.py`

**Intent**: Extend the existing home tests to pin the display rule: Delete link present for a
zero-balance goal and absent for a goal with a balance. Also check that the last goal's deletion
returns the saver to the empty state.

**Contract**: Assertions use the URL `reverse('goal_delete', args=[pk])`. The existing empty-state
and total assertions must still pass.

#### 4. AGENTS.md domain rule

**File**: `AGENTS.md`

**Intent**: Update the append-only bullet to state the one exception: deleting a goal whose balance
is zero also removes that goal's transactions, and only then. Nothing else may be deleted or edited.

**Contract**: Keep the bullet's existing rules and add the exception in the same bullet. No other
AGENTS.md content changes.

### Success Criteria:

#### Automated Verification:

- Lint passes: `scripts/lint.sh`
- Typecheck passes: `scripts/typecheck.sh`
- Home tests pass: `scripts/test.sh ledger.tests.test_home_goals`
- Full gate passes: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- A zero-balance goal row shows Delete; a goal with a balance does not.
- After confirming a delete, the page redirects home and the goal is gone. Deleting the last goal
  shows "You have no goals yet." and "Total: 0.00".
- A stale page (goal gained a balance in another tab) still gets the refusal page when Delete is
  submitted.

**Implementation Note**: Pause after this phase for manual confirmation before closing the change.

---

## Testing Strategy

### Unit Tests:

- `delete_goal` for zero balance (with and without history), non-zero refusal, missing goal,
  non-owned goal, and rollback on a failure inside the atomic block.
- `goal_for_deletion` returns `None` for a non-owned goal.

### Integration Tests:

- GET confirmation → POST delete → redirect home → table reflects the removal.
- Stale-page POST for a goal that gained a balance after the table loaded → refusal page, nothing
  deleted.
- Anonymous, protected-admin, and cross-saver access across GET and POST.

### Manual Testing Steps:

1. Sign in as a saver, create a goal with a starting amount, withdraw it to zero, and confirm the
   Delete link appears.
2. Open the confirmation page and check the name and transaction count, then Cancel. Check the goal
   is still there.
3. Open it again, confirm, and check the redirect home and the removal.
4. Create a goal with a balance, confirm no Delete link appears on its row.
5. Open the confirmation URL for that goal directly and check the refusal with no Delete button.
6. In a second tab, load home while a goal is zero, deposit to it in the first tab, then submit
   Delete in the second tab and check the refusal.

## Performance Considerations

None. Delete touches one goal's rows. The home page adds one boolean and one link per row.

## Migration Notes

No schema change. Existing goals and transactions are unaffected. The `PROTECT` constraints stay as
they are.

## Review Addenda

Recorded from the implementation review in `reviews/impl-review.md`.

- **Non-zero Delete cell (review F1)**: Phase 2 §2 says non-zero rows get an empty cell. The
  implementation shows a gray "Goal not empty" span in that cell instead. This is intentional. It tells
  the saver why no link is shown, and `test_home_goals.py` asserts it.
- **Test file outside the plan list (review F2)**: `ledger/tests/test_home_movements.py` was updated
  because the new Delete column changes the goals table header. The change is required by Phase 2 §2 and
  is not extra scope.

## References

- Roadmap item: `context/foundation/roadmap.md` (S-08, line ~297)
- PRD: `context/foundation/prd.md` (FR-007 and the non-goals on append-only history)
- Repo rules: [AGENTS.md](/home/macwoj/playground/10xdevs-delete-empty-goal/AGENTS.md) (append-only bullet)
- Locking pattern: `ledger/goals.py` `apply_movements`
- Access pattern: `ledger/views.py` `MovementsView`, `ledger/access.py` `SaverRequiredMixin`

## Progress

> Convention: `- [ ]` pending, `- [x]` done. Append ` — <commit sha>` when a step lands. Do not rename step titles. See `references/progress-format.md`.

### Phase 1: Deletion service and confirmation page

#### Automated

- [x] 1.1 Lint passes: `scripts/lint.sh` — bcdf6a2
- [x] 1.2 Typecheck passes: `scripts/typecheck.sh` — bcdf6a2
- [x] 1.3 New tests pass: `scripts/test.sh ledger.tests.test_goal_deletion` — bcdf6a2
- [x] 1.4 Full gate passes: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED` — bcdf6a2

#### Manual

- [x] 1.5 Confirmation URL for a zero-balance goal shows name and count and deletes nothing until Delete is clicked — bcdf6a2
- [x] 1.6 Confirmation URL for a goal with a balance shows the refusal and no Delete button — bcdf6a2

### Phase 2: Home page Delete link and AGENTS.md update

#### Automated

- [x] 2.1 Lint passes: `scripts/lint.sh` — 79a9a30
- [x] 2.2 Typecheck passes: `scripts/typecheck.sh` — 79a9a30
- [x] 2.3 Home tests pass: `scripts/test.sh ledger.tests.test_home_goals` — 79a9a30
- [x] 2.4 Full gate passes: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED` — 79a9a30

#### Manual

- [x] 2.5 Zero-balance row shows Delete; a goal with a balance does not — 79a9a30
- [x] 2.6 After confirming a delete, redirect home shows the goal gone; deleting the last goal shows the empty state and Total: 0.00 — 79a9a30
- [x] 2.7 Stale page submitting Delete for a goal that gained a balance gets the refusal page — 79a9a30
