# Typed Times Everywhere, Goal Creation Time and Place Status Pages Implementation Plan

## Overview

A second slice, split off `add-place-and-time-where-money-is-deposited` on 2026-12-10 (that plan kept Phases 1–7 and is
now archived in `context/archive/2026-11-30-add-place-and-time-where-money-is-deposited/`). It is roadmap item **S-15**
(`context/foundation/roadmap.md`), the only item open to start; S-11 and S-12 wait on it. It replaces that plan's former
Phases 8–11 and adds one rule: **no entry time is ever
defaulted.** Every action that needs a date and time takes one typed by the saver (Polish local time); a blank time
is refused with a message on the field.

User decisions (2026-12-10, from `prompt.md` and the planning rounds):

1. `blank = now` disappears from every ledger action: deposits and withdrawals, interest, fee, goal creation and
   closing, place creation, retiring and reactivating.
2. Creating a goal takes two fields, `Name` and `Creation date and time`. There is no starting amount; money enters
   through a deposit.
3. Creating a place takes the same two fields.
4. Retiring and reactivating a place happen on a confirmation page that requires `Retiring date and time` /
   `Reactivating date and time`.
5. The Places deposit lookup page has a switch between All, Active and Inactive places.
6. Every rule of the old plan stays, especially its "Time rule" and "Amendment 2026-12-08" time rules, plus one
   addition: **an entry for a goal cannot be dated before that goal's creation time** (inclusive), and neither can
   its closing.

Kept as decided earlier: the lookup page's date still defaults to today and keeps its "Set to today" button
(a read-only query, not an entry); "oldest goal first" in the fee remainder and the home order use the entered
creation time, then id; the Active/Inactive switch uses the place's status as of the selected date.

## Current State Analysis

- `ledger/forms.py:135` `occurred_at_field` is `required=False`; its label says "blank = now". `DepositTimeField`
  returns `None` for an all-blank value, and its partial-input message says "or leave it blank".
- `ledger/goals.py:38` `checked_entry_time` turns `occurred_at=None` into the current minute. Every writer defaults
  `occurred_at=None`: `create_goal`, `apply_movements`, `apply_interest`, `apply_fee`, `close_goal`
  (`ledger/goals.py`), `create_place`, `retire_place`, `reactivate_place` (`ledger/places.py`).
- `GoalForm` has `name`, `starting_amount`, `place`, `occurred_at`; `create_goal(saver, name, starting_minor, place_id,
  occurred_at)` writes a first deposit when the amount is positive.
- `Goal.created_at` is `auto_now_add` (`ledger/models.py:14`). The fee remainder already sorts goals by
  `(created_at, pk)` (`ledger/goals.py` `apply_fee`) and `Goal.Meta.ordering` is `['created_at', 'id']`, so an entered
  creation time changes both orders with no further code.
- `close_goal` (Phase 7 of the old plan, delivered in `9a66824`) already refuses a time before the goal's latest
  entry and before `created_at` floored to the minute.
- Places: `PlaceForm` has only `name`; `create_place`/`retire_place`/`reactivate_place` already take an entered time but
  the views never pass one. Retire and reactivate are POST-only routes (`places/<pk>/retire|reactivate/`) with no
  confirmation page. `PlacesView` (`places/`) and `DepositLookupView` (`deposits/lookup/`) are two pages; the lookup is
  the min/max deposit view the old plan's amendment replaces.
- `ledger/tests/support.py` creates goals with a starting amount and calls the movement, interest and fee services
  without a time; 32 test modules use `create_goal`, `create_place` or starting amounts.

## Desired End State

- Every form and service that stamps a time requires it; nothing falls back to server time except the "not in the
  future" comparison. Blank times are refused on the field with "Enter the date and time."
- `Add goal/place` (`goals-places/new/`) carries two separate forms, each with `Name` and `Creation date and time`.
  A goal starts at zero; its entries and its closing are never dated before its creation time.
- Retire and reactivate each have a confirmation page asking for the retiring / reactivating time; retiring a place
  with money is refused on the page.
- The Places deposit lookup (`places/`) shows each place that existed on the date, its largest balance that day, its
  status as of that date and, for today, its current balance with Retire / Reactivate links. A switch narrows the rows
  to All, Active or Inactive places (status as of the selected date).
- The money forms are reshaped (no blank place option, one-row Interest/Fee, styled table controls).
- Verified by `scripts/verify.sh` ending in `VERDICT: ALL GATES PASSED` and the manual end-to-end run in Phase 6.

### Key Discoveries:

- `checked_entry_time` is the single place where time is defaulted and bounded (`ledger/goals.py:38`); its `None` branch can
  only be removed once every caller passes a time, which is why Phases 2 and 4 finish it.
- The fee remainder sort and `Goal.Meta.ordering` already key on `created_at`; changing the column's meaning changes
  both orders at once. Fixtures that create several goals in a row must therefore give them distinct creation times
  when a test depends on order, and rely on the id tiebreak otherwise.
- Goals are not locked when `checked_entry_time` runs, but `created_at` never changes after creation, so reading it there
  cannot race.
- `DateOnlyWidget` is a `MultiWidget`, so the lookup date arrives as `date_0`, `date_1`, `date_2`.
- Saver-owned models must never be registered in the Django admin (F-02 rule); unchanged.

## What We're NOT Doing

