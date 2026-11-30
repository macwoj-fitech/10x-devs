# Close a Zero-Balance Goal Instead of Deleting It — Implementation Plan

## Overview

Roadmap S-13. Replace the saver's goal deletion with closing. A saver closes a goal whose balance is
zero: the goal leaves the active list, accepts no new entries, and its transactions stay on record.
Closing renames the goal to `<name> (closed on <UTC date>)` (with a counter on a same-day collision),
which frees the original name and keeps names unambiguous in the later history views (S-07, S-12).

## Current State Analysis

- Deletion lives in `ledger/goals.py` (`goal_for_deletion`, `delete_goal`, `GoalNotEmpty`,
  `GoalNotFound`), `GoalDeleteView` in `ledger/views.py`, the `goal_delete` route in
  `ledger/urls.py`, `ledger/templates/ledger/goal_delete.html`, and a Delete column in `home.html`
  and `kitchen_sink.html`. It removes the goal's transactions, the one saver-side exception to the
  append-only rule.
- `Goal` (`ledger/models.py`) has `saver`, `name` (`max_length=100`), `created_at` and a unique
  `(saver, name)` constraint. There is no closed state.
- Every goal read assumes all goals are active: `goals_with_balances`, `apply_movements`,
  `apply_interest`, `apply_fee` (all in `ledger/goals.py`). `GoalForm.clean_name` checks the name
  case-insensitively against all of the saver's goals.
- `delete_saver_account` (`ledger/accounts.py`) deletes every goal of a saver regardless of state, so
  closed goals are already covered.
- Production is MariaDB 10.5, which has no partial unique index. The existing constraint is kept
  unchanged: renaming on close is what frees the name.

### Key Discoveries:

- Balance and lock pattern to reuse: `delete_goal` takes `select_for_update` on the goal before reading
  the balance (`ledger/goals.py:61-75`); `apply_movements` does the same.
- A goal missing from `apply_movements`' locked set already yields "Unknown goal." (`ledger/goals.py`
  around the `requested - found` loop), so filtering closed goals out of that query is enough to refuse
  a deposit or withdrawal against a goal closed after the page loaded.
- `base.html` renders `messages`, and `GoalCreateView` already uses `messages.success`.
- The timezone is `UTC` with `USE_TZ = True` (`money_allocation/settings.py:156,160`), so
  `timezone.localdate()` is the UTC date.
- Roadmap open question 5 requires the PRD and AGENTS.md rule changes to be written inside this plan.

## Desired End State

On the home page a zero-balance goal has a Close link and other goals a disabled Close button. The
link opens a confirmation page; confirming sets `closed_at`, renames the goal, and returns the saver
home, where the goal is gone from the list and from the total. The goal's transactions remain in the
database. A closed goal never appears in the home list, the money-change form, or an interest/fee
split, and a stale deposit/withdrawal/close against it is refused server-side. The old
`goal_delete` URL no longer exists. PRD FR-007, the append-only non-goal, AGENTS.md and the test plan
describe closing, not deleting.

Verify with `scripts/verify.sh` ending in `VERDICT: ALL GATES PASSED`.

## What We're NOT Doing

- Reopening a closed goal (decided: closing is final).
- Showing closed goals anywhere in the UI: no "Closed goals" list, no history (S-12 owns history).
- Closing a goal with a non-zero balance.
- Changing the unique `(saver, name)` constraint or adding a partial-index workaround.
- Any change to admin account deletion (S-09); it already removes closed goals with the saver.
- Keeping a `goal_delete` route or redirect: the route is removed outright.
- Truncating saver-chosen names.

## Implementation Approach

Mark closed goals with a nullable server-set `closed_at` and treat `closed_at IS NULL` as "active" in
every goal read. `close_goal` is the single write path: lock, require zero balance, rename, stamp.
Because the rename frees the name, the existing unique constraint stays untouched. Widen the name
column so the suffix always fits while the creation form still limits new names to 100 characters.
The UI swaps delete for close using the same two-step (confirmation page, then POST) flow and the same
server-side refusal pattern.

## Phase 1: Closed state and close service

### Overview

Add the closed state to the data model and the service layer, with all active-only filtering. No UI
yet. The old deletion service, view and tests stay until Phase 2 removes them together, so the suite
is green at the end of each phase.

### Changes Required:

#### 1. Goal model and migration

**File**: `ledger/models.py`, `ledger/migrations/0005_*.py`

**Intent**: Record when a goal was closed and make room for the closed-name suffix.

