# Places, Saver-Entered Deposit Time and Place-Scoped Splits (S-07 + S-14) Implementation Plan

## Overview

Every deposit and withdrawal names a **place** from a saver-managed list, deposits and withdrawals carry a
saver-entered date and time, and withdrawals are capped by the goal's balance **in that place**.
Interest and fee entries are recorded against one active place and split only across the goals
holding money there (S-14, folded into this change on 2026-12-02). The saver can look up the
smallest and largest single deposit per place on a date, and the home page shows a goal × place
matrix. A forward-only migration resets existing data, including saver accounts.

> **Amendment 2026-12-08 (user decisions, Phases 6–11):** the separate Places and Deposit lookup pages become one
> "Places deposit lookup" page that shows each place's largest balance on a chosen date, its current balance and its
> status as of that date (the min/max single deposit view is dropped). Place creation, retiring and reactivating, and
> goal closing take a saver-entered time. Adding a place moves onto the goal page. The money forms are reshaped and
> styled. See "Amendment 2026-12-08" below.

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

## Amendment 2026-12-08

User decisions taken when reworking the screens after Phase 5. They supersede earlier text where they conflict
(the Places page of Phase 2, the min/max lookup of Phase 5, the lookup page and "Places" button of Phases 2 and 5).

**Place history and times**

- Every place has a status log: `opened`, `retired`, `reactivated` events, each with a saver-entered time
  (Polish local time, blank = now, never in the future, to the minute). History is append-only and never
  overwritten.
- An event must be **strictly later** than the place's previous event (open → retire → reactivate …).
- A retire time cannot be earlier than the place's latest money entry by `occurred_at` (inclusive). Retiring needs
  a zero total now, so that latest entry is the one that brought the balance to zero for good: a time at which the balance
  was zero earlier but money came in later is refused (zero on 01.01, deposit 05.01, withdrawal 06.01: retiring at 03.01 is
  refused, 06.01 or later is accepted). An entry into a place (deposit,
  withdrawal, starting amount, interest, fee) cannot be earlier than that place's latest `opened` or `reactivated`
  time (inclusive), so no money lands before a place exists or while it was retired. These two bounds extend the Time rule above.
- Goal closing takes a saver-entered time (Polish local time, blank = now, never in the future) set on the
  confirmation page. It cannot be earlier than the goal's latest entry in any place by `occurred_at` (inclusive), which is the
  moment its balance last reached zero: a time at which the balance was zero earlier but rose again afterwards is
  refused (the same 01.01 / 05.01 / 06.01 example applies per goal). A goal with no entries has no lower bound. The "closed on <date>" name suffix uses the
  Polish-local date of that time.

**Places deposit lookup page** (replaces the Places and Deposit lookup pages)

- One table, one row per place that existed on the selected date (its `opened` time is before the end of that day):
  `Place`, `Date largest balance`, `Current balance`, `Status`, `Action`.
- The date form at the top defaults to today (Polish time); a "Set to today" button resets it. A future date is
  refused with a form error and no table.
- Today shows all five columns. A past date hides `Current balance` and `Action`. `Status` is the status as of the end
  of the selected date; for today it is the current status.
- `Date largest balance` replays the place's entries dated on that day in (`occurred_at`, `id`) order, starting from
  the balance carried in from earlier days, and takes the maximum over the carried-in balance and every balance after
  an entry. Deposits written before withdrawals in one Apply are therefore replayed deposit first. A date on which the
  place has no entry shows `—`. Worked example: carried-in 4000, +1000 then −2000 gives 4000 → 5000 → 3000, largest
  5000; −2000 then +1000 gives 4000 → 2000 → 3000, largest 4000.
- The balance counts all four entry kinds, every goal (closed goals included).
- Retire and reactivate happen here, sharing one time field under the table.

**Forms**

- Place dropdowns have no blank `---------` option anywhere; the first active place (by creation order) is
  preselected. Goal creation labels it `Place`, required only when the starting amount is non-zero.
- Interest/Fee is one table row (`Interest/Fee`, `Place`, `Amount`) with the date/time field below it, like Deposit or withdraw.
- Table controls on the money page use the Ocean Breeze styling.
- Add place sits on the same page as Add goal; the home button is "Add goal/place". Home button order:
  `Add goal/place`, `Places deposit lookup`, `Record money change`, `Change password`, `Sign out`.