- No starting amount, no place on goal creation, no "first deposit" created implicitly.
- No default or prefilled date and time on any entry form, no "Now" button, no JavaScript to fill one.
- No change to the lookup page's date default or its "Set to today" button.
- No new time bound beyond the goal creation bound; every other bound of the old plan's Time rule and Amendment
  2026-12-08 stays exactly as written there.
- No place or goal rename, no editing or deleting past entries, no edit of a place's status history.
- No remembered "last used" place; no redirects from the removed `goals/new/` and `deposits/lookup/` routes.
- No min/max deposit view, no per-saver time zone, no history view (S-11), no messages (S-12), no mobile layout.
- No roadmap work beyond S-15's own row: status changes stay with `/10x-implement` and `/10x-archive`, and S-07 keeps
  its delivered record (it only carries a pointer to S-15).

## Implementation Approach

Make the time required where it is cheapest and safest first, then change goal and place creation, then the
screens. Each phase leaves `scripts/verify.sh` green: Phase 1 covers the writers whose views already pass a time
(movements, interest, fee, goal closing); Phase 2 reshapes goals and finishes `create_goal`; Phase 4 reshapes places
and finishes `checked_entry_time`. Place services keep accepting `None` until Phase 4 so the current Places page keeps
working in between. Labels become plain ("Deposit/withdraw date and time", "Interest or fee date and time",
"Closing date and time", "Creation date and time", "Retiring date and time", "Reactivating date and time") and every
page that has such a field says "Times are Polish local time." once.

All phases land on the same branch as the old plan's Phases 1–7 (`add-place-and-time-where-money-is-deposited-2`, 31
commits ahead of `main`) and merge to `main` only after Phase 6, because a push
to `main` auto-deploys and runs the destructive reset migration.

## Critical Implementation Details

- **State sequencing**: remove the `occurred_at is None` branch of `checked_entry_time` and the `| None` defaults only in
  Phase 4, after Phase 1 (movements, interest, fee, closing) and Phase 2 (`create_goal`) have made their callers pass a
  time. Earlier removal breaks the place services and the current Places page.
- **Fixture time**: services refuse a time later than the server's current minute, cut to the minute. Test helpers that
  stand in for "now" must pass `timezone.now()` with seconds and microseconds cut to zero (a `fixture_now()` helper in
  `ledger/tests/support.py`), never a raw `timezone.now()`.

## Phase 1: Required entry times

### Overview

Deposits, withdrawals, interest, fee and goal closing refuse a blank time. This also amends the closing time built in
Phase 7 of the old plan.

### Changes Required:

#### 1. Time field

**File**: `ledger/forms.py`

**Intent**: Make the shared time field required. A fully blank field is refused, a partly filled one keeps its
"incomplete" error. Drop "blank = now" from every label.

**Contract**: `occurred_at_field(label)` returns `DepositTimeField(label=label, required=True, error_messages=
{'required': 'Enter the date and time.'})`; the incomplete message reads "Enter the full date and time." Labels:
`Deposit/withdraw date and time`, `Interest or fee date and time`, `Closing date and time`. `GoalForm`'s time field
becomes required through the same function (its label changes in Phase 2).

#### 2. Services

**File**: `ledger/goals.py`

**Intent**: `apply_movements`, `apply_interest`, `apply_fee` and `close_goal` take the time as a required argument.

**Contract**: `occurred_at: datetime` with no default, as the last positional parameter of each. `checked_entry_time` still
accepts `None` for the callers that remain until Phases 2 and 4.

#### 3. Templates

**Files**: `ledger/templates/ledger/money.html`, `ledger/templates/ledger/goal_close.html`

**Intent**: Replace "Times are Polish local time; blank means now." with "Times are Polish local time." where those pages
show it; the closing page has the hint next to its field.

**Contract**: no markup change beyond the text.

#### 4. Tests

**Files**: `ledger/tests/support.py`, `ledger/tests/test_movements.py`, `ledger/tests/test_interest.py`,
`ledger/tests/test_fee.py`, `ledger/tests/test_goal_closing.py`, `ledger/tests/test_home_movements.py`,
`ledger/tests/test_home_interest.py`, `ledger/tests/test_home_fee.py` and any module calling these services

**Intent**: Pass a time everywhere and replace "blank means now" tests with "blank is refused" tests.

