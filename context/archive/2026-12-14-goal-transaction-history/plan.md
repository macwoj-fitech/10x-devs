# Goal transaction history (S-11 + S-12, extended) Implementation Plan

## Overview

Record every saver action (money changes, goal opening and closing, place opening, retiring and
reactivating) as one ordered journal of `Entry` rows that carries an optional message. On top of it,
build a History page with a 3×3 filter grid, a day-grouped table with end-of-day summaries, and a
real JSON download shaped like `history.json`. The same slice makes the entry-time check refuse a
deposit and a withdrawal in one place in one minute, and makes every time error name the time that
would be accepted. It also adjusts the Places deposit lookup and the home page, and brings the PRD,
AGENTS.md, CLAUDE.md and the roadmap in line (S-12 folds into this change).

Inputs: `context/changes/goal-transaction-history/frame.md` (authoritative framing), `prompt.md` and
`history.json` at the repo root (the request and the export example, untracked).

## Current State Analysis

From the frame's Hypothesis Investigation, confirmed against the code:

- **No shared order and nowhere to store a message.** Money changes are `Transaction` rows
  (`ledger/models.py:68-107`), place actions are `PlaceStatusEvent` rows (`models.py:45-65`), and goal
  opening and closing exist only as `Goal.created_at` and `Goal.closed_at` (`models.py:15-17`).
  The three tables have separate ID sequences, so "same minute → later ID on top" cannot compare a
  goal opening with a deposit. Unrelated scopes can share a minute legally.
- **Every writer already locks the saver row first** (`goals.py:161`), and then takes goals in pk order
  and the place. A journal row written inside that lock gets an ID that equals the recording order.
- **Interest and fee rows of one entry share an `entry_id` UUID** (`goals.py:415,459`).
  `apply_interest` and `apply_fee` return it, and tests read it (`test_interest.py`, `test_fee.py`).
- **Point 4.** `checked_entry_time` receives place → goal ids, but not the kind of each movement
  (`goals.py:141-196`). Within one minute, deposits alone or withdrawals alone give the same lookup
  peak in any order. A mix of the two depends on recording order (`places.py:116-133`).
- **Point 7.** `checked_entry_time` raises at the *first* failing bound (`goals.py:166-195`).
  `close_goal` (`goals.py:288-301`) and `_require_after_last_event` (`places.py:23-30`) raise on
  their own after it, so the reported bound is often not the binding (latest) one. A future time
  says only "cannot be in the future" (`views.py:404-407`, `forms.py:139-140`). No exception carries
  the time it compared against.
- **Points 5, 6, 8 are mechanical.** The lookup shows both columns when `is_today`
  (`places_lookup.html:38-49`). The All/Active/Inactive switch is a row of links outside the form,
  with a hidden `status` (`places_lookup.html:11,25-29`, `views.py:648-656`). The "Record money
  change" button greys out only when there are no goals (`home.html:41-45`). With no active place,
  `MoneyChangeView` redirects with a notice (`views.py:505-507`).
- **The templates' only script is two inline `onsubmit` handlers** (`money.html:10,49`). AGENTS.md
  forbids a JS *dependency* and a build step, not a small script.
- **DATA STATUS is DISPOSABLE**, and the whole history is one regenerated migration
  (`context/foundation/migrations-and-data.md`). There is no E2E setup (`test-plan.md:118`).

## Desired End State

- Every saver action writes exactly one `Entry` (interest and fee: one `Entry` plus one `Transaction`
  per receiving goal). Each `Entry` has the typed time, an optional message of at most 200 characters,
  and an id that gives the recording order.
- All seven time-stamping forms show an optional "Message" box next to the date and time.
- In one place, a deposit and a withdrawal can't share a minute. Two deposits, or two withdrawals,
  still can.
- Every time error names the time that would be accepted, taken from the binding (latest) bound, and a
  future time or date names the current time or today.
- A "History" page (linked from home) filters by places, goals, date range and three action
  categories. It shows days newest first, lines latest first (a tie goes to the later id), and
  end-of-day Goals and Places summaries per day. "Download" returns the same data as an attachment
  JSON file shaped like `history.json`.
- The Places deposit lookup shows one balance column, picked by the date. Its status filter is a
  drop-down next to the date, and the buttons are rearranged.
- "Record money change" is enabled only with at least one open goal and one active place.
- The PRD, AGENTS.md, CLAUDE.md, `migrations-and-data.md` and the roadmap describe the new behaviour.
- `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`.

### Key Discoveries:

- Lock order and write protocol: `goals.py:324-388` (movements), `goals.py:400-430` (interest),
  `places.py:148-175` (retire). The new `Entry` row is created inside the same `atomic()` block, after
  validation and before the `Transaction` / `PlaceStatusEvent` rows that point at it.
- `split_proportionally` / `split_fee_oldest_first` drop zero shares (`goals.py:427,471`): a goal
  with a zero share gets no line, which is also what the history shows.
- The fixture helper `make_entry` inserts `Transaction` rows directly (`ledger/tests/support.py:109-113`)
  and needs an `Entry` now.
- `delete_saver_account` deletes children before parents because of `PROTECT` FKs
  (`ledger/accounts.py:12-21`). `Entry` sits between the rows and their goal and place.
- Admin must never read saver data: `Entry` is not registered in `ledger/admin.py`.
- The regenerated migration must get a **new name**: `migrations-and-data.md` §1 relies on the name
  change to make an unwiped database fail loudly.

## What We're NOT Doing

