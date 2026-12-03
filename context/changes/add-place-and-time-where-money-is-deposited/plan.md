# Places, Saver-Entered Deposit Time and Place-Scoped Splits (S-07 + S-14) Implementation Plan

## Overview

Every deposit and withdrawal names a **place** from a saver-managed list, deposits and withdrawals carry a
saver-entered date and time, and withdrawals are capped by the goal's balance **in that place**.
Interest and fee entries are recorded against one active place and split only across the goals
holding money there (S-14, folded into this change on 2026-12-02). The saver can look up the
smallest and largest single deposit per place on a date, and the home page shows a goal × place
matrix. A forward-only migration resets existing data, including saver accounts.

## Current State Analysis

- No place concept exists. A balance is the sum of a goal's `Transaction.amount_minor` rows and is
  computed goal-wide in five spots in [goals.py](../../../ledger/goals.py): `goals_with_balances`,
  `_balance_and_count`, the withdrawal cap in `apply_movements`, `apply_interest`, `apply_fee`.
- `Transaction.created_at` is `auto_now_add` ([models.py:42](../../../ledger/models.py)); a
  saver-entered deposit time cannot reuse it.
- `apply_movements` takes `dict[goal_id, amount]` for deposits and withdrawals, so it has no room
  for a place and allows one deposit plus one withdrawal per goal per call
  ([goals.py:90-134](../../../ledger/goals.py)). The UI exposes one action per goal row.
- Interest and fee rows are split by goal-wide balance and carry no place
  ([goals.py:141-221](../../../ledger/goals.py)). `split_proportionally` and
  `split_fee_oldest_first` are pure over a list of balances ([money.py:28-57](../../../ledger/money.py))
  and need no change.
- `delete_saver_account` removes transactions, then goals, then the user, because both FKs are
  `PROTECT` ([accounts.py:8-17](../../../ledger/accounts.py)); the admin deletion preview counts the
  same rows ([admin.py:49-65](../../../ledger/admin.py)).
- `TIME_ZONE='UTC'`, `USE_TZ=True` ([settings.py:156,160](../../../money_allocation/settings.py)); no
  per-saver zone exists.
- Latest migration is `0005_goal_closed_at`. No threaded or `TransactionTestCase` tests exist.
- PRD and AGENTS.md still say "no saver-supplied or back-dated timestamps" and per-goal-only
  deposits ([prd.md:153-157,217-218,265-266](../../foundation/prd.md)).

## Time rule

**Decision history.** 2026-12-02 (impl-review Phase 3, F3): the user ruled that an entry may not be dated before the
previous last transaction. Implemented in `20dfbcf` as a per-place bound. 2026-12-03: the user refined it, by their
own design choice and not a review finding, to the goal-and-place rule below, because a per-place bound also
blocked unrelated goals in the same place. Phases 3 and 4 as committed in `20dfbcf` carry the earlier rule;
the refinement is a follow-up commit.

Back-dating is bounded by what an entry changes, and every bound is inclusive and counts closed goals:

- Deposit, withdrawal, starting amount (one goal, one place): not earlier than that goal's latest entry in
  that place, and not earlier than the latest interest or fee in that place. A new goal has no history of
  its own, so only the place's latest interest or fee bounds its starting amount.
- Interest, fee (a whole place): not earlier than the latest entry of any goal and kind in that place.
- Other goals and other places are unconstrained. Example: after a deposit to goal 1 in place A on 02.01,
  a deposit to goal 2 in A or to goal 1 in B on 01.01 is allowed, goal 1 in A on 01.01 is refused; after an
  interest at B on 02.01 nothing at B can be dated before 02.01, while A stays open.
- Enforced by `_entry_time(saver, places, occurred_at)` where `places` maps each touched place to the set
  of goal ids it changes, or to `None` for a whole-place entry.

## Desired End State

- A saver manages places (add, retire only when no money is held in them, reactivate) on a Places page.
- Starting amounts, deposits and withdrawals take a place and an optional Polish-local date/time (blank = now);
  an entry cannot be in the future, and back-dating is bounded per goal and place (see Time rule below). Withdrawals
  are capped by the goal's balance in their place.