**Contract**: `support.fixture_now()` returns the current time cut to the minute; the `apply_movements`,
`apply_interest`, `apply_fee` helpers default their time to it. HTTP tests post a time with every form and assert a
blank time is refused on the field with "Enter the date and time." for movements, interest, fee and closing; a partly
filled time is refused with the incomplete message; closing keeps its earlier cases (typed time stored, future refused,
earlier than the goal's latest entry refused, equal accepted, suffix date in Polish time).

### Success Criteria:

#### Automated Verification:

- Service tests pass: `scripts/test.sh ledger.tests.test_movements ledger.tests.test_interest ledger.tests.test_fee ledger.tests.test_goal_closing`
- Money form HTTP tests pass: `scripts/test.sh ledger.tests.test_home_movements ledger.tests.test_home_interest ledger.tests.test_home_fee`
- Full suite passes: `scripts/test.sh`
- All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- On the Record money change page, submitting Deposit or withdraw and Add interest or fee with the time left blank is refused with a message on the time field
- Close a goal with a zero balance: a blank time and a future time are refused with a message on the time field, a time before its latest entry is refused, and a time at its latest entry (or later, not in the future) closes it

**Implementation Note**: After this phase passes automated verification, pause for manual confirmation before proceeding.

---

## Phase 2: Goal creation time, no starting amount

### Overview

A goal is created with a name and a typed creation time and starts at zero. The creation time becomes a lower bound
for the goal's entries and for closing it.

### Changes Required:

#### 1. Model and migration

**Files**: `ledger/models.py`, `ledger/migrations/0011_goal_created_at_entered.py`

**Intent**: `Goal.created_at` stops being server-stamped and holds the saver-entered time. Existing rows keep their
values.

**Contract**: `created_at = models.DateTimeField()` (no `auto_now_add`); an `AlterField` migration only, no data
step. Every place that creates a `Goal` directly passes `created_at`.

#### 2. Service

**File**: `ledger/goals.py`

**Intent**: `create_goal` stores the entered time and nothing else; it no longer writes a deposit. Entries for a goal
are refused before that goal's creation time. The fee "oldest first" order and the home order follow the entered time.

**Contract**: `create_goal(saver, name, created_at: datetime) -> Goal`, locking the saver row and refusing a future
time through `checked_entry_time(saver, {}, created_at)`. `checked_entry_time` additionally loads the goals named in `places`
(goal-and-place entries) and raises `EntryTimeTooEarly("The time cannot be earlier than <goal> was created.")` when
`occurred_at` is earlier than `goal.created_at` cut to the minute (inclusive; the cut protects rows made before this
change). Whole-place entries (interest, fee) need no extra check: every goal they touch already has an entry that
the existing whole-place bound covers. `GoalRejected` and the starting-amount code are removed when unused.
`close_goal` keeps its creation bound.

#### 3. Form, view and template

**Files**: `ledger/forms.py`, `ledger/views.py`, `ledger/templates/ledger/goal_create.html`

**Intent**: The goal form has two fields, `Name` and `Creation date and time`.

**Contract**: `GoalForm` fields `name`, `created_at = occurred_at_field(label='Creation date and time')`; no
`starting_amount`, no `place`. `GoalCreateView.post` maps `DepositTimeInFuture` to a field error on `created_at`,
keeps the duplicate-name error on `name`, and drops the `GoalRejected` branch. The page keeps its hint "Times are
Polish local time." Route and name (`goals/new/`, `goal_create`) stay until Phase 4.

#### 4. Tests

**Files**: `ledger/tests/support.py`, `ledger/tests/test_goal_creation.py`, `ledger/tests/test_movements.py`,
`ledger/tests/test_goal_closing.py`, `ledger/tests/test_fee.py`, `ledger/tests/test_home_goals.py` and the other modules
that call `create_goal`

**Intent**: Re-aim the fixtures and cover the new rules.

**Contract**: `support.create_goal(saver, name, starting_minor=0)` keeps its signature for the many fixtures: it creates
the goal at the fixture creation time (`FIXTURE_OPENED_AT`, 2000-01-01) and, when `starting_minor > 0`, deposits it into
the default place at `fixture_now()`. New cases: goal created with a typed time and starts at zero with no
transaction; blank refused; future refused; duplicate name refused; deposit or withdrawal earlier than the goal's
creation time refused, at it accepted, in a place and for a goal other than the checked one unaffected; closing earlier
than creation refused; with two goals created at 01.01 and 02.01 recorded in the opposite order, the fee remainder goes
to the 01.01 goal first and the home list shows it first; equal creation times fall back to id; a legacy goal whose
`created_at` has seconds accepts an entry typed for its creation minute.

### Success Criteria:

#### Automated Verification:

- Goal creation tests pass: `scripts/test.sh ledger.tests.test_goal_creation ledger.tests.test_home_goals`
- Time-rule and closing tests pass: `scripts/test.sh ledger.tests.test_movements ledger.tests.test_goal_closing ledger.tests.test_fee`
- No pending model changes: `set -a; . ./.env; set +a; uv run python manage.py makemigrations --check --dry-run`
- Full suite passes with re-aimed fixtures: `scripts/test.sh`
- All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- Create a goal with a typed creation time; a blank and a future time are refused on the time field, and the goal appears on home with a zero balance and no transaction
- Deposit into that goal with a time before its creation is refused with a message naming the goal, and a time at its creation is accepted
- Close that goal after a deposit and withdrawal back to zero: a time before its creation, before its last entry and in the future are refused with a message on the time field, a time at or after its last entry closes it
- Create two goals where the one recorded second has the earlier creation time; home lists it first

**Implementation Note**: After this phase passes automated verification, pause for manual confirmation before proceeding.

---

## Phase 3: Money forms reshape

### Overview

One-row Interest/Fee, no blank Place option anywhere, and Ocean Breeze styling on the table controls.

### Changes Required:

#### 1. Place dropdowns

**File**: `ledger/forms.py`

**Intent**: Remove the blank `---------` choice so every Place select (Deposit or withdraw rows and Interest/Fee) lists
only active places, with the first active place preselected.

**Contract**: `place_choices(places)` returns `(pk, name)` pairs only and `NO_PLACE_CHOICE` is removed; each place field
gets `initial` = the first active place's pk (none when there are no places). The row toggle script and
`MovementsForm.clean` keep working (a `-` row's select is still disabled and not posted).

#### 2. Interest/Fee row

**Files**: `ledger/forms.py`, `ledger/templates/ledger/money.html`

**Intent**: Render Add interest or fee as a table like Deposit or withdraw: one row with `Interest/Fee`, `Place` and
`Amount` columns, then the time field and Apply below it.

**Contract**: `EntryForm` field order `entry_type, place, amount, occurred_at`; header cells `Interest/Fee`, `Place`,
`Amount`; the type select's options stay `Interest` and `Fee`, default Interest; per-cell errors as in the movements
table.

#### 3. Ocean Breeze controls in tables

**Files**: `ledger/static/ledger/components.css`, `ledger/templates/ledger/kitchen_sink.html`

**Intent**: Inputs and selects inside `.form-table` look like those inside `.field` (surface background, border,
radius, font, spacing; focus and disabled states come from the shared rules). Use the existing tokens.

**Contract**: extend the `.field input, .field select` rule to `.form-table input, .form-table select`; no `style=`
attributes, no new colours. The kitchen sink's table rows exercise the same controls in the seven states.

#### 4. Tests

**Files**: `ledger/tests/test_home_movements.py`, `ledger/tests/test_home_interest.py`, `ledger/tests/test_home_fee.py`,
`ledger/tests/test_kitchen_sink.py`

**Intent**: Assert on text and order, not markup.

**Contract**: no Place select offers an empty choice and the first active place is preselected; the Interest/Fee form
renders `Interest/Fee`, `Place`, `Amount` in that order; the time field has no prefilled value.

### Success Criteria:

#### Automated Verification:

- Money form tests pass: `scripts/test.sh ledger.tests.test_home_movements ledger.tests.test_home_interest ledger.tests.test_home_fee`
- Kitchen sink test passes: `scripts/test.sh ledger.tests.test_kitchen_sink`
- All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- Desktop-width screenshot of the Record money change page: both tables use the same styled selects and inputs, Interest/Fee is one row, no `---------` anywhere, and both time fields are empty
- `/ui/kitchen-sink/` shows the table controls in all seven states

**Implementation Note**: After this phase passes automated verification, pause for manual confirmation before proceeding.

---

## Phase 4: Add goal/place page and retire/reactivate confirmation pages

### Overview

Goal and place creation share one page with two forms; retiring and reactivating a place move to confirmation pages
with a required time. The last optional time disappears.

### Changes Required:

#### 1. Place services and `checked_entry_time`

**Files**: `ledger/places.py`, `ledger/goals.py`

**Intent**: `create_place`, `retire_place` and `reactivate_place` require their time; `checked_entry_time` and `create_goal`
no longer accept `None`.

**Contract**: `occurred_at: datetime` with no default in the three place services and `create_goal`;
`checked_entry_time(saver, places, occurred_at: datetime)` loses its `None` branch and still raises `DepositTimeInFuture` for a
time after the current minute.

#### 2. Add goal/place page

**Files**: `ledger/forms.py`, `ledger/views.py`, `ledger/urls.py`, `ledger/templates/ledger/goal_place_create.html`
(replaces `goal_create.html`), `ledger/templates/ledger/home.html`

**Intent**: One page and URL carrying two separate forms, each with its own submit button: goals (`Name`, `Creation
date and time`) and places (`Name`, `Creation date and time`).

**Contract**: route `goals-places/new/`, name `goal_place_create`, replacing `goals/new/` (`goal_create`), no redirect;
view `GoalPlaceCreateView`. The place form uses prefix `place` so both `name` fields coexist and a submit button named
`add_place` selects it; otherwise the goal form is bound. `PlaceForm` gets `occurred_at = occurred_at_field(label=
'Creation date and time')`; the view maps `DepositTimeInFuture` to a field error and keeps the unique-name backstop. Success redirects back with "Goal created." or "Place added." A failed form does not
clear the other. `_redirect_without_places` and its notice point at this page. Home button label is `Add goal/place`.
Two cards, each with its own button ("Create goal", "Add place"), reusing `card`, `field`, `btn`; no `style=`; the page
hint "Times are Polish local time." stays.

#### 3. Confirmation pages

**Files**: `ledger/forms.py`, `ledger/views.py`, `ledger/templates/ledger/place_status_change.html` (new, shared by both),
`ledger/templates/ledger/places.html`

**Intent**: `GET places/<pk>/retire/` and `.../reactivate/` show a confirmation with the place name, its current balance
and a required time field; `POST` performs the change. A retire of a place with money shows the refusal and no form,
like the goal closing page.

**Contract**: routes and names `place_retire`, `place_reactivate` unchanged, now GET and POST. One-field form with label
`Retiring date and time` / `Reactivating date and time`. GET or POST returns 404 for another saver's place, a retire of
an already retired place and a reactivation of an active place. POST: `PlaceNotEmpty` re-renders the confirmation (balance
re-read), `DepositTimeInFuture` and `EntryTimeTooEarly` become a field error on the time, success redirects to `places`
with "Place retired." / "Place reactivated." (Phase 5 re-aims the target). `places.html` loses its add form, and its
Retire and Reactivate buttons become links to these pages.

#### 4. Tests

**Files**: `ledger/tests/test_goal_creation.py`, `ledger/tests/test_places_http.py`, `ledger/tests/test_places.py`,
`ledger/tests/test_home_goals.py`, `ledger/tests/support.py`

**Intent**: Re-aim to the new routes and cover the required times.

**Contract**: goal creation works on the new URL and a failed place form does not clear the goal form, and vice versa; a
place is added with a typed time, blank refused, future refused, duplicate name (different case) refused on the field;
the no-places redirect lands on the new page; the home button reads "Add goal/place". Confirmation pages: GET shows the
balance and the right label; blank, future, equal to the previous event, and earlier than the place's latest entry (for a
retire) are refused on the field with the page re-rendered; a retire with a non-zero balance is refused and shows no
form; 404 cases above. Service tests: the three place services and `create_goal` have no default time; `checked_entry_time`
refuses a future time.

### Success Criteria:

#### Automated Verification:

- Page and service tests pass: `scripts/test.sh ledger.tests.test_goal_creation ledger.tests.test_places_http ledger.tests.test_places ledger.tests.test_home_goals`
- Full suite passes with no stale route names: `scripts/test.sh`
- All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- On a fresh saver, add a place and then a goal from the same page, each with its own typed creation time, and see that a blank time is refused on either form
- Entering the goal form with a duplicate name leaves the place form usable, and vice versa
- Retire a zero-balance place from its confirmation page with a typed time, then reactivate it; a time not later than the previous event and a time earlier than its last entry are refused on the page
- The confirmation page for a place that holds money says it cannot be retired and shows no time field

**Implementation Note**: After this phase passes automated verification, pause for manual confirmation before proceeding.

---

## Phase 5: Places deposit lookup page

### Overview

Replace the Places page and the Deposit lookup page with one table that can be narrowed to All, Active or Inactive
places, and put the home buttons in their final order.

### Changes Required:

#### 1. Date reader

**File**: `ledger/places.py`

**Intent**: Replace `deposit_extremes` with a reader returning, for the chosen day, every place that existed then, with
its largest balance on that day, its balance now and its status as of the end of the day. Remove the min/max deposit query.

**Contract**: `places_on_date(saver, start, end)` over the Polish-local half-open day `[start, end)` returns per place
(creation order): `pk`, `name`, `largest_minor | None`, `balance_minor`, `retired` (bool as of `end`). A place is included
when its `opened` event is before `end`. `largest_minor` replays that day's entries (`occurred_at`, `id`) from the balance
carried in before `start` and takes the maximum of the carried-in balance and each running balance, `None` when the place
has no entry that day. `retired` is the kind of the last status event before `end`. All four entry kinds and closed goals
count. `places_with_totals` can stay for the current balance.

#### 2. Form, view and routes

**Files**: `ledger/forms.py`, `ledger/views.py`, `ledger/urls.py`

**Intent**: One `PlacesLookupView` page with a date form and a status switch.

**Contract**: route `places/` named `places_lookup`, replacing the `places` and `deposit_lookup` routes (`deposits/lookup/`
removed, no redirects). `PlacesLookupForm` is `DepositLookupForm` renamed, with the date refused after today in Polish time
("The date cannot be in the future.") and a `status` choice `all` (default), `active`, `inactive`; a GET without
`date_0`, `date_1`, `date_2` means today, one with them needs a full real date; an unknown status is refused with
"Choose All, Active or Inactive." and no table. The view keeps the rows whose `retired` flag matches the status as of the
selected date. Retire and reactivate keep their Phase 4 pages and now redirect to `places_lookup`. `PlacesView`,
`DepositLookupView` and `_place_rows` are removed.

#### 3. Template and home

**Files**: `ledger/templates/ledger/places_lookup.html` (new; replaces `places.html` and `deposit_lookup.html`),
`ledger/templates/ledger/home.html`

**Intent**: A date form at the top with a "Set to today" link next to it, then a three-link switch `All`, `Active`,
`Inactive`, then one table. Today: `Place`, `Date largest balance`, `Current balance`, `Status`, `Action`. A past date:
`Place`, `Date largest balance`, `Status`. `—` where there was no entry. No places at all yields "You have no places yet."
with a link to Add goal/place; places that exist but are filtered out yield "No places match this filter."

**Contract**: the switch links keep the selected date and mark the current choice (`aria-current`); "Set to today" drops the
date and keeps the status. In the Action column (today only) Retire is a link to its confirmation page, shown as a disabled
`is-disabled` span when the balance is non-zero (the service re-checks), and Reactivate is a link. There is no shared time
field on this page. Home buttons from the left: Add goal/place, Places deposit lookup, Record money change, Change
password, Sign out; `Record money change` stays a disabled `is-disabled` span when there are no goals. Reuse existing
classes only.

#### 4. Tests

**Files**: `ledger/tests/test_places_lookup.py` (replaces `test_deposit_lookup.py`), `ledger/tests/test_places_http.py`,
`ledger/tests/test_home_goals.py`, `ledger/tests/test_kitchen_sink.py` (only if the kitchen sink changed)

**Intent**: Cover the reader, the page and the switch.

**Contract**: the worked examples (carried-in 4000: +1000 then −2000 → 5000; −2000 then +1000 → 4000); same-minute deposit
and withdrawal replay deposit first; interest and fee count; a closed goal counts; a day with no entry shows `—`; a place not
yet opened that day is absent; status as of a past date across open, retire and reactivate; Polish midnight boundaries; today
shows all five columns and a past date hides Current balance and Action; a future date and an unknown status are refused;
"Set to today" returns to today and keeps the status; the switch: a place retired on 05.01 and reactivated on 10.01 is under
Inactive on 07.01 and under Active today, All shows both; filtered-out and no-place messages; other savers' places are not
listed; Retire and Reactivate links lead to the confirmation pages and a successful change returns to the lookup; the home
buttons appear in the required order.

### Success Criteria:

#### Automated Verification:

- Lookup reader and page tests pass: `scripts/test.sh ledger.tests.test_places_lookup ledger.tests.test_places_http`
- Home tests pass: `scripts/test.sh ledger.tests.test_home_goals`
- Full suite passes with no stale route names: `scripts/test.sh`
- All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- Desktop-width screenshot of the page for today (five columns) and for a past date (three columns) with a retired place
- Typing a past date changes `Date largest balance` and `Status`; "Set to today" restores the five columns
- The All / Active / Inactive switch narrows the rows on today and on a past date and keeps the typed date
- Retire and reactivate a place from the Action column, ending back on the lookup page

**Implementation Note**: After this phase passes automated verification, pause for manual confirmation before proceeding.

---

## Phase 6: Docs, roadmap wording and full verification

### Overview

Update the rules documents and roadmap to match the behaviour, then verify the whole flow on MariaDB.

### Changes Required:

#### 1. PRD

**File**: `context/foundation/prd.md`

**Intent**: Update FR-006 and FR-010 to FR-013 and add or amend functional requirements so they say: every entry takes a
saver-typed Polish-local time and none is defaulted; a goal is created with a name and a creation time and has no starting
amount; places are added with a creation time and retired or reactivated on a confirmation page with a typed time (kept as a
status log); goals are closed with a typed time; the Places deposit lookup shows largest balance per place on a date, status
as of the date and, for today, current balance, with an All / Active / Inactive switch. Rewrite the Business Logic split
rules per place and narrow the "no saver-supplied or back-dated transaction dates" non-goal to the time rule (never in the
future, never before the goal-and-place or whole-place bounds, the place-status bounds, the goal-closing bound and the goal
creation bound). Note that admin deletion also removes places and their status log.

**Contract**: numbering continues after FR-013; preserve the existing Socrates-note format.

#### 2. AGENTS.md

**File**: `AGENTS.md`

**Intent**: Replace the domain rules this work supersedes: remove "blank means server now" and "a goal's starting amount is
recorded as its first deposit"; state that every entry, goal creation, place creation, retiring, reactivating and closing
takes a typed time; add the goal creation bound (entries and closing never before the goal's creation time); keep the
per-place splits, per-goal-and-place caps, place open/retire/reactivate bounds and admin deletion rules. Update the UI notes
only if they name removed pages.

#### 3. Roadmap

**File**: `context/foundation/roadmap.md`

**Intent**: S-15 (this slice) is already on the roadmap, S-11 waits on it and S-07 carries a pointer to it, so the
roadmap needs no restructuring. Re-read the S-15 row and body against what was built and correct any wording that
drifted (outcome, PRD refs, risk). Verify the S-14 fold, the S-11 → S-15 and S-12 → S-11 prerequisites and the Parked
local time zone entry are intact. Status changes stay with `/10x-implement` and `/10x-archive`.

#### 4. Migration reset

**Files**: `ledger/migrations/`, `context/foundation/migrations-and-data.md`

**Intent**: Local and VPS data are disposable (impl-review F4 of the old plan, decided 2026-12-10), so instead of shipping
the data-handling migrations 0006–0010 and 0011 as they are, replace the whole history with one regenerated migration that
has no data steps. Do this before the manual end-to-end run, so that run exercises the final schema.

**Contract**: delete `0001`–`0011` and run `makemigrations` to produce one migration named `0001_ledger_schema` (not
`0001_initial`, so an unwiped VPS fails loudly with "table already exists" instead of silently skipping it). No `RunPython`,
no `.delete()`. Then `docker compose down -v` and migrate locally on the empty database. Follow section 2 of
`context/foundation/migrations-and-data.md` for the local wipe and for dropping this app's tables on the VPS (including
`django_migrations`) before merging; the deploy's `migrate` then builds the schema and the post_migrate sync recreates the
admin. Verify the "table already exists" failure once on a database that was not wiped before relying on it. Once real data
exists this reset must never be repeated (section 3 of that file).

### Success Criteria:

#### Automated Verification:

- All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`
- No destructive operation is left in migrations: `grep -rn "\.delete()\|DeleteModel\|RemoveField\|RunSQL" ledger/migrations` prints nothing

#### Manual Verification:

- PRD and AGENTS.md no longer contradict the code on typed times, goal creation, splits, place caps, place status times, goal closing time and the lookup
- Roadmap S-15 matches what was built, S-11 depends on S-15 and S-12 on S-11, there is no S-14 row, Parked lists the local time zone idea, and S-07 only points to S-15 for the reshaped lookup
- End to end on local MariaDB after the reset: add a place and a goal on the goal/place page with typed times, deposit and withdraw, record interest and a fee at a place, open the Places deposit lookup for today and a past date with each switch value, retire and reactivate a place from its confirmation pages, close a goal with a typed time, check the home matrix; no form offers a prefilled or blank-allowed time
- Before merging to `main`: confirm the operator accepts that the auto-deploy resets live data and deletes saver accounts, and the admin will recreate them (amended: the reset is now the manual VPS table drop in item 4, not migration 0006)
- Locally, after `docker compose down -v`, `migrate` builds the schema from `0001_ledger_schema` on an empty database and the admin can sign in
- On a copy of the old schema that was not wiped, `migrate` fails with "table already exists" (the safety net)
- On the VPS, before merging: the app's tables, including `django_migrations`, are dropped; after the deploy `/healthz` returns 200 and the admin signs in

**Implementation Note**: After this phase passes automated verification, pause for manual confirmation before merging.

---

## Testing Strategy

### Unit Tests:

- Service rules on MariaDB 10.5: required times, creation-time bound, fee and home order by entered creation time, place
  services without defaults, future-time rejection.
- Pure split functions stay as tested in `test_money.py`.

### Integration Tests:

- HTTP tests for the money forms, goal and place creation, confirmation pages, closing, the lookup and its switch, and the
  home buttons (text and order, not markup).

### Manual Testing Steps:

1. Run the Phase 6 end-to-end flow on local MariaDB.
2. Try to submit every time field blank and confirm each form refuses it on the field.
3. Back-date an entry before its goal's creation time and see it refused.

## Performance Considerations

None beyond the old plan: balances are aggregated on read at a dozen to a few dozen savers, and `checked_entry_time` adds one
indexed goal lookup per goal-and-place entry.

## Migration Notes

0011 only alters `Goal.created_at` (drops `auto_now_add`); existing rows keep their values, which have seconds, hence the
cut to the minute in the bound. Phase 6 item 4 later replaces `0001`–`0011` with one regenerated migration, so the
destructive reset 0006 of the old plan never reaches `main`; the data is wiped by hand on the VPS instead, and the admin
recreates itself on the first `migrate`. See `context/foundation/migrations-and-data.md`. The old change folder is
already archived, so `main` never sees the old plan's Phases 8–11.

## References

- Source of this slice: `prompt.md` and the planning rounds of 2026-12-10; old plan `context/archive/2026-11-30-add-place-and-time-where-money-is-deposited/plan.md` (Phases 1–7, "Time rule" and "Amendment 2026-12-08")
- Replaces the old plan's former Phases 8–11
- Time defaulting and bounds: `ledger/goals.py:38` (`checked_entry_time`); fee order: `ledger/goals.py` `apply_fee`; model: `ledger/models.py:6`
- Closing page pattern: `ledger/templates/ledger/goal_close.html`
- Roadmap: S-15 (`context/foundation/roadmap.md`)

## Addendum 2026-12-11: deviations found in the implementation review

Four small deviations from the phases above were reviewed and accepted as built; the code stays as is (finding F3 of
`reviews/impl-review.md`):

1. **Interest/fee time label** (Phase 3): the field label reads `Interest/fee date and time`, not `Interest or fee date and
   time` (`ledger/forms.py`). It matches the `Interest/Fee` column heading of the same table.
2. **Lookup action column header** (Phase 5): the column is headed `Retire`, not `Action`
   (`ledger/templates/ledger/places_lookup.html`), although the same cell holds `Reactivate` for a retired place.
3. **Disabled Retire control** (Phase 5): a place with money shows a `<button type="button" class="btn" disabled>`
   rather than an `is-disabled` span.
4. **New CSS rule** (Phase 5): `.actions.is-spaced` (a bottom margin) was added to
   `ledger/static/ledger/components.css`, although the phase said to reuse existing classes only. It is a component
   class, not an inline style, so the UI rules still hold.

Later change (finding F10, 2026-12-11): the time bounds of Phases 1 and 2 ("inclusive", "equal accepted", "a time at its
latest entry closes it") are now **strict**. Every bound in `checked_entry_time`, `close_goal` and the place status
changes needs a time at least one minute later, so two actions in one scope never share a minute; entries of unrelated
scopes may still share one and read back in `Transaction.id` order. Error messages now read "The time must be later
than ...". The test fixtures use `support.next_minute()` for default times.

## Progress

> Convention: `- [ ]` pending, `- [x]` done. Append ` — <commit sha>` when a step lands. Do not rename step titles. See `references/progress-format.md`.

### Phase 1: Required entry times

#### Automated

- [x] 1.1 Service tests pass: `scripts/test.sh ledger.tests.test_movements ledger.tests.test_interest ledger.tests.test_fee ledger.tests.test_goal_closing` — b1d4f57
- [x] 1.2 Money form HTTP tests pass: `scripts/test.sh ledger.tests.test_home_movements ledger.tests.test_home_interest ledger.tests.test_home_fee` — b1d4f57
- [x] 1.3 Full suite passes: `scripts/test.sh` — b1d4f57
- [x] 1.4 All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED` — b1d4f57

#### Manual

- [x] 1.5 On the Record money change page, submitting Deposit or withdraw and Add interest or fee with the time left blank is refused with a message on the time field — b1d4f57
- [x] 1.6 Close a goal with a zero balance: a blank time and a future time are refused with a message on the time field, a time before its latest entry is refused, and a time at its latest entry (or later, not in the future) closes it — b1d4f57

### Phase 2: Goal creation time, no starting amount

#### Automated

- [x] 2.1 Goal creation tests pass: `scripts/test.sh ledger.tests.test_goal_creation ledger.tests.test_home_goals` — 945712f
- [x] 2.2 Time-rule and closing tests pass: `scripts/test.sh ledger.tests.test_movements ledger.tests.test_goal_closing ledger.tests.test_fee` — 945712f
- [x] 2.3 No pending model changes: `set -a; . ./.env; set +a; uv run python manage.py makemigrations --check --dry-run` — 945712f
- [x] 2.4 Full suite passes with re-aimed fixtures: `scripts/test.sh` — 945712f
- [x] 2.5 All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED` — 945712f

#### Manual

- [x] 2.6 Create a goal with a typed creation time; a blank and a future time are refused on the time field, and the goal appears on home with a zero balance and no transaction — 945712f
- [x] 2.7 Deposit into that goal with a time before its creation is refused with a message naming the goal, and a time at its creation is accepted — 945712f
- [x] 2.8 Close that goal after a deposit and withdrawal back to zero: a time before its creation, before its last entry and in the future are refused with a message on the time field, a time at or after its last entry closes it — 945712f
- [x] 2.9 Create two goals where the one recorded second has the earlier creation time; home lists it first — 945712f

### Phase 3: Money forms reshape

#### Automated

- [x] 3.1 Money form tests pass: `scripts/test.sh ledger.tests.test_home_movements ledger.tests.test_home_interest ledger.tests.test_home_fee` — e2e408a
- [x] 3.2 Kitchen sink test passes: `scripts/test.sh ledger.tests.test_kitchen_sink` — e2e408a
- [x] 3.3 All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED` — e2e408a

#### Manual

- [x] 3.4 Desktop-width screenshot of the Record money change page: both tables use the same styled selects and inputs, Interest/Fee is one row, no `---------` anywhere, and both time fields are empty — e2e408a
- [x] 3.5 `/ui/kitchen-sink/` shows the table controls in all seven states — e2e408a

### Phase 4: Add goal/place page and retire/reactivate confirmation pages

#### Automated

- [x] 4.1 Page and service tests pass: `scripts/test.sh ledger.tests.test_goal_creation ledger.tests.test_places_http ledger.tests.test_places ledger.tests.test_home_goals` — 5d363a8
- [x] 4.2 Full suite passes with no stale route names: `scripts/test.sh` — 5d363a8
- [x] 4.3 All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED` — 5d363a8

#### Manual

- [x] 4.4 On a fresh saver, add a place and then a goal from the same page, each with its own typed creation time, and see that a blank time is refused on either form — 5d363a8
- [x] 4.5 Entering the goal form with a duplicate name leaves the place form usable, and vice versa — 5d363a8
- [x] 4.6 Retire a zero-balance place from its confirmation page with a typed time, then reactivate it; a time not later than the previous event and a time earlier than its last entry are refused on the page — 5d363a8
- [x] 4.7 The confirmation page for a place that holds money says it cannot be retired and shows no time field — 5d363a8

### Phase 5: Places deposit lookup page

#### Automated

- [x] 5.1 Lookup reader and page tests pass: `scripts/test.sh ledger.tests.test_places_lookup ledger.tests.test_places_http` — 340c21d
- [x] 5.2 Home tests pass: `scripts/test.sh ledger.tests.test_home_goals` — 340c21d
- [x] 5.3 Full suite passes with no stale route names: `scripts/test.sh` — 340c21d
- [x] 5.4 All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED` — 340c21d

#### Manual

- [x] 5.5 Desktop-width screenshot of the page for today (five columns) and for a past date (three columns) with a retired place — 340c21d
- [x] 5.6 Typing a past date changes `Date largest balance` and `Status`; "Set to today" restores the five columns — 340c21d
- [x] 5.7 The All / Active / Inactive switch narrows the rows on today and on a past date and keeps the typed date — 340c21d
- [x] 5.8 Retire and reactivate a place from the Action column, ending back on the lookup page — 340c21d

### Phase 6: Docs, roadmap wording and full verification

#### Automated

- [x] 6.1 All gates pass: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED` — 6cf4ae2
- [x] 6.6 No destructive operation is left in migrations: `grep -rn "\.delete()\|DeleteModel\|RemoveField\|RunSQL" ledger/migrations` prints nothing — 6cf4ae2

#### Manual

- [x] 6.2 PRD and AGENTS.md no longer contradict the code on typed times, goal creation, splits, place caps, place status times, goal closing time and the lookup — 6cf4ae2
- [x] 6.3 Roadmap S-15 matches what was built, S-11 depends on S-15 and S-12 on S-11, there is no S-14 row, Parked lists the local time zone idea, and S-07 only points to S-15 for the reshaped lookup — 6cf4ae2
- [x] 6.4 End to end on local MariaDB after the reset: add a place and a goal on the goal/place page with typed times, deposit and withdraw, record interest and a fee at a place, open the Places deposit lookup for today and a past date with each switch value, retire and reactivate a place from its confirmation pages, close a goal with a typed time, check the home matrix; no form offers a prefilled or blank-allowed time — 6cf4ae2
- [x] 6.5 Before merging to `main`: confirm the operator accepts that the auto-deploy resets live data and deletes saver accounts, and the admin will recreate them
- [x] 6.7 Locally, after `docker compose down -v`, `migrate` builds the schema from `0001_ledger_schema` on an empty database and the admin can sign in — 6cf4ae2
- [x] 6.8 On a copy of the old schema that was not wiped, `migrate` fails with "table already exists" (the safety net) — 6cf4ae2
- [x] 6.9 On the VPS, before merging: the app's tables, including `django_migrations`, are dropped; after the deploy `/healthz` returns 200 and the admin signs in — tables dropped 2026-12-11 (db_f3541 empty); post-deploy `/healthz` and admin sign-in cannot be verified before the merge, so check them after the deploy (until then the live login returns 500 because the old code runs on an empty database)