## Desired End State

- A saver manages places (add on the goal/place page; retire only when no money is held in them, and reactivate, on
  the Places deposit lookup page; see Amendment 2026-12-08 for the superseded Places page).
- Starting amounts, deposits and withdrawals take a place and an optional Polish-local date/time (blank = now);
  an entry cannot be in the future, and back-dating is bounded per goal and place (see Time rule below). Withdrawals
  are capped by the goal's balance in their place.
- Interest and fee take one active place; only goals holding money in that place take a share, in
  proportion to their balance in that place, with the existing round-down, largest-balance (interest)
  and oldest-first (fee) remainder rules. Entries are refused when the place holds no money or the fee
  exceeds the place total.
- A Places deposit lookup page shows, for a chosen Polish-local date, each place's largest balance that day, its
  status as of that date and, for today, its current balance with retire/reactivate actions (Amendment 2026-12-08;
  this replaces the min/max deposit view built in Phase 5).
- Home shows each goal's total plus one column per active place.
- Verified by `scripts/verify.sh` ending in `VERDICT: ALL GATES PASSED`, and the manual end-to-end run in Phase 11.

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
- No min/max single-deposit view any more, and no opening-balance figure shown on its own: a date without an entry
  shows `—` (Amendment 2026-12-08).
- No remembered "last used" place; the first active place is the default. No redirects from the removed `goals/new/`,
  `places/` and `deposits/lookup/` routes.
- No place or goal rename, and no edit of a place's status history.

## Implementation Approach

Build bottom-up so each phase leaves `scripts/verify.sh` green: schema and place service first, then a
UI for places, then placed deposits/withdrawals, then placed interest/fee plus the NOT NULL tightening,
then lookup and home matrix, then docs. Balances stay derived (`Sum` grouped by goal and place); no
stored balance column. Business rules live in `ledger/goals.py` / a new `ledger/places.py`; views only
translate exceptions into form errors, as today. All phases land on one branch and merge to `main` only
after Phase 11 (docs and verification, the former Phase 6), because a push to `main` auto-deploys and runs the destructive reset.
Phases 6–10 amend the delivered Phases 1–5 (2026-12-08) and keep the same one-branch rule.

## Critical Implementation Details

- **State sequencing / locking**: every writer (deposits, withdrawals, interest, fee, goal creation with
  a starting amount) first locks the saver row (`_entry_time`), then goals in pk order, then the involved
  `Place` rows in pk order, using `select_for_update`, before any balance or active-state read. One consistent
  order prevents deadlock and makes "retire at zero" safe against a concurrent deposit under REPEATABLE-READ.
  `retire_place` locks all the saver's active goals plus the place. **Amendment 2026-12-08:** `create_place`,
  `retire_place`, `reactivate_place` and `close_goal` now compare their entered time with entries or status events, so
  they take the saver-row lock first, like the entry writers; otherwise a concurrent entry could pass its bound
  check against a stale status event.
- **Migration ordering**: MariaDB DDL is not transactional. Keep the destructive reset in its own
  migration (0006, data only) ahead of the schema migration (0007) so a failure is recoverable, and add the
  NOT NULL / check-constraint tightening as a later migration (0008) once all writers set the new fields.
  The reset must not delete the configured admin: delete only users with `is_staff=False` and
  `is_superuser=False`, which is the invariant `guard_admin_integrity` already enforces. The status-log schema
  and its backfill (Amendment 2026-12-08) are one later migration, `0010_place_status_events`.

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

> **Superseded 2026-12-08:** the Places page is removed in Phases 9–10 (add place moves to the goal/place page,
> retire/reactivate to the Places deposit lookup page). Phase 2 stays as delivered history.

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

> **Superseded 2026-12-08:** the min/max deposit lookup is replaced by the Places deposit lookup page in Phase 10;
> the home matrix stays. Progress row 5.5 (screenshot of the old lookup page) is therefore obsolete: when Phase 10
> lands, flip it `[x]` with the note "superseded by Phase 10" instead of running it.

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