- No charts (the PRD non-goal on charts stays; only "summaries, reports, exports" is lifted for History).
- No editing or deleting of entries or messages: the journal stays append-only.
- No multi-select of goals or places. A filter picks exactly one, or one of the "All …" options.
- No status-as-of-the-range filtering. "All open / closed / active / retired" and the R2 lists use the
  status **now**. The one refinement is the `include_earlier_active_history` box (see the agreed
  decisions), which narrows an active place's lines, not its status.
- No balance snapshots for days without a shown line, and no other export formats (CSV, PDF).
- No JS library, bundler or build step: one small static vanilla script, and the page works without
  it because the server re-validates.
- No Playwright/E2E setup and no automated cross-browser testing. The manual checks are done in
  Firefox. The other mainstream browsers are covered by the browser rule in Critical Implementation
  Details, and by server-side validation that makes every page work without the script.
- No change to the interest/fee split arithmetic (`ledger/money.py`). Messages never reach it.
- No admin view of entries or messages.

## Implementation Approach

Journal first: an `Entry` header row per action is the single ordered, message-carrying record. It is
the more flexible model, because a future action kind adds a `kind` value and, if needed, its own
detail table, without widening one shared table. `Transaction` and `PlaceStatusEvent` stay as detail
rows that point to their `Entry`. `Goal.created_at` / `closed_at` and `Place.retired_at` stay as
mirrors for the existing reads.

The time check then learns movement kinds (point 4). It collects *every* bound of an action into one
list and reports the latest (point 7). Close and status changes pass their extra bounds in rather than
raising separately.

The history is a pure read model in `ledger/history.py`. One builder turns a validated filter into
days → lines → summaries. The page and the JSON serializer both render from that one structure, so
they cannot disagree.

Agreed decisions on the history rules (kept verbatim as the contract for Phases 4–5):

- **Filters are independent axes.** Goal actions follow only the goal filter, place actions only the
  place filter, and money changes follow both. A goal opening is never hidden by a place filter.
- **Status filters use the status now.** A place retired now is never shown under "All active" or
  "Select active", and a place active now is never shown under the retired modes. One refinement
  (decided after Phase 4 was built): the filter field `include_earlier_active_history`, default
  unticked, applies **only** to "All active" and "Select active". Unticked, each active place shows
  only the lines from its latest opened or reactivated time on, and the Goals and Places summaries
  count that place on day D only when D ends after that time (so the summaries agree with the lines).
  Ticked, an active place shows its whole history. The box is greyed out and ignored for "All",
  "All retired" and "Select retired", which stay status-now with full history. It is not one of the
  three category boxes, so it never counts toward "at least one box must be ticked".
- **An interest or fee appears once per receiving goal**, with that goal's share and the entry's single
  message. With a goal filter, only that goal's share line appears.
- **Days**: only days with at least one shown line get a group. Each group has its lines and both
  summaries (summaries ignore the three category boxes).
- **Goals summary**, for each day D: the filtered goals created before the end of D and not closed
  before the start of D (a goal closed on D is included). Under each goal, every shown place where
  the goal's balance at the end of D is not zero, **or** where the goal had a money change on D. So
  on the day it drops to 0.00 the place shows as `place A: 0.00`, and from the next day it is gone.
  - Several places shown (All / All active / All retired): append `Total` = the sum of the shown place
    lines. A goal with no place line shows only `Total: 0.00`.
  - One place selected: no `Total`, and goals with no line for that place are left out.
- **Places summary** (mirrors the goal rules): the filtered places opened before the end of D that
  are active at the end of D or had a status change on D (so a place retired on D is included). A
  place's value is the sum of the *filtered goals'* balances in it at the end of D.
  - One goal selected: places where that goal has a zero balance and no change on D are left out.
  - `Total` = the sum of the shown place lines, skipped when one place is selected.
- **Order**: days newest first. Lines in a day are latest first, ties broken by the later `Entry.id`
  and then the later `Transaction.id`. Summaries come at the end of each day. The file uses the same
  order as the page.

## Critical Implementation Details

- **Migration name must change.** Regenerate the single migration under a new name (e.g.
  `0001_ledger_journal_schema`) and delete `0001_ledger_schema.py`. An unwiped database then fails
  `migrate` with "table already exists" instead of treating the new schema as already applied. Local
  databases are wiped with `docker compose down -v`, and the VPS app tables must be dropped **before**
  the merge to `main`, because the merge auto-deploys.
- **Entry ids need the row back.** Create each `Entry` with `.create()` (or a `bulk_create` that returns
  pks) before the detail rows, because the detail rows need its id. Ids are only a valid recording
  order because the row is created after the saver lock is taken.
- **Exact money in JSON.** Python's `json` writes `Decimal` as an error and floats as `1100.0`.
  Summary amounts must be emitted as two-decimal number tokens (`1100.00`) built from minor units,
  never through a float. Line amounts are string keys (`"100.00"`), as in `history.json`.
- **Binding bound vs. first bound.** The bound to report is the maximum over every bound that applies
  to the action, not the first one that fails. Example: goal created 10:00, place reactivated 11:00,
  typed 09:00 → the error names 11:00.
- **Any mainstream desktop browser, not one.** The target is the PRD's: the latest two major
  versions of the mainstream desktop browsers (`prd.md:210-211`), meaning Chrome, Edge, Firefox and
  Safari. Every HTML, CSS and JS feature this slice adds (Phases 1, 3 and 5) must be marked
  "Baseline widely available" on MDN, and nothing may depend on one browser's behaviour. In
  particular:
  - R2 options are filtered by rebuilding the list, never by hiding `<option>` elements, because
    Safari has not reliably honoured hidden options in a select.
  - The download is a plain `Content-Disposition: attachment` response with an ASCII filename, so
    every browser saves it. Nothing relies on a browser's built-in JSON viewer.
  - `form="<id>"` (Phase 3) and `formaction` (Phase 5) are Baseline widely available and need no
    script.

  The manual checks run in Firefox. This rule is what covers the other browsers.