**Contract**: Add `Goal.closed_at = DateTimeField(null=True, blank=True, editable=False)`
(server-set, never saver-supplied). Raise `Goal.name` to `max_length=150`. `GoalForm.name` keeps
`max_length=100`. One generated migration (nullable add plus AlterField); no data migration, no
constraint change.

#### 2. Close service and active-only reads

**File**: `ledger/goals.py`

**Intent**: Add `close_goal`/`goal_for_closing`, and make every goal read ignore closed goals.

**Contract**:
- `close_goal(saver, goal_id)` runs in `transaction.atomic()`: lock the saver's goal with
  `select_for_update`, filtered to `closed_at IS NULL` (otherwise raise `GoalNotFound`), read the
  balance, raise `GoalNotEmpty` if non-zero, then set `name` to
  `f"{name} (closed on {timezone.localdate():%Y-%m-%d})"` and `closed_at = timezone.now()`.
  If the saver already has a goal with that name (case-insensitive, as the form check), append
  ` (2)`, ` (3)` … until free. Returns the closed `Goal`. The unique constraint remains the backstop.
- `goal_for_closing(saver, goal_id)` mirrors `goal_for_deletion` but only for active goals.
- `goals_with_balances`, `apply_movements`, `apply_interest`, `apply_fee` filter
  `closed_at__isnull=True`. `GoalForm.clean_name` is unchanged and still checks all goals, so a
  closed goal's renamed name is reserved like any other name.
- Reuse `GoalNotFound` and `GoalNotEmpty`. `delete_goal` and `goal_for_deletion` are left in place
  for now (still used by `GoalDeleteView`) and removed in Phase 2. `delete_goal` must also use the
  active filter so a closed goal can never be deleted.

#### 3. Service tests

**File**: `ledger/tests/test_goal_closing.py` (new)

**Intent**: Cover the closing rules against MariaDB, adapting the structure of the deletion tests
(same fixtures, saver/other-saver setup, atomicity patch style).