## Phase 6: Place status log and entered place times

> **Added 2026-12-08** (see "Amendment 2026-12-08"). Phases 6–10 amend delivered work; each leaves `scripts/verify.sh` green.

### Overview

Record a status log per place, let place creation, retiring and reactivating take a saver-entered time, and extend
the time rule with the place-status bounds. Backend only; the forms and pages follow in Phases 9 and 10.

### Changes Required:

#### 1. Model and migration

**Files**: `ledger/models.py`, `ledger/migrations/0010_place_status_events.py` (new)

**Intent**: Add an append-only status log for places. Backfill it so existing places have history: an `opened` event
at each place's `created_at` and, for a place retired at migration time, a `retired` event at its `retired_at`.
Reactivations before this migration are unknown and are not invented.

**Contract**: `PlaceStatusEvent(place FK PROTECT related_name='status_events', kind` TextChoices `opened|retired|reactivated`,
`occurred_at` DateTimeField, `created_at` auto_now_add)`, ordering `['occurred_at','id']`. `Place.retired_at` stays
and mirrors the latest `retired` event's time while the place is retired (NULL when active); `Place.created_at` stays
the record time and the ordering key. Not registered in the admin.

#### 2. Place service

**File**: `ledger/places.py`

**Intent**: `create_place`, `retire_place` and `reactivate_place` take an optional `occurred_at` (blank = now, to the
minute), append the matching event, and enforce the times. Each takes the saver-row lock first (Critical Implementation Details).

**Contract**: `create_place(saver, name, occurred_at=None)`, `retire_place(saver, place_id, occurred_at=None)`,
`reactivate_place(saver, place_id, occurred_at=None)`. A future time raises `DepositTimeInFuture`; a time not strictly
later than the place's previous event, or (retire only) earlier than the place's latest entry of any kind, raises
`EntryTimeTooEarly` with a message naming the place. `retire_place` keeps `PlaceNotFound` and `PlaceNotEmpty` and
sets `retired_at` to the entered time; `reactivate_place` clears it. Reuse the exception classes from `ledger/goals.py`.

#### 3. Time rule for entries

**File**: `ledger/goals.py`

**Intent**: Extend `_entry_time` so an entry into a place is refused earlier than that place's latest `opened` or
`reactivated` event (inclusive), for goal-and-place entries and for whole-place interest and fee alike.

**Contract**: same signature and exceptions as today; one more `EntryTimeTooEarly` message ("cannot be earlier than
<place> was opened or reactivated"). Starting amounts in `create_goal` go through the same path.

#### 4. Account deletion and admin preview

**Files**: `ledger/accounts.py`, `ledger/admin.py`

**Intent**: Delete a saver's place status events before their places (PROTECT), inside the existing atomic block.

**Contract**: order stays transactions → goals → place events → places → user. The preview counts are unchanged.

#### 5. Tests

**Files**: `ledger/tests/test_places.py`, `ledger/tests/test_accounts.py`, `ledger/tests/test_movements.py`,
`ledger/tests/test_interest.py`, `ledger/tests/support.py`

**Intent**: Cover the log and the new bounds; give the `make_place` helper an optional open time.

**Contract**: opened event written on create; retire and reactivate append events and keep `retired_at` in step;
a time equal to the previous event is refused, a later one accepted; a future time is refused; retire earlier than
the place's latest entry is refused, equal is accepted, including a time inside an earlier zero-balance window
(zero, deposit, withdrawal back to zero: a time between the start and the deposit is refused); a deposit earlier than the place's `opened` time and one inside
a retired-then-reactivated window are refused, and the same time as the event is accepted; interest and fee obey the
same bound; saver deletion removes events; the migration backfill (an `opened` event per place, a `retired` event for
a retired place) is covered by a migration test or by a dedicated data check.

### Success Criteria:

#### Automated Verification:

- Place service tests pass: `scripts/test.sh ledger.tests.test_places ledger.tests.test_accounts`
- Time-rule tests pass: `scripts/test.sh ledger.tests.test_movements ledger.tests.test_interest ledger.tests.test_fee`
- No pending model changes: `set -a; . ./.env; set +a; uv run python manage.py makemigrations --check --dry-run`
- All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- On local MariaDB with a retired place, `migrate` leaves it retired and the status log holds its `opened` and `retired` events

**Implementation Note**: After this phase passes automated verification, pause for manual confirmation before proceeding.

---

## Phase 7: Goal closing time

### Overview

Closing a goal takes a saver-entered time, set on the confirmation page.

### Changes Required:

#### 1. Service

**File**: `ledger/goals.py`

**Intent**: `close_goal` stamps `closed_at` with the entered time instead of server now, refusing a future time and a
time earlier than the goal's latest entry in any place (the moment its balance last reached zero; inclusive, closed
places included). A goal with no entries has no lower bound. It takes the saver-row lock first, then the goal.

**Contract**: `close_goal(saver, goal_id, occurred_at=None)`; blank = now to the minute; raises `DepositTimeInFuture`
or `EntryTimeTooEarly`. The `(closed on <date>)` name suffix uses the Polish-local date of `closed_at`, replacing
`timezone.localdate()`.

#### 2. Form, view and template

**Files**: `ledger/forms.py`, `ledger/views.py`, `ledger/templates/ledger/goal_close.html`

**Intent**: A date/time input on the confirmation page (same widget and Polish-time wording as the other entries),
shown only when the goal can be closed; time errors appear on that field and the page re-renders.

**Contract**: `GoalCloseForm` with `occurred_at = occurred_at_field(label='Closing date and time (Polish time, blank = now)')`.
`GoalCloseView.post` maps `DepositTimeInFuture` and `EntryTimeTooEarly` to a field error, keeping `GoalNotFound` → 404
and `GoalNotEmpty` → the existing re-render.

#### 3. Tests

**Files**: `ledger/tests/test_goal_closing.py`

**Intent**: Cover the new time rule and the suffix date; re-aim existing assertions on the suffix date.

**Contract**: blank closes at now; a typed time is stored; future refused; earlier than the goal's latest entry (in any
of its places) refused, equal accepted, including a time inside an earlier zero-balance window (zero, deposit,
withdrawal back to zero: a time before the deposit or between deposit and withdrawal is refused, one at the withdrawal accepted), and the bound uses `occurred_at`, not recording order (a back-dated entry recorded last does not become the bound); a goal with no entries accepts any past time; suffix uses the Polish-local date
of the entered time (a time just after Polish midnight whose UTC date is the previous day); the page shows the time field only for a zero balance.

### Success Criteria:

#### Automated Verification:

- Goal closing tests pass: `scripts/test.sh ledger.tests.test_goal_closing`
- All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- Close a goal with a back-dated time at or after its last entry; an earlier time and a future time are refused with a message on the time field

**Implementation Note**: After this phase passes automated verification, pause for manual confirmation before proceeding.

---

## Phase 8: Money forms reshape

### Overview

One-row Interest/Fee form, no blank Place option anywhere, and Ocean Breeze styling on the table controls.

### Changes Required:

#### 1. Place dropdowns

**File**: `ledger/forms.py`

**Intent**: Remove the blank `---------` choice from `place_choices` so every Place select (Deposit or withdraw rows,
Interest/Fee, goal creation) lists only active places, with the first active place preselected. Rename the goal form's
label from "Place for the starting amount" to "Place".

**Contract**: `place_choices(places)` returns `(pk, name)` pairs only; each place field gets `initial` = first
active place's pk (none when there are no places). The row toggle script and `MovementsForm.clean` keep working
(a `-` row's select is still disabled and not posted). `GoalForm`: place is still validated only when the starting amount is
non-zero; with no active place the select is empty and a non-zero starting amount is refused with "Choose a place
for the starting amount." (the add-place form arrives in Phase 9).

#### 2. Interest/Fee row

**Files**: `ledger/forms.py`, `ledger/templates/ledger/money.html`

**Intent**: Render the Add interest or fee form as a table like Deposit or withdraw: one row with `Interest/Fee`,
`Place` and `Amount` columns, then the date/time field and Apply below it.

**Contract**: `EntryForm` field order `entry_type, place, amount, occurred_at`; header cells `Interest/Fee`, `Place`,
`Amount`; the type select's options stay `Interest` and `Fee`, default Interest; per-cell errors as in the movements table.

#### 3. Ocean Breeze controls in tables

**Files**: `ledger/static/ledger/components.css`, `ledger/templates/ledger/kitchen_sink.html`

**Intent**: The inputs and selects inside `.form-table` look like those inside `.field` (surface background, border,
radius, font, spacing; focus and disabled states already come from the shared rules). Use the existing tokens.

**Contract**: extend the `.field input, .field select` rule to `.form-table input, .form-table select`; no `style=`
attributes, no new colours. Make the kitchen sink's table rows exercise the same controls in the seven states.

#### 4. Tests

**Files**: `ledger/tests/test_home_movements.py`, `ledger/tests/test_home_interest.py`, `ledger/tests/test_home_fee.py`,
`ledger/tests/test_goal_creation.py`, `ledger/tests/test_kitchen_sink.py`

**Intent**: Assert on text and order, not markup.

**Contract**: no Place select offers an empty choice and the first active place is preselected; the Interest/Fee form
renders `Interest/Fee`, `Place`, `Amount` in that order; goal form label reads "Place"; a starting amount with no
active place is refused.

### Success Criteria:

#### Automated Verification:

- Money form tests pass: `scripts/test.sh ledger.tests.test_home_movements ledger.tests.test_home_interest ledger.tests.test_home_fee ledger.tests.test_goal_creation`
- Kitchen sink test passes: `scripts/test.sh ledger.tests.test_kitchen_sink`
- All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- Desktop-width screenshot of the Record money change page: both tables use the same styled selects and inputs, Interest/Fee is one row, no `---------` anywhere
- `/ui/kitchen-sink/` shows the table controls in all seven states

**Implementation Note**: After this phase passes automated verification, pause for manual confirmation before proceeding.

---

## Phase 9: Add goal/place page

### Overview

Add place moves onto the goal creation page, which becomes the "Add goal/place" page; the place form takes an entered time.

### Changes Required:

#### 1. Forms, view and route

**Files**: `ledger/forms.py`, `ledger/views.py`, `ledger/urls.py`

**Intent**: One page and one URL carrying two separate forms, each with its own submit button. Rename the page's
route to match. Adding a place takes an optional Polish-time opening time.

**Contract**: route `goals-places/new/`, name `goal_place_create`, replacing `goals/new/` (`goal_create`), with no
redirect; view `GoalPlaceCreateView` (renamed from `GoalCreateView`). The place form uses prefix `place` so both
`name` fields coexist, and a submit button named `add_place` selects it; otherwise the goal form is bound. `PlaceForm`
gains `occurred_at = occurred_at_field(label='Place opening date and time (Polish time, blank = now)')`; the view maps
`DepositTimeInFuture` to a field error. Successful posts redirect back with "Goal created." or "Place added." The
no-active-place redirect (`_redirect_without_places`) targets this page.

#### 2. Templates and home

**Files**: `ledger/templates/ledger/goal_place_create.html` (replaces `goal_create.html`), `ledger/templates/ledger/home.html`

**Intent**: Two cards, one for goals, one for places, each with its own button ("Create goal", "Add place"); the home
button label becomes "Add goal/place". `ledger/templates/ledger/places.html` loses its add form (the page itself goes
in Phase 10).

**Contract**: reuse `card`, `field`, `btn`; no `style=`. Keep the "Times are Polish local time; blank means now." hint.

#### 3. Tests

**Files**: `ledger/tests/test_goal_creation.py`, `ledger/tests/test_places_http.py`, `ledger/tests/test_home_goals.py`

**Intent**: Re-aim goal creation tests at the new URL and add the place-form cases.

**Contract**: goal creation still works and a failed place form does not clear the goal form; a place is added with
a blank and a typed time; a duplicate name (different case) and a future time are refused on their fields; the no-places
redirect lands on the new page; the home button reads "Add goal/place".

### Success Criteria:

#### Automated Verification:

- Goal and place page tests pass: `scripts/test.sh ledger.tests.test_goal_creation ledger.tests.test_places_http ledger.tests.test_home_goals`
- Full suite passes with no stale route names: `scripts/test.sh`
- All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- On a fresh saver, add a place and then a goal with a starting amount in it from the same page
- Entering the goal form with a duplicate name leaves the place form usable, and vice versa

**Implementation Note**: After this phase passes automated verification, pause for manual confirmation before proceeding.

---

## Phase 10: Places deposit lookup page

### Overview

Replace the Places page and the Deposit lookup page with one table, and put the home buttons in their final order.

### Changes Required:

#### 1. Date reader

**File**: `ledger/places.py`

**Intent**: Replace `deposit_extremes` with a reader returning, for the chosen day, every place that existed then, with
its largest balance on that day, its balance now and its status as of the end of the day. Remove the min/max deposit query.

**Contract**: `places_on_date(saver, start, end)` over the Polish-local half-open day `[start, end)` returns per place
(creation order): `pk`, `name`, `largest_minor | None`, `balance_minor`, `retired` (bool as of `end`). A place is included
when its `opened` event is before `end`. `largest_minor` replays that day's entries (`occurred_at`, `id`) from the
balance carried in before `start` and takes the maximum of the carried-in balance and each running balance, `None`
when there is no entry that day (rule in Amendment 2026-12-08). `retired` is the kind of the last event before `end`.
All kinds and closed goals count. `places_with_totals` can stay for the current balance.

#### 2. Form, views and routes

**Files**: `ledger/forms.py`, `ledger/views.py`, `ledger/urls.py`

**Intent**: One `PlacesLookupView` page. Retire and reactivate keep their POST-only routes but read the entered time and
return to the page.

**Contract**: route `places/` named `places_lookup`, replacing the `places` and `deposit_lookup` routes (`deposits/lookup/`
removed, no redirects); `place_retire` and `place_reactivate` paths unchanged. `PlacesLookupForm` is `DepositLookupForm`
renamed, with a clean step refusing a day after today in Polish time ("The date cannot be in the future."); no GET
parameters means today. `is_today` selects the columns. Retire/reactivate views read `occurred_at` from the POST,
map `DepositTimeInFuture` and `EntryTimeTooEarly` to `messages.error`, keep 404 for `PlaceNotFound`, and redirect to `places_lookup`.

#### 3. Template, home and cleanup

**Files**: `ledger/templates/ledger/places_lookup.html` (new; replaces `places.html` and `deposit_lookup.html`),
`ledger/templates/ledger/home.html`, removal of `PlacesView`, `DepositLookupView`, `_place_rows`

**Intent**: A date form at the top with a "Set to today" button next to it; below, one table. Today: `Place`,
`Date largest balance`, `Current balance`, `Status`, `Action`. A past date: `Place`, `Date largest balance`, `Status`.
`—` where there was no entry; retired places labelled by the Status column; no places yields "You have no places yet." with a link
to Add goal/place. Home buttons from the left: Add goal/place, Places deposit lookup, Record money change, Change password, Sign out.

**Contract**: "Set to today" is a link to `places_lookup` without parameters. The table sits inside one POST form with a
shared `Retire/reactivate date and time (Polish time, blank = now)` field under it; each row's Retire or Reactivate button
posts it with `formaction` to that place's route. Retire is disabled display-only when the balance is non-zero (the service re-checks).
`Record money change` stays a disabled `is-disabled` span when there are no goals. Reuse existing classes only.

#### 4. Tests

**Files**: `ledger/tests/test_places_lookup.py` (replaces `test_deposit_lookup.py`), `ledger/tests/test_places_http.py`,
`ledger/tests/test_home_goals.py`, `ledger/tests/test_kitchen_sink.py` (only if the kitchen sink changed)

**Intent**: Cover the reader and the page.

**Contract**: the worked examples (carried-in 4000: +1000 then −2000 → 5000; −2000 then +1000 → 4000); same-minute deposit
and withdrawal replay deposit first; interest and fee count; closed goal counts; a day with no entry shows `—`; a place not yet opened that day is
absent; status as of a past date across open, retire and reactivate; Polish midnight boundaries; today shows all five
columns and a past date hides Current balance and Action; a future date is refused; "Set to today" returns to today;
retire and reactivate with a typed time, a time not later than the previous event and a time earlier than the last entry
are refused with a message; other savers' places are not listed; the home buttons appear in the required order.

### Success Criteria:

#### Automated Verification:

- Lookup reader and page tests pass: `scripts/test.sh ledger.tests.test_places_lookup ledger.tests.test_places_http`
- Home tests pass: `scripts/test.sh ledger.tests.test_home_goals`
- Full suite passes with no stale route names: `scripts/test.sh`
- All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- Desktop-width screenshot of the page for today (five columns) and for a past date (three columns) with a retired place
- Typing a past date changes `Date largest balance` and `Status`; "Set to today" restores the five columns
- Retire and reactivate a place with a typed time, and see a time before its last entry refused

**Implementation Note**: After this phase passes automated verification, pause for manual confirmation before proceeding.

---

## Phase 11: Docs, roadmap fold and full verification

### Overview

Update the rules documents and roadmap to match the behaviour, then verify the whole flow on MariaDB.

### Changes Required:

#### 1. PRD

**File**: `context/foundation/prd.md`

**Intent**: Update FR-006, FR-010 to FR-013, add functional requirements for place management (add with an
entered time on the goal/place page; retire and reactivate with entered times, kept as a status log), the Places
deposit lookup (largest balance per place on a date, status as of the date, current balance for today) and goal
closing with an entered time, rewrite the Business Logic split rules per place, and narrow the "no saver-supplied or
back-dated transaction dates" non-goal to the rule that every entry takes a saver time, never in the future and
never before the goal-and-place / whole-place bounds of the time rule, extended by the place-status bounds and the
goal-closing bound (Polish local time). Note that admin deletion also removes places and their status log.

**Contract**: numbering continues after FR-013; preserve the existing Socrates-note format.

#### 2. AGENTS.md

**File**: `AGENTS.md`

**Intent**: Replace the domain rules that this change supersedes: interest and fee splits per place and
among goals holding money there, deposits and withdrawals per goal and place, saver-entered deposit and withdrawal time,
withdrawals and fee splits never negative per goal-place, place open/retire/reactivate and goal-close times
(strictly later than the previous place event, never before the place's latest entry for a retire, never before the
goal's latest entry for a close, entries never before the place's latest open/reactivate), and admin deletion also
removing places and their status log. Update the "Where to look" or UI notes only if they name removed pages.

#### 3. Roadmap

**File**: `context/foundation/roadmap.md`

**Intent**: The S-14 fold, the S-11/S-12 prerequisite changes, the stale S-11 note and the Parked
"Saver local time zone for deposit dates" entry were already applied to the roadmap during planning
(2026-12-02); this phase verifies them. It also rewrites the S-07 outcome and At-a-glance wording that still says
the saver "checks the min and max deposited per place on a date": it becomes the Places deposit lookup (largest
balance and status per place on a date, retire/reactivate with entered times) and mentions the goal closing time.
Status changes stay with `/10x-implement` and `/10x-archive`.

### Success Criteria:

#### Automated Verification:

- All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- PRD and AGENTS.md no longer contradict the code on timestamps, splits, place caps, place status times, goal closing time and the lookup
- Roadmap has no S-14 row, S-11 and S-12 depend on S-07, Parked lists the local time zone idea, and S-07 describes the Places deposit lookup rather than min/max deposits
- End to end on local MariaDB after the reset: add a place and a goal with a starting amount on the goal/place page, deposit and withdraw, record interest and a fee at a place, open the Places deposit lookup for today and a past date, retire and reactivate a place with a typed time, close a goal with a typed time, check the home matrix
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
server. A push to `main` auto-deploys it. After deploy the admin recreates every saver account. 0010 adds the status log and backfills it in one migration (an `opened` event per place at its `created_at`, a `retired`
event for places retired at that moment); earlier reactivations are unknown and not invented. 0008 only
runs safely after 0007 and the code that sets `place` is deployed together, which one merge guarantees.

## References

- Related research: `context/changes/add-place-and-time-where-money-is-deposited/research.md`
- Roadmap items: S-07 and S-14 in `context/foundation/roadmap.md`
- Amendment 2026-12-08 sources: user request in the planning conversation, closing rounds on largest-balance rules, status log and time bounds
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

- [x] 5.5 Desktop-width screenshot of the lookup page for a date with deposits at an active and a retired place — 35ef0a8
- [x] 5.6 Home matrix lists every active place with zeros where a goal holds nothing and the Balance column equals the sum of its row — 35ef0a8

### Phase 6: Place status log and entered place times

#### Automated

- [x] 6.1 Place service tests pass: `scripts/test.sh ledger.tests.test_places ledger.tests.test_accounts`
- [x] 6.2 Time-rule tests pass: `scripts/test.sh ledger.tests.test_movements ledger.tests.test_interest ledger.tests.test_fee`
- [x] 6.3 No pending model changes: `set -a; . ./.env; set +a; uv run python manage.py makemigrations --check --dry-run`
- [x] 6.4 All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual

- [x] 6.5 On local MariaDB with a retired place, `migrate` leaves it retired and the status log holds its `opened` and `retired` events

### Phase 7: Goal closing time

#### Automated

- [ ] 7.1 Goal closing tests pass: `scripts/test.sh ledger.tests.test_goal_closing`
- [ ] 7.2 All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual

- [ ] 7.3 Close a goal with a back-dated time at or after its last entry; an earlier time and a future time are refused with a message on the time field

### Phase 8: Money forms reshape

#### Automated

- [ ] 8.1 Money form tests pass: `scripts/test.sh ledger.tests.test_home_movements ledger.tests.test_home_interest ledger.tests.test_home_fee ledger.tests.test_goal_creation`
- [ ] 8.2 Kitchen sink test passes: `scripts/test.sh ledger.tests.test_kitchen_sink`
- [ ] 8.3 All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual

- [ ] 8.4 Desktop-width screenshot of the Record money change page: both tables use the same styled selects and inputs, Interest/Fee is one row, no `---------` anywhere
- [ ] 8.5 `/ui/kitchen-sink/` shows the table controls in all seven states

### Phase 9: Add goal/place page

#### Automated

- [ ] 9.1 Goal and place page tests pass: `scripts/test.sh ledger.tests.test_goal_creation ledger.tests.test_places_http ledger.tests.test_home_goals`
- [ ] 9.2 Full suite passes with no stale route names: `scripts/test.sh`
- [ ] 9.3 All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual

- [ ] 9.4 On a fresh saver, add a place and then a goal with a starting amount in it from the same page
- [ ] 9.5 Entering the goal form with a duplicate name leaves the place form usable, and vice versa

### Phase 10: Places deposit lookup page

#### Automated

- [ ] 10.1 Lookup reader and page tests pass: `scripts/test.sh ledger.tests.test_places_lookup ledger.tests.test_places_http`
- [ ] 10.2 Home tests pass: `scripts/test.sh ledger.tests.test_home_goals`
- [ ] 10.3 Full suite passes with no stale route names: `scripts/test.sh`
- [ ] 10.4 All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual

- [ ] 10.5 Desktop-width screenshot of the page for today (five columns) and for a past date (three columns) with a retired place
- [ ] 10.6 Typing a past date changes `Date largest balance` and `Status`; "Set to today" restores the five columns
- [ ] 10.7 Retire and reactivate a place with a typed time, and see a time before its last entry refused

### Phase 11: Docs, roadmap fold and full verification

#### Automated

- [ ] 11.1 All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual

- [ ] 11.2 PRD and AGENTS.md no longer contradict the code on timestamps, splits, place caps, place status times, goal closing time and the lookup
- [ ] 11.3 Roadmap has no S-14 row, S-11 and S-12 depend on S-07, Parked lists the local time zone idea, and S-07 describes the Places deposit lookup rather than min/max deposits
- [ ] 11.4 End to end on local MariaDB after the reset: add a place and a goal with a starting amount on the goal/place page, deposit and withdraw, record interest and a fee at a place, open the Places deposit lookup for today and a past date, retire and reactivate a place with a typed time, close a goal with a typed time, check the home matrix
- [ ] 11.5 Before merging to `main`: confirm the operator accepts that the auto-deploy resets live data and deletes saver accounts, and the admin will recreate them