## Phase 1: Entry journal and messages

### Overview

Introduce the `Entry` journal. Every writer creates one, with an optional message, and the seven forms
get a "Message" box next to their time. After this phase every action is recorded in order with its
message, though nothing reads it yet.

### Changes Required:

#### 1. Journal model and detail links

**File**: `ledger/models.py`

**Intent**: Add the `Entry` header model as the single ordered record of a saver's actions. Point
`Transaction` and `PlaceStatusEvent` at it, replacing the interest/fee `entry_id` UUID.

**Contract**: `Entry(saver FK PROTECT, kind, occurred_at, message CharField(max_length=200, blank=True),
goal FK PROTECT null, place FK PROTECT null, created_at auto_now_add)`, `Meta.ordering =
['occurred_at', 'id']`.
- `Entry.Kind`: `deposit, withdrawal, interest, fee, goal_opened, goal_closed, place_opened,
  place_retired, place_reactivated`.
- A `CheckConstraint` ties the nullability of `goal` and `place` to `kind`:
  - deposit and withdrawal have both;
  - interest and fee have a place and no goal;
  - goal kinds have a goal and no place;
  - place kinds have a place and no goal.
- `Transaction.entry_id` (UUID) is replaced by `Transaction.entry` (FK PROTECT, NOT NULL,
  `related_name='transactions'`). `Transaction.kind` and `occurred_at` stay as copies of the entry's,
  so existing queries and the sign constraint are unchanged.
- `PlaceStatusEvent.entry` is a OneToOne PROTECT, NOT NULL.

#### 2. Regenerated migration

**File**: `ledger/migrations/0001_ledger_journal_schema.py` (new); `ledger/migrations/0001_ledger_schema.py` (deleted)

**Intent**: Replace the single migration by a `makemigrations` regeneration under a new name, so an
unwiped database fails loudly (see Critical Implementation Details).

**Contract**: Only table and constraint creation, with no `RunPython`, `.delete()` or `RunSQL`, so
`grep -rn "\.delete()\|DeleteModel\|RemoveField\|RunSQL" ledger/migrations` prints nothing.

#### 3. Writers create entries

**File**: `ledger/goals.py`, `ledger/places.py`

**Intent**: Every writer creates its `Entry` (with the message) inside its existing `atomic()` block,
after validation and before the detail rows. The lock order stays saver → goals (pk order) → place.

**Contract**: Each of these gains a keyword `message: str = ''`: `create_goal`, `close_goal`,
`apply_movements`, `apply_interest`, `apply_fee`, `create_place`, `retire_place`, `reactivate_place`.
- `apply_movements` creates one `Entry` per movement (all carrying the message), and its
  `Transaction` points at it.
- `apply_interest` / `apply_fee` create one `Entry` (kind interest/fee, place set, goal NULL) and
  return it instead of the UUID.
- `create_goal` / `close_goal` write `goal_opened` / `goal_closed`.
- `create_place` / `retire_place` / `reactivate_place` write `place_opened` / `place_retired` /
  `place_reactivated`, and their `PlaceStatusEvent` points at it.

#### 4. Account deletion order

**File**: `ledger/accounts.py`

**Intent**: Keep admin account deletion working with the new `PROTECT` chain.

**Contract**: Delete in this order: `Transaction` → `PlaceStatusEvent` → `Entry` (for this saver) →
`Goal` → `Place` → user. The return value stays `(goal_count, transaction_count)`.

#### 5. Message field on every time-stamping form

**File**: `ledger/forms.py`

**Intent**: Give each action an optional message box, placed next to its time.

**Contract**: A shared `message_field()` returns `CharField(label='Message', max_length=200,
required=False)`. It is added right after the time field on `MovementsForm`, `EntryForm`, `GoalForm`,
`PlaceForm`, `GoalCloseForm`, `PlaceRetireForm` and `PlaceReactivateForm`.

#### 6. Views pass the message; templates render it beside the time

**File**: `ledger/views.py`, `ledger/templates/ledger/{money,goal_place_create,goal_close,place_status_change}.html`, `ledger/static/ledger/components.css`

**Intent**: Pass `cleaned_data['message']` to each service. Render the message input on the same row
as the date and time.

**Contract**: Add a component class (e.g. `.field-pair`) in `components.css` for "time + message side
by side", with no `style=` attributes. The kitchen sink shows it in its states.

#### 7. Test helpers and existing tests

**File**: `ledger/tests/support.py`, `ledger/tests/test_interest.py`, `ledger/tests/test_fee.py`, `ledger/tests/test_accounts.py`, `ledger/tests/test_goal_models.py`, other tests that use `entry_id`

**Intent**: Move the fixtures and assertions from `entry_id` to `entry`. Give `make_entry` an `Entry`.

**Contract**: `make_entry(**fields)` creates an `Entry` with a matching kind, place and time, then the
`Transaction`. New tests in `ledger/tests/test_journal.py` cover:
- each writer writes exactly one `Entry` of the right kind, with the message (interest/fee: one
  `Entry`, N `Transaction`s);
- the `Entry` ids follow the recording order across kinds within one minute;
- the kind/nullability constraint rejects a bad row;
- a 201-character message is refused on a form;
- account deletion removes the entries.

### Success Criteria:

#### Automated Verification:

- Local database wiped and the new migration applies: `docker compose down -v && docker compose up -d`, then `set -a; . ./.env; set +a; uv run python manage.py migrate`
- No destructive operation in migrations: `grep -rn "\.delete()\|DeleteModel\|RemoveField\|RunSQL" ledger/migrations` prints nothing
- Journal tests pass: `scripts/test.sh ledger.tests.test_journal`
- Full gate passes: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- Each of the 7 forms shows an optional Message box next to its date and time, and an action submitted with and without a message succeeds
- Kitchen sink shows the time + message row in its states

**Implementation Note**: After completing this phase and all automated verification passes, pause here for manual confirmation from the human that the manual testing was successful before proceeding to the next phase.

---

## Phase 2: Time rules (mixed-kind minute, binding-time errors)

### Overview

Make the entry-time check know movement kinds and refuse a deposit and a withdrawal in one place in one
minute (point 4). Collect every bound of an action and report the latest one with its time, and
name the current time or today on a future time or date (point 7).

### Changes Required:

#### 1. Kind-aware, binding-bound time check

**File**: `ledger/goals.py`

**Intent**: Replace "raise at the first failing bound" with "collect all applicable bounds and raise
for the latest". Add the same-minute mixed-kind refusal for movements.

**Contract**:
- `checked_entry_time(saver, places, occurred_at, *, closing_goal_id=None, status_place_id=None)`.
- `places` maps each place to `{goal_id: 'deposit' | 'withdrawal'}` for movements, or to `None` for a
  whole-place entry (interest, fee, retire).
- The bounds:
  - the creation time of each named goal;
  - the place's latest opened or reactivated time;
  - the latest entry of that goal in that place, and the latest interest/fee in the place;
  - for a whole place, the latest entry of any kind in it;
  - with `closing_goal_id`: the goal's creation time and its latest entry in any place;
  - with `status_place_id`: the place's last status event.
- `EntryTimeTooEarly(bound: datetime, reason: str)` is raised for the maximum bound when
  `occurred_at <= bound`.
- A new `EntryTimeTaken(at, existing_kind, place_name)` is raised when a deposit is typed at the exact
  minute of a withdrawal in the same place, or the reverse, including both kinds in one request.
- `DepositTimeInFuture(now)` carries the current minute.
- The saver-row lock stays the first statement.

#### 2. Callers pass their extra bounds instead of raising separately

**File**: `ledger/goals.py` (`close_goal`, `apply_movements`), `ledger/places.py` (`retire_place`, `reactivate_place`, `_require_after_last_event`)

**Intent**: Every bound of one action is judged in one place, so the reported bound is always the binding one.

**Contract**:
- `close_goal` passes `closing_goal_id` and drops its own two raises.
- `retire_place` passes `{place_id: None}` and `status_place_id`.
- `reactivate_place` passes `status_place_id`.
- `_require_after_last_event` is removed.
- `apply_movements` builds the kind map.

#### 3. Messages that name the accepted time

**File**: `ledger/views.py` (`_time_error_message`), `ledger/forms.py` (`PlacesLookupForm.clean_date`)

**Intent**: Turn the exceptions into field errors that tell the saver what to type.

**Contract**: All times are shown in Polish local time as `dd-mm-yyyy hh:mm` (dates as `dd-mm-yyyy`),
the format the widgets use.
- Too early: `Enter a time after <bound>: <reason>.`
  For example: `Enter a time after 16-12-2026 11:00: Bank A was reactivated then.`
- Taken: `A withdrawal from Bank A is already recorded at 16-12-2026 10:00. A deposit and a withdrawal
  in one place need different minutes.`
- Future time: `The time cannot be in the future. It is now 16-12-2026 10:42.`
- Future lookup date: `The date cannot be in the future. Today is 16-12-2026.`
- Every view catches the new exception alongside the existing time exceptions.

#### 4. Tests

**File**: `ledger/tests/test_time_rules.py` (new), existing tests asserting old messages (≈43 assertions across `test_movements.py`, `test_goal_closing.py`, `test_places.py`, `test_places_http.py`, `test_places_lookup.py`, `test_home_*.py`, `test_interest.py`, `test_fee.py`, `test_goal_creation.py`)

**Intent**: Pin the new rule and the binding-bound reporting. Update the old message assertions to the
new wording, because the requirement changed.

**Contract**: Cases:
- the user's point 4 example: goal 1 deposits and withdraws in A at different minutes, then goal 2 is
  refused at the withdrawal's minute and accepted at the next minute; two deposits share a minute
  fine;
- binding bound across goal creation and place reactivation (the 10:00 / 11:00 / 09:00 example);
- `close_goal` with creation versus a later entry;
- retire with a last status event versus a later entry;
- future time and future lookup date name now and today.

### Success Criteria:

#### Automated Verification:

- Time-rule tests pass: `scripts/test.sh ledger.tests.test_time_rules`
- Full gate passes: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- On Record money change, a deposit typed at the minute of an existing withdrawal in the same place shows the "different minutes" error; the next minute is accepted
- A back-dated close, retire and deposit each show the accepted time from the latest bound, and a future time shows the current time

**Implementation Note**: After completing this phase and all automated verification passes, pause here for manual confirmation from the human that the manual testing was successful before proceeding to the next phase.

---

## Phase 3: Lookup and home tweaks (points 5, 6, 8)

### Overview

Show one balance column on the Places deposit lookup, replace the status button row with a drop-down,
rearrange the buttons, and grey out "Record money change" until it can succeed.

### Changes Required:

#### 1. One balance column

**File**: `ledger/templates/ledger/places_lookup.html`, `ledger/views.py` (`PlacesLookupView`)