- Interest and fee take one active place; only goals holding money in that place take a share, in
  proportion to their balance in that place, with the existing round-down, largest-balance (interest)
  and oldest-first (fee) remainder rules. Entries are refused when the place holds no money or the fee
  exceeds the place total.
- A Deposit lookup page shows, for a chosen Polish-local date, the smallest and largest single deposit at each
  place (current and retired), across all goals including starting amounts and closed goals.
- Home shows each goal's total plus one column per active place.
- Verified by `scripts/verify.sh` ending in `VERDICT: ALL GATES PASSED`, and the manual end-to-end run in Phase 6.

### Key Discoveries:

- Every goal-place balance stays ≥ 0 because deposits and interest are positive, withdrawals are capped
  by the place balance and fee takes are bounded by each goal's balance in the place. So a goal total of
  0 implies every place balance is 0, and `close_goal` needs no change.
- Existing lock idiom: lock the goals in pk order, then read balances
  ([goals.py:96-99,148,181](../../../ledger/goals.py)). Under MariaDB REPEATABLE-READ a plain read
  before the lock would see a stale snapshot. The same idiom must extend to places.
- Admin deletion order is transactions → goals → user; places slot in between goals and user.
- Saver-owned models must never be registered in the Django admin (F-02 rule).
- Pre-existing test fixtures call `create_goal`/`apply_movements` in 12 modules and build `Transaction`
  rows directly in 3, so a required place breaks them all at once. Phases below keep the suite green by
  adding `place` nullable first and tightening it in Phase 4.

## What We're NOT Doing