**Contract**: Tests for: closes a zero-balance goal with no history and with history, history rows
retained and `closed_at` set; renamed name contains the original name and the UTC date; refused with
`GoalNotEmpty` for non-zero balance and nothing changes; `GoalNotFound` for missing, other saver's,
and already-closed goals; same-day collision yields `(2)`; closing frees the original name for
`create_goal`; a long (100-char) name closes without error; closed goal excluded from
`goals_with_balances`, from `apply_movements` ("Unknown goal." for a deposit and a withdrawal), and
from interest and fee splits (other goals' shares unchanged, entry still sums exactly); a closed goal
is removed with the saver by `delete_saver_account`. Rollback test: if the rename write fails, the goal
stays open.

### Success Criteria:

#### Automated Verification:

- Migration generated and applies cleanly on MariaDB 10.5: `scripts/check.sh` and `scripts/test.sh`
- No model drift: `scripts/check.sh` reports no issues
- New service tests pass: `scripts/test.sh ledger.tests.test_goal_closing`
- Lint and type checks pass: `scripts/lint.sh`, `scripts/typecheck.sh`

#### Manual Verification:

- Reviewer reads `close_goal` and confirms the lock is taken before the balance read and the rename
  and `closed_at` write sit in the same atomic block

**Implementation Note**: After automated checks pass, pause for the human to confirm before Phase 2.

---

## Phase 2: Close flow in the UI

### Overview

Replace the delete view, route, template and home column with their closing equivalents, and remove
the deletion service and its tests.

### Changes Required:

#### 1. View and route

**File**: `ledger/views.py`, `ledger/urls.py`

**Intent**: Turn `GoalDeleteView` into `GoalCloseView` with the same GET-confirm / POST-act shape.

**Contract**: Route `goals/<int:pk>/close/` named `goal_close`; remove `goals/<pk>/delete/` /
`goal_delete`. GET renders the confirmation for an active goal owned by the saver, else 404.
POST calls `close_goal`: `GoalNotFound` -> 404; `GoalNotEmpty` -> re-read and re-render the
confirmation with the refusal (HTTP 200, as the delete view did); success ->
`messages.success(request, "Goal closed.")` and redirect to `home`. Confirmation context: goal,
balance, `can_close = balance_minor == 0`, transaction count. The home row dict key `deletable`
becomes `closable`, the comment names `close_goal`, and `goals_with_balances` already excludes closed
goals.

#### 2. Templates

**File**: `ledger/templates/ledger/goal_close.html` (replaces `goal_delete.html`),
`ledger/templates/ledger/home.html`, `ledger/templates/ledger/kitchen_sink.html`

**Intent**: Say "Close", and tell the saver that the transactions are kept and the goal is renamed
with a "closed on <date>" suffix; closing cannot be undone.

**Contract**: Confirmation page mirrors `goal_delete.html` structure with a `{% csrf_token %}` POST
form and a refusal paragraph for non-zero balances ("Only goals with a zero balance can be closed.").
Home column header and buttons read "Close"; zero-balance rows get the `goal_close` link, others the
disabled button. Kitchen-sink sample data and header use the same wording and key. Keep tests
asserting text and order, not exact markup (AGENTS.md UI rule); no `style=` attributes.

#### 3. Remove deletion code

**File**: `ledger/goals.py`, `ledger/tests/test_goal_deletion.py`

**Intent**: Nothing may still be able to delete a saver's goal.

**Contract**: Delete `delete_goal`, `goal_for_deletion` and `ledger/tests/test_goal_deletion.py`
(its cases are superseded by `test_goal_closing.py`); drop the unused imports.

#### 4. View tests

**File**: `ledger/tests/test_home_goals.py`, `ledger/tests/test_kitchen_sink.py`, plus view tests in
`ledger/tests/test_goal_closing.py`

**Intent**: Replace the delete assertions with close equivalents.

**Contract**: Home shows Close link for a zero-balance goal and a disabled button for a funded one;
closing the last goal returns the saver to the empty state with `Total: 0.00`; a closed goal's
renamed name does not appear in the home list and the total is unchanged; GET/POST of another
saver's goal, a missing goal, and an already-closed goal give 404 and change nothing; POST on a
non-zero goal re-renders the refusal and closes nothing; anonymous access is redirected to login;
`goal_delete` no longer resolves; a stale movements POST naming a goal closed in between is refused
with the "Unknown goal." handling and records nothing.

### Success Criteria:

#### Automated Verification:

- View and home tests pass: `scripts/test.sh ledger.tests.test_goal_closing ledger.tests.test_home_goals ledger.tests.test_kitchen_sink`
- Whole gate passes: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`
- `scripts/check.sh --deploy` passes

#### Manual Verification:

- On `/ui/kitchen-sink/` (DEBUG on) the Close column renders with the same states as before
- With `runserver`: create a goal with 0.00, close it from home; it disappears, the success notice
  shows, and a new goal with the same name can be created
- Create, fund and fully withdraw a goal, then close it; the Close link is offered only at zero
- Closing two same-named goals on the same day shows `(2)` on the second (verify in the shell or DB)

**Implementation Note**: After automated checks pass, pause for the human to confirm the manual checks.

---

## Phase 3: Docs and verification

### Overview

Bring the written rules in line with closing, per roadmap open question 5.

### Changes Required:

#### 1. PRD

**File**: `context/foundation/prd.md`

**Intent**: FR-007 becomes closing and the append-only non-goal drops the saver-side deletion
exception.

**Contract**: FR-007: "Saver can close a goal whose balance is zero. A closed goal leaves the active
list, accepts no further entries and cannot be reopened; its transactions stay on record, and the goal
is renamed `<name> (closed on <date>)` so its original name can be reused. Admin account deletion
(FR-005) is the only route that removes goals." Update the non-goal "No editing or deleting past
deposits and withdrawals": the only exception is admin account deletion (FR-005). Keep the Socrates
note, adding that deletion was superseded by closing. Leave later-milestone requirements untouched.

#### 2. AGENTS.md domain rules

**File**: `AGENTS.md`

**Intent**: The append-only rule lists one exception, not two; describe closing.

**Contract**: Remove exception (1) (`ledger.goals.delete_goal`) and replace it with a sentence: a saver
closes a zero-balance goal with `ledger.goals.close_goal`; transactions are kept, the goal is renamed
with a "closed on <date>" suffix, and closed goals are excluded from all active reads and splits.
Exception left: admin account deletion (`ledger/accounts.py:delete_saver_account`).

#### 3. Test plan risk row

**File**: `context/foundation/test-plan.md`

**Intent**: Risk #1 says deleting a zero-balance goal removes its transactions; it now describes
closing.

**Contract**: Reword only the deletion sentences of risk #1 (what would prove protection, must
challenge, grounding and anti-pattern columns): closing a non-zero goal is refused; closing a zero
goal succeeds, keeps its transactions and leaves other goals untouched. Do not renumber risks.

### Success Criteria:

#### Automated Verification:

- No stale deletion references: `grep -rn "delete_goal\|goal_delete\|goal_for_deletion" ledger AGENTS.md context/foundation` returns nothing
- Full gate: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- PRD FR-007, the non-goal, AGENTS.md and test-plan risk #1 read consistently with the shipped
  behaviour

---

## Testing Strategy

### Unit Tests:

- Pure naming: `close_goal` suffix with date, same-day counter, 100-character name.
- Refusals: non-zero balance, missing goal, other saver's goal, already closed.

### Integration Tests:

- Against MariaDB 10.5 via `scripts/test.sh`: closing retains transactions; closed goals are excluded
  from movements, interest, fee and listing; `delete_saver_account` removes closed goals and their
  transactions; atomic rollback on a failed rename.
- Views: confirmation GET, POST success/refusal, 404s, login redirect, stale-form movement refusal.

### Manual Testing Steps:

1. Close a zero-balance goal from home and confirm it leaves the list and the total.
2. Create a new goal with the closed goal's old name.
3. Try a stale tab: open Money change, close the goal in another tab, submit a deposit.

## Performance Considerations

None. One extra nullable column filter on small per-saver tables.

## Migration Notes

`0005` adds a nullable column and widens a `VARCHAR`; existing rows are all active (`closed_at` NULL).
The pipeline only migrates forward and the change is non-destructive. There is no data to backfill:
goals deleted before this change are already gone.

## References

- Roadmap item: `context/foundation/roadmap.md` (S-13, `close-goal-instead-of-delete`)
- Superseded behaviour: `context/archive/2026-10-14-delete-empty-goal/plan-brief.md`
- Lock-before-read pattern: `ledger/goals.py:61-75` (`delete_goal`), `ledger/goals.py` (`apply_movements`)
- Lessons: `context/foundation/lessons.md` (run `scripts/verify.sh` synchronously; clear stale `.pyc`
  after a break-check restore)
- Out-of-plan addendum: commit `85c4f50` (movements table spacing: `.form-table` in
  `ledger/static/ledger/components.css`, class on `ledger/templates/ledger/money.html`) landed in this
  change's range. It is not part of S-13.

## Progress

> Convention: `- [ ]` pending, `- [x]` done. Append ` — <commit sha>` when a step lands. Do not rename step titles. See `references/progress-format.md`.

### Phase 1: Closed state and close service

#### Automated

- [x] 1.1 Migration generated and applies cleanly on MariaDB 10.5: `scripts/check.sh` and `scripts/test.sh` — 6c382af
- [x] 1.2 No model drift: `scripts/check.sh` reports no issues — 6c382af
- [x] 1.3 New service tests pass: `scripts/test.sh ledger.tests.test_goal_closing` — 6c382af
- [x] 1.4 Lint and type checks pass: `scripts/lint.sh`, `scripts/typecheck.sh` — 6c382af

#### Manual

- [x] 1.5 Reviewer reads `close_goal` and confirms the lock is taken before the balance read and the rename and `closed_at` write sit in the same atomic block — 6c382af

### Phase 2: Close flow in the UI

#### Automated

- [x] 2.1 View and home tests pass: `scripts/test.sh ledger.tests.test_goal_closing ledger.tests.test_home_goals ledger.tests.test_kitchen_sink` — c598a79
- [x] 2.2 Whole gate passes: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED` — c598a79
- [x] 2.3 `scripts/check.sh --deploy` passes — c598a79

#### Manual

- [x] 2.4 On `/ui/kitchen-sink/` (DEBUG on) the Close column renders with the same states as before — c598a79
- [x] 2.5 With `runserver`: create a goal with 0.00, close it from home; it disappears, the success notice shows, and a new goal with the same name can be created — c598a79
- [x] 2.6 Create, fund and fully withdraw a goal, then close it; the Close link is offered only at zero — c598a79
- [x] 2.7 Closing two same-named goals on the same day shows `(2)` on the second (verify in the shell or DB) — c598a79

### Phase 3: Docs and verification

#### Automated

- [x] 3.1 No stale deletion references: `grep -rn "delete_goal\|goal_delete\|goal_for_deletion" ledger AGENTS.md context/foundation` returns nothing — a6660f5
- [x] 3.2 Full gate: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED` — a6660f5

#### Manual

- [x] 3.3 PRD FR-007, the non-goal, AGENTS.md and test-plan risk #1 read consistently with the shipped behaviour — a6660f5