**Intent**: A past date shows only "Date largest balance". Today shows only "Current balance" (plus the
Retire/Reactivate column), because today's largest balance is only final the next day.

**Contract**: The column choice depends on `is_today`. `places_on_date` keeps its signature, but a place
with no entry on the chosen day now reports the balance it carried in (0.00 when it held nothing)
instead of a dash (see Phase 6 item 1, FR-017).

#### 2. Status drop-down and button layout

**File**: `ledger/templates/ledger/places_lookup.html`, `ledger/views.py`, `ledger/forms.py`

**Intent**: Remove the All/Active/Inactive link row. Put a `status` drop-down (All, Active, Inactive)
to the right of the date inside the form. Put "Show places" where "All" was (below the card) and "Set
to today" where "Show places" was.

**Contract**:
- `PlacesLookupForm.status` is rendered as a select.
- "Show places" is a submit button tied to the form by `form="<form id>"` (no script).
- The `switch` context and the hidden `status` input go.
- "Set to today" keeps the chosen status in its URL.
- The query parameters (`date_0..2`, `status`) are unchanged, so old links keep working.

#### 3. Record money change availability

**File**: `ledger/views.py` (`HomeView`), `ledger/templates/ledger/home.html`

**Intent**: Enable the button only with at least one open goal **and** one active place.
`MoneyChangeView`'s redirects stay as a backstop.

**Contract**: The context flag is `can_record_money = bool(goals) and bool(active places)`. The
disabled state uses the existing `.btn.is-disabled` span.

#### 4. Tests

**File**: `ledger/tests/test_places_lookup.py`, `ledger/tests/test_home_goals.py` (or `test_home_movements.py`)

**Intent**: Assert on visible text, not markup.

**Contract**:
- A past date shows "Date largest balance" and no "Current balance"; today shows the reverse.
- The status select filters the rows, and no All/Active/Inactive links remain.
- Home: goals with no active place, or an active place with no goals → the button is disabled; both
  → it is a link.

### Success Criteria:

#### Automated Verification:

- Lookup and home tests pass: `scripts/test.sh ledger.tests.test_places_lookup ledger.tests.test_home_goals`
- Full gate passes: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- Lookup layout matches point 6: Show places at the former "All" position, Set to today at the former "Show places" position, status drop-down to the right of the date
- Home: retiring the only active place greys out "Record money change"

**Implementation Note**: After completing this phase and all automated verification passes, pause here for manual confirmation from the human that the manual testing was successful before proceeding to the next phase.

---

## Phase 4: History builder and JSON serializer

### Overview

A pure read model: turn a validated filter into days, lines and summaries following the agreed rules,
and serialize it to the `history.json` shape. This phase has no page yet; it is driven by tests.

### Changes Required:

#### 1. Filter and result types

**File**: `ledger/history.py` (new)

**Intent**: Name the filter and the output so the page, the download and the tests share one contract.

**Contract**:
- `HistoryFilter`: `place_mode ∈ {all, all_active, all_retired, select_active, select_retired}`,
  `place_id`, `goal_mode ∈ {all, all_open, all_closed, select_open, select_closed}`, `goal_id`,
  `date_from: date | None`, `date_to: date | None` (inclusive Polish-local days, `None` = no limit),
  `place_actions`, `goal_actions`, `money_changes` (bools), and `include_earlier_active_history`
  (bool, default False; only read when `place_mode` is `all_active` or `select_active`).
- `HistoryDay(day, lines, goal_summary, place_summary)`.
- `HistoryLine(occurred_at, category, goal_name | None, place_name | None, action, amount_minor |
  None, message)`. Its `action` is one of `deposit, withdrawal, interest, fee, open, close, retire,
  reactivate`, and `amount_minor` is unsigned.
- Goal summary rows carry their place lines and an optional total. Place summary rows carry a value
  and an optional total.

#### 2. Builder

**File**: `ledger/history.py`

**Intent**: Implement the agreed rules (see Implementation Approach): independent filter axes, status
now, one line per receiving goal for interest and fee, days with lines only, summaries with the
non-zero-or-changed place rule, Totals as sums of shown lines, single-place / single-goal omissions,
and newest-first ordering with id tie-breaks.

**Contract**: `build_history(saver, history_filter) -> list[HistoryDay]`.
- Everything is scoped to `saver`.
- Money lines come from `Transaction` joined to `Entry` (message, entry id).
- Goal and place lines come from `Entry` kinds `goal_*` and `place_*`.
- The sort key, descending, is `(occurred_at, entry_id, transaction_id or 0)`.
- Day boundaries use `places.polish_day_bounds`.
- Summary balances come from one ordered pass over the saver's transactions up to the end of the
  latest shown day, with no aggregate query per day.

#### 3. JSON serializer

**File**: `ledger/history.py`

**Intent**: Emit exactly the structure of `history.json`, with real dates, times and names.

**Contract**: `history_json(days) -> str`, a list of `{"<dd-mm-yyyy>": [ ...lines, {"Goals balance
summary": [...]}, {"Places balance summary": [...]} ]}`. Each line is one of:
- `{"<hh-mm>": {"Money change": {"<goal>": {"<place>": {"<kind>": {"<amount 0.00>": "<message>"}}}}}}`
- `{"<hh-mm>": {"Goal action": {"<goal>": {"open"|"close": "<message>"}}}}`
- `{"<hh-mm>": {"Place action": {"<place>": {"open"|"retire"|"reactivate": "<message>"}}}}`

Summary values are two-decimal number tokens. The output is UTF-8 with `ensure_ascii=False`, so Polish
names stay readable.