- No renaming or deleting places, no editing or deleting past entries.
- No per-saver local time zone (added to the roadmap's Parked list), no `CONVERT_TZ`.
- No future-dated entries and no entry dated before the bounds of the time rule (a rule, see Overview and Time rule).
- No per-saver time zone; every typed entry time is Polish local time (Europe/Warsaw).
- No backfill of old data into a place; no built-in "unspecified" place.
- No history view (S-11), no messages (S-12), no admin access to places.
- No threaded concurrency tests; the lock order is covered by code review and the plan's Critical
  Implementation Details.
- No mobile layout work.

## Implementation Approach

Build bottom-up so each phase leaves `scripts/verify.sh` green: schema and place service first, then a
UI for places, then placed deposits/withdrawals, then placed interest/fee plus the NOT NULL tightening,
then lookup and home matrix, then docs. Balances stay derived (`Sum` grouped by goal and place); no
stored balance column. Business rules live in `ledger/goals.py` / a new `ledger/places.py`; views only
translate exceptions into form errors, as today. All phases land on one branch and merge to `main` only
after Phase 6, because a push to `main` auto-deploys and runs the destructive reset.

## Critical Implementation Details

- **State sequencing / locking**: every writer (deposits, withdrawals, interest, fee, goal creation with
  a starting amount) first locks the saver row (`_entry_time`), then goals in pk order, then the involved
  `Place` rows in pk order, using `select_for_update`, before any balance or active-state read. `retire_place`
  locks goals then the place and writes no entry, so it takes no saver lock. One consistent order
  prevents deadlock and makes "retire at zero" safe against a concurrent deposit under REPEATABLE-READ.
  `retire_place` locks all the saver's active goals plus the place.
- **Migration ordering**: MariaDB DDL is not transactional. Keep the destructive reset in its own
  migration (0006, data only) ahead of the schema migration (0007) so a failure is recoverable, and add the
  NOT NULL / check-constraint tightening as a later migration (0008) once all writers set the new fields.
  The reset must not delete the configured admin: delete only users with `is_staff=False` and
  `is_superuser=False`, which is the invariant `guard_admin_integrity` already enforces.

## Phase 1: Reset, place schema and place service

### Overview

Delete existing ledger data, add the `Place` model and nullable `place`/`occurred_at` on `Transaction`,
and provide the place service plus account-deletion support. No UI yet.

### Changes Required:

#### 1. Models

**File**: `ledger/models.py`

**Intent**: Add `Place` (owned by a saver, unique name per saver, server-set `retired_at` where NULL means
active, mirroring `Goal.closed_at`). Add nullable `Transaction.place` (FK, `PROTECT`) and nullable
`Transaction.occurred_at` (saver-entered or server now, for every kind).

**Contract**: `Place(saver FK PROTECT related_name='places', name CharField(100), created_at, retired_at
null editable=False)`, `UniqueConstraint(saver, name, name='unique_place_name_per_saver')`, ordering
`['created_at','id']`. Nullable for now; Phase 4 makes `place` and `occurred_at` required.

#### 2. Migrations

**Files**: `ledger/migrations/0006_reset_ledger_data.py`, `ledger/migrations/0007_places.py`

**Intent**: 0006 is data-only: delete transactions, then goals, then non-privileged users, using historical
models; irreversible (reverse is a no-op). 0007 creates `Place` and adds the two nullable `Transaction`
columns.

**Contract**: 0006 deletes `Transaction`, `Goal`, then `User` rows with `is_staff=False, is_superuser=False`
only; the configured admin row is untouched. 0006 depends on `0005_goal_closed_at` and the auth user
migration.

#### 3. Place service

**File**: `ledger/places.py` (new)

**Intent**: `create_place`, `retire_place`, `reactivate_place`, a reader for every place with its total, and
a reader for per-goal-per-place balances of the saver's active goals.

**Contract**: `retire_place` raises `PlaceNotFound` (missing, other saver's, or already retired) and
`PlaceNotEmpty` when the place total across all the saver's goals is not zero; locking per Critical
Implementation Details. `reactivate_place` only acts on a retired place. Place name uniqueness is
case-insensitive via the existing MariaDB collation; the form check and the `IntegrityError` mapping follow
the goals pattern.

#### 4. Account deletion and admin preview

**Files**: `ledger/accounts.py`, `ledger/admin.py`

**Intent**: Delete a saver's places after their goals and before the user; report the place count in the
admin deletion preview. Places are never registered in the admin.

**Contract**: order stays transactions → goals → places → user inside the same atomic block.

#### 5. Tests

**Files**: `ledger/tests/test_places.py` (new), `ledger/tests/test_accounts.py`,
`ledger/tests/test_admin_http.py`

**Intent**: Cover the service rules and the deletion/preview changes.

**Contract**: create and unique-per-saver name; retire refused with money in any goal, allowed at zero;
reactivate; isolation between savers; balances grouped by goal and place; deleting a saver removes places.

### Success Criteria:

#### Automated Verification:

- Place service tests pass: `scripts/test.sh ledger.tests.test_places`
- Account deletion and admin preview tests pass: `scripts/test.sh ledger.tests.test_accounts ledger.tests.test_admin_http`
- No pending model changes: `set -a; . ./.env; set +a; uv run python manage.py makemigrations --check --dry-run`
- All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- On local MariaDB seeded with a saver, goals and transactions, `migrate` deletes the saver, goals and transactions and keeps the configured admin, who can still sign in to `/admin/`

**Implementation Note**: After this phase passes automated verification, pause for manual confirmation before proceeding.

---

## Phase 2: Places management page

### Overview

Give the saver a Places page to add, retire and reactivate places.

### Changes Required:

#### 1. Form, views and routes

**Files**: `ledger/forms.py`, `ledger/views.py`, `ledger/urls.py`

**Intent**: A `PlaceForm` (name, max 100, case-insensitive duplicate check like `GoalForm`), a list view with
the add form, and POST-only retire/reactivate views that translate `PlaceNotFound` into 404 and
`PlaceNotEmpty` into a message.

**Contract**: routes `places/` (name `places`, GET list + POST add), `places/<int:pk>/retire/`
(`place_retire`), `places/<int:pk>/reactivate/` (`place_reactivate`), all behind `SaverRequiredMixin`. No
confirmation page because retiring is reversible.

#### 2. Template and home link

**Files**: `ledger/templates/ledger/places.html` (new), `ledger/templates/ledger/home.html`

**Intent**: List every place with its total and a retire/reactivate button, retired places visually
labelled; add a "Places" button to the home actions. Reuse existing classes (`card`, `data-table`,
`btn`, `field`); no `style=` attributes.

**Contract**: retired places are shown in the list so reactivation is possible; the retire button is
disabled display-only when the total is non-zero, and the service re-checks under lock.

#### 3. Tests

**File**: `ledger/tests/test_places_http.py` (new)

**Intent**: Cover list, add, duplicate (different case), retire refused with money, retire, reactivate,
other saver's place returns 404, anonymous redirected to login. Assert on text and order, not tag markup.

### Success Criteria:

#### Automated Verification:

- Places HTTP tests pass: `scripts/test.sh ledger.tests.test_places_http`
- All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- On `runserver`, add places, see a duplicate name in different case refused, retire and reactivate an empty place

**Implementation Note**: After this phase passes automated verification, pause for manual confirmation before proceeding.

---

## Phase 3: Placed deposits, withdrawals and starting amounts

### Overview

Deposits, starting amounts and withdrawals take a place and a saver-entered Polish-local time (blank = now); the
withdrawal cap is the goal's balance in that place.

> **Amendment 2026-12-03 (user decision):** entry times follow the goal-and-place "Time rule" at the top of this
> plan. Commit `26b6cbb` had no time bound, `20dfbcf` added a per-place bound, and a later follow-up commit refined
> it to goal-and-place. Review this phase against the Time rule, not against the earlier commits alone.

### Changes Required:

#### 1. Service

**File**: `ledger/goals.py`

**Intent**: `apply_movements` and `create_goal` accept a place and the saver's time, validate, lock and
write them. The withdrawal cap becomes the goal's balance in the chosen place.

**Contract**:
- `Movement(place_id, amount_minor)` replaces the bare amount in the `deposits` and `withdrawals`
  dicts (still keyed by goal id), plus one `occurred_at: datetime | None` for all deposits in the call;
  `None` means server now. `create_goal(saver, name, starting_minor, place_id=None, occurred_at=None)`
  requires a place when `starting_minor > 0`.
- Place must belong to the saver and be active (else a per-goal `MovementRejected` message, naming the
  place when known); `DepositTimeInFuture` is raised when `occurred_at` is after now.
- Deposits, withdrawals, interest and fees all write `occurred_at` (the entered time, or server now) through
  `_entry_time`, which locks the saver row, refuses a future time and a time before the goal-and-place or
  whole-place bound (see Time rule); server now is cut to the minute.
  transaction. The cap uses the pre-batch balance in that place; the pre-batch balance in that place;
  message: "Withdrawal exceeds the goal's balance in <place>."
- Locks: goals then places, per Critical Implementation Details.

#### 2. Forms, views and templates

**Files**: `ledger/forms.py`, `ledger/views.py`, `ledger/templates/ledger/money.html`,
`ledger/templates/ledger/goal_create.html`

**Intent**: Add a `place_<goal>` select per row (required only when an action is chosen) and one shared
date/time input ("Polish time, blank = now") on `MovementsForm`; add place and date/time to `GoalForm`
(place required only when the starting amount is non-zero). Extend the toggle script so choosing `-`
also disables that row's place select. If the saver has no active place, `MoneyChangeView`,
`MovementsView` and `EntryView` redirect to the Places page with a notice, like the no-goals redirect.

**Contract**: `MovementsForm(goals, places)` and `GoalForm(saver, places)`; `movements()` returns the
`Movement` dicts and the parsed time. Time field is the five-part dd-mm-yyyy, hh:mm input
(`DepositTimeField`), read as Polish local time. The view
maps `DepositTimeInFuture` to a form error on the time field. The interest/fee form is untouched here.

#### 3. Test fixtures and cap tests

**Files**: `ledger/tests/support.py` (new, `make_place` helper) and the 12 modules that call
`create_goal`/`apply_movements`; `test_movements.py`, `test_goal_creation.py`, `test_home_movements.py`

**Intent**: Give fixtures a place so they keep passing, and add the per-place cap cases: goal with 100 in
place A and 50 in B can withdraw 100 from A, is refused 101 from A although its total is 150, and a
withdrawal from B does not change A's cap; one bad row among several rejects only that row and writes
nothing; foreign or retired place ids are refused; future time refused; blank time stored as server now;
a saver time is stored on withdrawals as well as deposits; the time rule holds (an entry is refused before the
same goal's latest entry in the same place or before the place's latest interest or fee, while another goal or
another place stays open; an interest or fee is refused before any entry in its place). Keep the existing same-batch service-level case
(`test_deposit_in_same_batch_does_not_raise_withdrawal_cap`) re-aimed at per-place balances; it is not
reachable from the UI, which offers one action per goal row.

### Success Criteria:

#### Automated Verification:

- Movement service tests pass: `scripts/test.sh ledger.tests.test_movements`
- Goal creation tests pass: `scripts/test.sh ledger.tests.test_goal_creation`
- Money form HTTP tests pass: `scripts/test.sh ledger.tests.test_home_movements`
- Full suite passes with re-aimed fixtures: `scripts/test.sh`
- All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- Deposit into two places with a back-dated time, then try to withdraw one cent more than a place holds while the goal total is higher: refused with the place named
- Choosing `-` on a row disables its amount and place fields
- Creating a goal with a starting amount requires a place and a date/time defaults to now when blank

**Implementation Note**: After this phase passes automated verification, pause for manual confirmation before proceeding.

---

## Phase 4: Place-scoped interest and fee

### Overview

Interest and fee are recorded against one active place and split only across the goals holding money
there. The migration then makes `place` required.

> **Amendment 2026-12-03 (user decision):** the time rule is goal-and-place, not per place. See "Time rule" at the top.
> Commit `20dfbcf` implemented the per-place version of it; a later follow-up commit refined it. Review this
> phase against the Time rule, not against `20dfbcf` alone.

### Changes Required:

#### 1. Service

**File**: `ledger/goals.py`

**Intent**: `apply_interest` and `apply_fee` take a place, lock goals then the place, read each active
goal's balance **in that place**, split only across goals with a positive balance there, and write rows
carrying the place.

**Contract**: `apply_interest(saver, place_id, amount_minor)` and `apply_fee(saver, place_id, amount_minor)`.
Reuse `split_proportionally` and `split_fee_oldest_first` unchanged, feeding per-place balances (fee still
ordered by goal `created_at`, pk). Rejections: interest when the place total is 0; fee when the place total
is 0 or smaller than the fee ("more than the money in this place"); unknown, foreign or retired place.
Never use a goal's total balance: a goal holding money in several places contributes only its balance in the
chosen place, because reading the wrong balance still sums correctly and is wrong silently.

#### 2. Form, view and template

**Files**: `ledger/forms.py`, `ledger/views.py`, `ledger/templates/ledger/money.html`

**Intent**: `EntryForm` gains a required `place` select of active places; `EntryView` passes it through.

**Contract**: `EntryForm(places=...)`; the type choice and amount fields stay as they are.

#### 3. Tightening migration

**File**: `ledger/migrations/0008_require_place.py` (new)

**Intent**: Make `Transaction.place` and `Transaction.occurred_at` NOT NULL, now that every kind takes a time.

**Contract**: `place` and `occurred_at` NOT NULL, with no kind-based constraint, since every entry kind sets
both; `amount_sign_matches_kind` is unchanged. Safe because every writer now sets both.

#### 4. Tests

**Files**: `test_interest.py`, `test_fee.py`, `test_home_interest.py`, `test_home_fee.py`,
`test_goal_models.py`, `test_fee_kind.py`

**Intent**: Re-aim the existing split tests at per-place balances and add: shares sum exactly to the amount
within a place; goals not holding money in the place get no row; the same goal in two places uses only the
chosen place's balance; interest rejected at a zero-total place; fee above the place total rejected even
when the account total would cover it; fee remainder goes oldest goal first among the place's holders and
never drives a goal-place balance negative; retired place refused; constraint tests for `place` NOT NULL
and `occurred_at` (every kind takes a time); closing a goal at total 0 holds after multi-place activity.

### Success Criteria:

#### Automated Verification:

- Interest tests pass: `scripts/test.sh ledger.tests.test_interest ledger.tests.test_home_interest`
- Fee tests pass: `scripts/test.sh ledger.tests.test_fee ledger.tests.test_home_fee ledger.tests.test_fee_kind`
- Model constraint tests pass: `scripts/test.sh ledger.tests.test_goal_models`
- No pending model changes: `set -a; . ./.env; set +a; uv run python manage.py makemigrations --check --dry-run`
- All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- Record interest at a place where two goals hold money; a goal holding money only elsewhere gets nothing and the shares sum to the amount entered
- A fee larger than that place's total is refused even though the account total is larger

**Implementation Note**: After this phase passes automated verification, pause for manual confirmation before proceeding.

---

## Phase 5: Deposit lookup and home matrix

### Overview

Add the per-date min/max deposit lookup and the goal × place matrix on home.

### Changes Required:

#### 1. Lookup service, form, view and template

**Files**: `ledger/places.py`, `ledger/forms.py`, `ledger/views.py`, `ledger/urls.py`,
`ledger/templates/ledger/deposit_lookup.html` (new)

**Intent**: For a chosen Polish-local date, return per place the smallest and largest single deposit, across all
goals including starting amounts and closed goals; interest and withdrawals are excluded. Retired places
appear, labelled. Only places with deposits that date are listed.

**Contract**: route `deposits/lookup/` (name `deposit_lookup`), GET `date_0`, `date_1`, `date_2` (day, month, year; three
parts chosen by the user, same as the entry date), default today in Polish time; invalid date shows a form error; empty result shows "No deposits on this date." Query uses the half-open
range `[date 00:00, next day 00:00)` in Polish local time (converted to UTC for the query) over `kind='deposit'`
on `occurred_at`, filtered to the saver's goals.

#### 2. Home matrix

**Files**: `ledger/views.py`, `ledger/templates/ledger/home.html`

**Intent**: Keep the Balance (goal total) column and add one column per active place, always shown, with
each goal's balance in that place; add a "Deposit lookup" button to the home actions.

**Contract**: cells come from the Phase 1 per-goal-per-place balance reader; retired places hold no money so
they are not shown; no places means no extra columns. Reuse existing classes. If a new component class or
token is genuinely needed, add it to `components.css`/`theme.css` and show it in the kitchen sink states.

#### 3. Tests

**Files**: `ledger/tests/test_deposit_lookup.py` (new), `ledger/tests/test_home_goals.py`,
`ledger/tests/test_kitchen_sink.py` (only if the kitchen sink changed)

**Intent**: Lookup: min/max per place on a date, other dates and other savers excluded, interest and
withdrawals excluded, starting amount and closed goal included, retired place included, back-dated deposit
lands on its entered date, midnight boundaries. Home: place columns, per-place amounts and unchanged total.

### Success Criteria:

#### Automated Verification:

- Lookup tests pass: `scripts/test.sh ledger.tests.test_deposit_lookup`
- Home tests pass: `scripts/test.sh ledger.tests.test_home_goals`
- Kitchen sink test passes: `scripts/test.sh ledger.tests.test_kitchen_sink`
- All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- Desktop-width screenshot of the lookup page for a date with deposits at an active and a retired place
- Home matrix lists every active place with zeros where a goal holds nothing and the Balance column equals the sum of its row

**Implementation Note**: After this phase passes automated verification, pause for manual confirmation before proceeding.

---

## Phase 6: Docs, roadmap fold and full verification

### Overview

Update the rules documents and roadmap to match the behaviour, then verify the whole flow on MariaDB.

### Changes Required:

#### 1. PRD

**File**: `context/foundation/prd.md`

**Intent**: Update FR-006, FR-010 to FR-013, add functional requirements for place management and the
deposit lookup, rewrite the Business Logic split rules per place, and narrow the "no saver-supplied or
back-dated transaction dates" non-goal to the rule that every entry takes a saver time, never in the future and
never before the goal-and-place / whole-place bounds of the time rule (Polish local time). Note that admin deletion also removes places.

**Contract**: numbering continues after FR-013; preserve the existing Socrates-note format.

#### 2. AGENTS.md

**File**: `AGENTS.md`

**Intent**: Replace the domain rules that this change supersedes: interest and fee splits per place and
among goals holding money there, deposits and withdrawals per goal and place, saver-entered deposit and withdrawal time,
withdrawals and fee splits never negative per goal-place, and admin deletion also removing places.

#### 3. Roadmap

**File**: `context/foundation/roadmap.md`

**Intent**: The S-14 fold, the S-11/S-12 prerequisite changes, the stale S-11 note and the Parked
"Saver local time zone for deposit dates" entry were already applied to the roadmap during planning
(2026-12-02). This phase only verifies them and, once the change lands, leaves status changes to
`/10x-implement` and `/10x-archive`.

### Success Criteria:

#### Automated Verification:

- All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- PRD and AGENTS.md no longer contradict the code on timestamps, splits and place caps
- Roadmap has no S-14 row, S-11 and S-12 depend on S-07, and Parked lists the local time zone idea
- End to end on local MariaDB after the reset: create a saver, add places, create a goal with a starting amount, deposit and withdraw, record interest and a fee at a place, run the lookup, check the home matrix
- Before merging to `main`: confirm the operator accepts that the auto-deploy resets live data and deletes saver accounts, and the admin will recreate them

**Implementation Note**: After this phase passes automated verification, pause for manual confirmation before proceeding.

---

## Testing Strategy

### Unit Tests:

- Service rules on MariaDB 10.5: per-place cap, place-scoped splits (exact sum, remainder rules),
  retire-at-zero, future-time rejection, goal total ≥ 0 invariants.
- Pure split functions stay as tested in `test_money.py`.

### Integration Tests:

- HTTP tests for Places, money forms, goal creation, lookup and home matrix (text and order, not markup).

### Manual Testing Steps:

1. Run the Phase 6 end-to-end flow on local MariaDB.
2. Retire a place with money and see it refused; withdraw it to zero and retire it; reactivate it.
3. Back-date a deposit and confirm the lookup shows it on the entered date.

## Performance Considerations

Balances are aggregated per goal and place on read; scale is a dozen to a few dozen savers, so no index or
stored balance is added.

## Migration Notes

0006 deletes all goals, transactions and non-admin users on the live database, irreversibly, with no staging
server. A push to `main` auto-deploys it. After deploy the admin recreates every saver account. 0008 only
runs safely after 0007 and the code that sets `place` is deployed together, which one merge guarantees.

## References

- Related research: `context/changes/add-place-and-time-where-money-is-deposited/research.md`
- Roadmap items: S-07 and S-14 in `context/foundation/roadmap.md`
- Lock idiom: `ledger/goals.py:96-99`; deletion order: `ledger/accounts.py:8-17`
- Previous slice structure: `context/archive/2026-11-30-close-goal-instead-of-delete/plan.md`

## Progress

> Convention: `- [ ]` pending, `- [x]` done. Append ` — <commit sha>` when a step lands. Do not rename step titles. See `references/progress-format.md`.

### Phase 1: Reset, place schema and place service

#### Automated

- [x] 1.1 Place service tests pass: `scripts/test.sh ledger.tests.test_places` — 16d3277
- [x] 1.2 Account deletion and admin preview tests pass: `scripts/test.sh ledger.tests.test_accounts ledger.tests.test_admin_http` — 16d3277
- [x] 1.3 No pending model changes: `set -a; . ./.env; set +a; uv run python manage.py makemigrations --check --dry-run` — 16d3277
- [x] 1.4 All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED` — 16d3277

#### Manual

- [x] 1.5 On local MariaDB seeded with a saver, goals and transactions, `migrate` deletes the saver, goals and transactions and keeps the configured admin, who can still sign in to `/admin/` — 16d3277

### Phase 2: Places management page

#### Automated

- [x] 2.1 Places HTTP tests pass: `scripts/test.sh ledger.tests.test_places_http` — 7ce6034
- [x] 2.2 All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED` — 7ce6034

#### Manual

- [x] 2.3 On `runserver`, add places, see a duplicate name in different case refused, retire and reactivate an empty place — 7ce6034

### Phase 3: Placed deposits, withdrawals and starting amounts

#### Automated

- [x] 3.1 Movement service tests pass: `scripts/test.sh ledger.tests.test_movements` — 26b6cbb
- [x] 3.2 Goal creation tests pass: `scripts/test.sh ledger.tests.test_goal_creation` — 26b6cbb
- [x] 3.3 Money form HTTP tests pass: `scripts/test.sh ledger.tests.test_home_movements` — 26b6cbb
- [x] 3.4 Full suite passes with re-aimed fixtures: `scripts/test.sh` — 26b6cbb
- [x] 3.5 All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED` — 26b6cbb

#### Manual

- [x] 3.6 Deposit into two places with a back-dated time, then try to withdraw one cent more than a place holds while the goal total is higher: refused with the place named — 26b6cbb
- [x] 3.7 Choosing `-` on a row disables its amount and place fields — 26b6cbb
- [x] 3.8 Creating a goal with a starting amount requires a place and a date/time defaults to now when blank — 26b6cbb

### Phase 4: Place-scoped interest and fee

#### Automated

- [x] 4.1 Interest tests pass: `scripts/test.sh ledger.tests.test_interest ledger.tests.test_home_interest` — 20dfbcf
- [x] 4.2 Fee tests pass: `scripts/test.sh ledger.tests.test_fee ledger.tests.test_home_fee ledger.tests.test_fee_kind` — 20dfbcf
- [x] 4.3 Model constraint tests pass: `scripts/test.sh ledger.tests.test_goal_models` — 20dfbcf
- [x] 4.4 No pending model changes: `set -a; . ./.env; set +a; uv run python manage.py makemigrations --check --dry-run` — 20dfbcf
- [x] 4.5 All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED` — 20dfbcf

#### Manual

- [x] 4.6 Record interest at a place where two goals hold money; a goal holding money only elsewhere gets nothing and the shares sum to the amount entered — ebcb50a
- [x] 4.7 A fee larger than that place's total is refused even though the account total is larger — ebcb50a

### Phase 5: Deposit lookup and home matrix

#### Automated

- [x] 5.1 Lookup tests pass: `scripts/test.sh ledger.tests.test_deposit_lookup` — cf1fee0
- [x] 5.2 Home tests pass: `scripts/test.sh ledger.tests.test_home_goals` — cf1fee0
- [x] 5.3 Kitchen sink test passes: `scripts/test.sh ledger.tests.test_kitchen_sink` — cf1fee0
- [x] 5.4 All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED` — cf1fee0

#### Manual

- [ ] 5.5 Desktop-width screenshot of the lookup page for a date with deposits at an active and a retired place
- [ ] 5.6 Home matrix lists every active place with zeros where a goal holds nothing and the Balance column equals the sum of its row

### Phase 6: Docs, roadmap fold and full verification

#### Automated

- [ ] 6.1 All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual

- [ ] 6.2 PRD and AGENTS.md no longer contradict the code on timestamps, splits and place caps
- [ ] 6.3 Roadmap has no S-14 row, S-11 and S-12 depend on S-07, and Parked lists the local time zone idea
- [ ] 6.4 End to end on local MariaDB after the reset: create a saver, add places, create a goal with a starting amount, deposit and withdraw, record interest and a fee at a place, run the lookup, check the home matrix
- [ ] 6.5 Before merging to `main`: confirm the operator accepts that the auto-deploy resets live data and deletes saver accounts, and the admin will recreate them