#### 4. Tests

**File**: `ledger/tests/test_history.py` (new)

**Intent**: Pin each agreed rule with the examples from planning.

**Contract**: Cases:
- independent axes: place A plus all goals still shows a goal closing for a goal that only used B,
  and a goal opening with no money;
- status-now filters;
- the `include_earlier_active_history` box: unticked, a reactivated active place loses its lines (and
  its summary rows on days) before the latest reactivation; ticked, it keeps them; a place never
  retired is unaffected; a place retired now is never shown under an active mode either way; the box is
  ignored for `all`, `all_retired` and `select_retired`;
- an interest split as one line per goal sharing one message, and only one line under a goal filter;
- a same-minute tie across kinds (goal 1 / place A and goal 2 / place B), with the later id on top;
- only days that have lines;
- goal 1 with A 1100.00 and B 505.00 → Total 1605.00 under All, only `place A 1100.00` (no Total)
  under A;
- goal 3 (withdrawn earlier) → `Total 0.00` under All;
- a withdrawal to zero on D → `place A: 0.00` on D and absent on D+1;
- a fresh goal: `Total 0.00` under All, left out under a single place;
- Places summary: place C retired on D is listed at 0.00; A = 1100.00 under goal 1 only; C is left
  out under goal 1 only;
- the inclusive date range;
- the JSON matches a structure built from `history.json` for a one-day fixture, and `100.00` appears
  as the key `"100.00"` and the number `1100.00`.

### Success Criteria:

#### Automated Verification:

- History builder tests pass: `scripts/test.sh ledger.tests.test_history`
- Full gate passes (including mypy on the new module): `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

**Implementation Note**: After completing this phase and all automated verification passes, pause here for manual confirmation from the human that the manual testing was successful before proceeding to the next phase.

---

## Phase 5: History page, download and filter script

### Overview

The History page with the 3×3 filter grid, Show / Download / Back to goals, the day-grouped tables and
the attachment download, plus the small script for the live filter behaviour.

### Changes Required:

#### 1. Filter form

**File**: `ledger/forms.py`

**Intent**: Validate the grid server-side so the page works without the script.

**Contract**: `HistoryFilterForm` (GET) has:
- `places` (R1C1, "Show places": All / All active / All retired / Select active / Select retired)
  and `place` (R2C1);
- `goals` (R1C2, "Show goals": All / All open / All closed / Select open / Select closed) and
  `goal` (R2C2);
- `date_from` (R1C3) and `date_to` (R2C3), each a `DateOnlyField` that is not required;
- `place_actions` (R3C1), `goal_actions` (R3C2) and `money_changes` (R3C3), all checkboxes;
- `include_earlier_active_history`, a fourth checkbox labelled "Include earlier history of active
  places", default unticked, placed **below the 3×3 grid** (not in the R3 category row) and set apart so
  it stands out a little; the exact styling is tuned after a manual look.

`clean()`:
- a "Select …" mode needs an id from the saver's places or goals with the matching status *now*;
- at least one of the three category boxes must be ticked (the fourth box does not count);
- `date_from` must not be after `date_to`.

`to_filter() -> HistoryFilter`. An unbound first visit has all three category boxes ticked, the
fourth box unticked and no dates. The fourth box is only passed on for "All active" and "Select
active"; for other modes it is ignored.

#### 2. Views and routes

**File**: `ledger/views.py`, `ledger/urls.py`

**Intent**: One page and one download endpoint, both behind `SaverRequiredMixin`, both built from
`build_history`.

**Contract**:
- `GET /history/` (`history`) renders the form. When bound and valid it also renders the days.
- `GET /history/download/` (`history_download`) on a valid form returns `application/json;
  charset=utf-8` with `Content-Disposition: attachment; filename="<username>-history-<dd-mm-yyyy of today>.json"`, where the username is reduced to ASCII
  (`[^A-Za-z0-9._-]` becomes `_`) so the header stays safe (PRD FR-021).
  On an invalid form it re-renders the page with errors.
- Show and Download are two submit buttons of one GET form. Download uses `formaction` pointing at
  the download URL, so it needs no script.

#### 3. Template and components

**File**: `ledger/templates/ledger/history.html` (new), `ledger/static/ledger/components.css`, `ledger/templates/ledger/kitchen_sink.html`, `ledger/templates/ledger/home.html`

**Intent**: Lay out the 3×3 grid as described in `prompt.md` point 1, the buttons in order Show,
Download, Back to goals, and per day a lines table plus the Goals and Places summary tables. Add a
"History" button on home.

**Contract**:
- The lines table columns are Time, Type, Goal, Place, Action, Amount, Message.
- The summary tables show the goal → place → amount rows with the Total rows when present.
- New component classes (e.g. `.filter-grid`, `.history-day`) go in `components.css`, using tokens
  only and no `style=`.
- On first render the server already disables R2 when R1 is an "All …" mode, and disables Show and
  Download when no box is ticked.
- The kitchen sink shows the filter grid and a history day in the seven states.

#### 4. Filter script

**File**: `ledger/static/ledger/history.js` (new), loaded only by `history.html`

**Intent**: The live behaviour: R1/R2 enabling, the R2 lists depending on R1, and Show/Download
greyed out with no box ticked.

**Contract**:
- Vanilla JS with no dependencies, included with `{% static %}` (manifest storage), using only DOM
  APIs that are Baseline widely available (see Critical Implementation Details).
- The server renders every R2 `<option>` with `data-status` (active/retired, open/closed). When the
  page loads, the script keeps a copy of all of them. For "All …" modes it disables R2. Otherwise it
  enables R2, rebuilds the list from the copy with only the options whose status matches, and
  selects the first. It never hides individual options.
- The script toggles `disabled` on Show and Download from the three category checkboxes only.
- The script greys out `include_earlier_active_history` unless R1C1 is "All active" or "Select
  active".
- The server stays authoritative.

#### 5. Tests

**File**: `ledger/tests/test_history_http.py` (new)

**Intent**: HTTP-level behaviour, asserting text and order.

**Contract**:
- anonymous → login; protected admin → 403;
- another saver's place or goal id is refused;
- no category box ticked → an error and no results, even with the fourth box ticked;
- the fourth box is ignored (not passed on) for "All", "All retired" and "Select retired", and is
  greyed out by the server on first render unless R1C1 is "All active" or "Select active";
- `date_from` after `date_to` → an error;
- Show renders the day, the lines and the summaries in the right order;
- Download returns the attachment headers with an ASCII filename, and a body that `json.loads`
  parses and that equals `history_json(build_history(...))`;
- home links to History.

### Success Criteria:

#### Automated Verification:

- History HTTP tests pass: `scripts/test.sh ledger.tests.test_history_http`
- Full gate passes: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- R2 greys out for the "All …" options and lists only active/retired places (open/closed goals) for the "Select …" options; unticking all three boxes greys out Show and Download
- Show renders the day-grouped table with both summaries, matching a hand-checked scenario
- Download saves a `.json` file rather than opening it in a tab, and the saved file passes `python -m json.tool` and matches the structure of `history.json`
- Kitchen sink shows the filter grid and the history day in all seven states

**Implementation Note**: After completing this phase and all automated verification passes, pause here for manual confirmation from the human that the manual testing was successful before proceeding to the next phase.

---

## Phase 6: Docs and data reset

### Overview

Bring the product and agent docs in line with what the slice delivers. Fold S-12 into this change, and
run the one-time data reset the regenerated migration requires on the VPS.

### Changes Required:

#### 1. PRD

**File**: `context/foundation/prd.md`

**Intent**: Lift the non-goal deliberately and describe the new behaviour as requirements.

**Contract**:
- Non-Goals: "No charts, summaries, reports or exports" becomes "No charts". The History day
  summaries and the JSON download are now in scope.
- FR-009 is rewritten as account history (money changes, goal actions, place actions) on a History
  page with filters, newest first, with ties in recording order.
- New FRs: an optional message (≤200 characters) on every time-stamping action; end-of-day summaries
  following the agreed rules; the "Include earlier history of active places" option; the JSON
  download.
- FR-017 is updated: one balance column picked by the date, and a status drop-down. A place with no
  entry on the chosen day shows the balance it carried in (0.00 when it held nothing), not a dash.
- FR-014 / Business Logic gain the mixed-kind same-minute rule and the "errors name the accepted
  time" rule. Remove the duplicated last sentence of the Business Logic time section.
- Open Questions: "no export" is updated.

#### 2. Agent docs

**File**: `AGENTS.md`, `CLAUDE.md`, `context/foundation/migrations-and-data.md`

**Intent**: Keep the domain rules and the architecture notes true.

**Contract**:
- AGENTS.md domain rules: add the mixed-kind same-minute rule, and change the order to `(occurred_at,
  Entry.id)`.
- AGENTS.md UI section: allow one small page-specific vanilla script, with no dependency.
- CLAUDE.md: the `Entry` journal, writers create an `Entry`, `entry` replaces `entry_id`, and the
  `history.py` read model.
- `migrations-and-data.md` §1: the new migration name.

#### 3. Roadmap

**File**: `context/foundation/roadmap.md`

**Intent**: Record that S-11 now covers the account history across all actions and that S-12 is folded
into `goal-transaction-history`.

**Contract**: S-11 (body and at-a-glance) gets the extended outcome and resolves its unknowns. S-12 is
marked as folded into `goal-transaction-history` (outcome, unknowns resolved: optional, 200
characters, one message per interest/fee entry). Update the Backlog Handoff rows and the stream C
note. Only Status fields move through the lifecycle skills.

#### 4. VPS data reset (operator)

**File**: none (operational step, per `migrations-and-data.md` §2)

**Intent**: Make the deploy's `migrate` build the new schema on an empty database.

**Contract**: Before merging to `main`, drop only this app's tables on the VPS, including
`django_migrations`, then merge. The deploy recreates the schema and the admin. Check with `curl`
against `/healthz` (not `rc-service status`).

### Success Criteria:

#### Automated Verification:

- Full gate passes: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`
- No doc still claims exports are a non-goal: `grep -n "summaries, reports or exports" context/foundation/prd.md` prints nothing
- No stale reference to the UUID: `grep -rn "entry_id" AGENTS.md CLAUDE.md ledger --include=*.py --include=*.md` prints nothing

#### Manual Verification:

- PRD, AGENTS.md and roadmap read consistently with the agreed history rules (spot-check FR-009, the new FRs and S-11/S-12)
- VPS app tables dropped before the merge; after deploy `/healthz` answers and the History page works on `https://frog03-20541.wykr.es`

**Implementation Note**: After completing this phase and all automated verification passes, pause here for manual confirmation from the human that the manual testing was successful before proceeding to the next phase.

---

## Testing Strategy

### Unit Tests:

- Journal writes per writer, `Entry` id order across kinds within a minute, the kind/nullability
  constraint (`test_journal.py`).
- Mixed-kind same-minute rule; binding bound across every bound source; now/today in future errors
  (`test_time_rules.py`).
- Every agreed history rule, using the planning examples; JSON shape and exact number tokens
  (`test_history.py`).

### Integration Tests:

- HTTP: the seven forms accept and store messages; the lookup columns and status select; the home
  button state; the History page access control, validation, rendering order and download headers
  (`test_history_http.py`, updated `test_places_lookup.py`, `test_home_*.py`).
- All on MariaDB 10.5 through `scripts/test.sh`, using `ledger/tests/support.py` helpers
  (`next_minute()`, `make_place`, `create_goal`, `time_fields`).

### Manual Testing Steps:

1. Create goals 1–3 and places A–C, deposit, add interest in B with a message, close goal 3 and
   retire C on one day, then compare History "All" with the `history.json` example.
2. Repeat with place = A, then goal = goal 1, and check the Total and omission rules.
3. Try a deposit at the minute of a withdrawal in the same place, then the next minute.
4. Exercise the filter grid without and with JavaScript enabled; download the file and check it with
   `python -m json.tool`.

All manual checks are done in Firefox. Chrome, Edge and Safari are covered by the browser rule in
Critical Implementation Details, not by a hand check.

## Performance Considerations

One saver, small data. The builder computes summaries from one ordered pass over the saver's
transactions up to the latest shown day, plus two queries (lines and status events), instead of
an aggregate per day.

## Migration Notes

DATA STATUS is DISPOSABLE. The single migration is regenerated under a new name. Locally: `docker
compose down -v`, `up -d`, `migrate`. On the VPS, drop this app's tables (only this app's, because the
server is shared and has no backups) **before** merging to `main`. Otherwise the deploy fails with
"table already exists", which is the intended safety net. Rolling back the code after the reset
needs the same wipe again.

## References

- Frame brief: `context/changes/goal-transaction-history/frame.md`
- Request and export example: `prompt.md`, `history.json` (repo root, untracked)
- Writers and time check: `ledger/goals.py:141-196,219-222,276-307,310-474`, `ledger/places.py:23-40,148-192`
- Models: `ledger/models.py:6-107`
- Lookup: `ledger/views.py:607-664`, `ledger/templates/ledger/places_lookup.html`
- Home: `ledger/views.py:410-436`, `ledger/templates/ledger/home.html:38-51`
- Data reset procedure: `context/foundation/migrations-and-data.md`
- Docs to update: `context/foundation/prd.md:146,182-199,213-271,302-325`, `context/foundation/roadmap.md:104-105,464-507,527-528`
- Lessons: `context/foundation/lessons.md` (run `scripts/verify.sh` sync only; verify the VPS with a real health check)

## Progress

> Convention: `- [ ]` pending, `- [x]` done. Append ` — <commit sha>` when a step lands. Do not rename step titles. See `references/progress-format.md`.

### Phase 1: Entry journal and messages

#### Automated

- [x] 1.1 Local database wiped and the new migration applies — 1916338
- [x] 1.2 No destructive operation in migrations — 1916338
- [x] 1.3 Journal tests pass — 1916338
- [x] 1.4 Full gate passes — 1916338

#### Manual

- [x] 1.5 Each of the 7 forms shows an optional Message box next to its date and time, and an action submitted with and without a message succeeds — 1916338
- [x] 1.6 Kitchen sink shows the time + message row in its states — 1916338

### Phase 2: Time rules (mixed-kind minute, binding-time errors)

#### Automated

- [x] 2.1 Time-rule tests pass — d659a26
- [x] 2.2 Full gate passes — d659a26

#### Manual

- [x] 2.3 On Record money change, a deposit typed at the minute of an existing withdrawal in the same place shows the "different minutes" error; the next minute is accepted — d659a26
- [x] 2.4 A back-dated close, retire and deposit each show the accepted time from the latest bound, and a future time shows the current time — d659a26

### Phase 3: Lookup and home tweaks (points 5, 6, 8)

#### Automated

- [x] 3.1 Lookup and home tests pass — cd013f7
- [x] 3.2 Full gate passes — cd013f7

#### Manual

- [x] 3.3 Lookup layout matches point 6: Show places at the former "All" position, Set to today at the former "Show places" position, status drop-down to the right of the date — cd013f7
- [x] 3.4 Home: retiring the only active place greys out "Record money change" — cd013f7

### Phase 4: History builder and JSON serializer

#### Automated

- [x] 4.1 History builder tests pass — db00fc6
- [x] 4.2 Full gate passes (including mypy on the new module) — db00fc6

### Phase 5: History page, download and filter script

#### Automated

- [x] 5.1 History HTTP tests pass — dcc9f74
- [x] 5.2 Full gate passes — dcc9f74

#### Manual

- [x] 5.3 R2 greys out for the "All …" options and lists only active/retired places (open/closed goals) for the "Select …" options; unticking all three boxes greys out Show and Download — dcc9f74
- [x] 5.4 Show renders the day-grouped table with both summaries, matching a hand-checked scenario — dcc9f74
- [x] 5.5 Download saves a `.json` file rather than opening it in a tab, and the saved file passes `python -m json.tool` and matches the structure of `history.json` — dcc9f74
- [x] 5.6 Kitchen sink shows the filter grid and the history day in all seven states — dcc9f74

### Phase 6: Docs and data reset

#### Automated

- [x] 6.1 Full gate passes — 406f921
- [x] 6.2 No doc still claims exports are a non-goal — 406f921
- [x] 6.3 No stale reference to the UUID — 406f921

#### Manual

- [x] 6.4 PRD, AGENTS.md and roadmap read consistently with the agreed history rules (spot-check FR-009, the new FRs and S-11/S-12) — 406f921
- [x] 6.5 VPS app tables dropped before the merge
