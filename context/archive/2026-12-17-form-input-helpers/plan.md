# Form input helpers + History summary rules (S-16) Implementation Plan

## Overview

One change folder, six phases (Phase 6 was added on 2026-12-22, see its section). It (a) tidies the roadmap and makes this slice **S-16** inside milestone M-1,
(b) removes the History option "Include earlier history of active places" and writes "now" into the eight status
filter labels, (c) rewrites the History summary rules so a row or a `Total` exists only when there is something to
list, (d) syncs the PRD and `history-summaries.md` to the code, and (e) adds one shared vanilla `forms.js` with a
withdrawal/fee limit hint, auto-advance in the date/time parts and a double-submit guard on every POST form.

Inputs: `context/changes/form-input-helpers/frame.md` (authoritative for the problem and for most rules) plus six
decisions taken in this planning session (see "Decisions made while planning").

## Current State Analysis

- **History read model.** `ledger/history.py` `build_history` (lines 169–312) gives every shown goal a block, even
  with no place row (`Total: 0.00` only), puts a `Total` on any multi-place mode regardless of rows, and writes a
  Places `Total` even over zero rows (`place_total = None if single_place else sum(...)`). That is the "Total over
  nothing" the frame reproduced with `All retired`. The same function narrows active places to their latest period
  through `_current_period_starts` / `in_current_period` / `day_places` when `include_earlier_active_history` is off.
- **The option** lives in `ledger/forms.py` (field `:390`, `disabled` logic `:428`, `to_filter` `:476`),
  `history.html:47-49`, `kitchen_sink.html:46,230`, `history.js:9,83-88`, `HistoryFilter`, ~190 lines of
  `EarlierActiveHistoryTests` (`test_history.py:710-924`) and the form tests in `test_history_http.py` (`:73-176`).
- **Labels** are `PLACE_MODE_CHOICES` / `GOAL_MODE_CHOICES` in `ledger/forms.py:317-330`. The greyed id lists copy
  the label text in `history.js` and in `HistoryFilterForm.__init__`, so they follow a relabel automatically.
- **Money page.** `money.html` has two POST forms with inline `onsubmit` handlers (`:10`, `:45`), pinned by two
  tests (`test_home_movements.py:224`, `test_home_interest.py:238`). Both forms are unprefixed, so they both render
  `id_place` and `id_amount`: **duplicate ids on one page**. Balances are never stored; `goals_with_balances`,
  `places.goal_place_balances` and `places.places_with_totals` already derive them with `Sum('amount_minor')`.
- **Time widgets.** `DepositTimeWidget` (five `NumberInput`s, `max` 31/12/9999/23/59) and `DateOnlyWidget` (three)
  both render inside `<span class="date-parts">` (`templates/ledger/widgets/`). No script touches them.
- **Scripts.** AGENTS.md "UI" allows exactly one script, `history.js`, and says another needs a decision. The change
  note ("one shared forms.js") is that decision; AGENTS.md has to say so.
- **Roadmap.** No item has `Change ID: form-input-helpers`. S-12 is still `proposed` although S-11 delivered it, the
  Streams and Backlog Handoff text still call S-11 "the only item open".

## Desired End State

- The History filter has no fourth checkbox; an active place always shows its whole history. The eight status
  options read `All open now`, `All closed now`, `Select open now`, `Select closed now`, `All active now`,
  `All retired now`, `Select active now`, `Select retired now` (`All` unchanged; mode values unchanged).
- Day summaries follow these rules, on the page and in `history.json`:
  - **Goal block**: listed only if it has at least one place row (row rule unchanged: balance not zero, or a money
    change in that place that day). `Total` (bold) only when the block lists 2 or more rows, even if all are `0.00`.
  - **Places summary**: every place that passes the place filter and *exists* on day D is listed, whatever it holds:
    opened by the end of D, and active at the end of D or changed status on D (so a place retired on D is listed,
    a place retired before D is not). Value = sum of the shown goals' balances. `Total` only over 2 or more rows.
  - A summary with no rows is empty (`No goals to show.` / `No places to show.`; `[]` in the file).
  - Reproduction: `Show places: All retired` on a saver with no retired place gives days whose summaries are both
    empty, with no `Total`.
- Record money change shows `Available: 505.00 in <place>` for a withdrawal (the goal's balance in the place) and the
  place total for a fee, with `max` set to that amount; deposit and interest show no hint and no `max`. Every
  date/time part jumps to the next part once it holds its full number of digits. A second click on any POST form's
  button does nothing, and the button comes back when the browser restores the page.
- Roadmap: S-12 `done`, S-16 `form-input-helpers` in M-1, docs agree with the code.

Verified by `scripts/verify.sh` (`VERDICT: ALL GATES PASSED`) plus the manual browser checks in each phase.

### Decisions made while planning

| Question | Decision |
| --- | --- |
| Which rule decides a Places-summary row? | **Supersedes the frame.** Every filter-passing place that exists on D is listed, with no money condition. The frame's "amount not 0.00 or changed on D" rule applies to goal blocks only. |
| Which days does a place count on? | Today's existence rule: from its opening day, on its retiring day, not after (even under `All retired`). |
| S-16 and milestone M-1 | S-16 joins M-1; M-1's "every S-NN done" condition is therefore open until S-16 is done. |
| JS verification | Server-side assertions plus a manual browser checklist; no new JS tooling. |
| Limit of 0.00 | Always set `max` and show the hint, even at zero; the browser blocks the submit. |
| Auto-advance | Only when a part holds its full length (2 digits, 4 for the year). No early advance for `5`. |
| Paste splitting | **Not in this slice.** Parked in the roadmap (Phase 1). |
| Double-submit guard | Disable the button and ignore repeat submits; re-enable on `pageshow` (back/forward restore). No timer. |

### Key Discoveries

- Goal-block and place-row candidate tables are implied by the row rule for goals: a goal not yet created, or closed
  earlier, has a zero balance and no change (closing needs zero balance and takes no later entry), so dropping the
  `created_at` / `closed_at` checks changes no output (`history.py:278`). The place half is *not* implied once rows
  no longer depend on money, which is why the place existence rule (`_place_states`) stays.
- `_end_of_day_balances` and `_place_states` need no change; only the loop in `build_history` and the dataclass
  docstrings do. `views.history_day_context` and `includes/history_day.html` already omit a `Total` when
  `total_minor` is `None` and show the empty message when there are no rows, so the page needs no code change.
- Duplicate ids (`id_place`, `id_amount`) on `money.html` mean `forms.js` must scope by form and select by `name`.
- JS must not do money arithmetic: the server renders decimal strings (`format_minor`) and the script only copies
  them into the `max` attribute and the hint text.
- `ledger/tests/support.py` helpers (`next_minute`, `make_place`, `create_goal`, `time_fields`) are the way to build
  history fixtures (entries in one scope need a minute between them).

## What We're NOT Doing

- **Paste splitting** of "dd-mm-yyyy hh:mm" (parked in the roadmap, Phase 1) and early advance on a lone digit.
- **Backspace-to-previous-part**, input masks, a date picker, or any change to the server-side time fields.
- **Language switch**, the History **Help** button and **the download recording its filter** (all already parked).
- **Day inclusion**: goal actions stay independent of the place filter, so a day with only goal actions stays.
- **Any change to the money split, services, models or migrations.** No schema change, so no migration.
- **JS arithmetic or client-side enforcement as the only guard**: the server keeps refusing excess withdrawals and
  fees exactly as today; the page works without the script.
- **JS test tooling** (Playwright, Node tests) and any other new script file besides `forms.js`.
- Rewriting archived plans, the History page intro sentence, or reusing the number FR-020 (it is marked removed).

## Implementation Approach

Docs and bookkeeping first (cheap, and it creates the roadmap item that `/10x-implement` flips), then the History
code in two steps so each is reviewable: first delete the option (a pure removal that simplifies `build_history`),
then change the summary rules on the simplified function, writing the tests first. History docs are rewritten once
the code is final. The form helpers are independent and go last. Each phase ends with `scripts/verify.sh`.

Test strategy for the History phases: rewrite the existing summary tests around the new rules rather than adding
parallel ones; keep the fixtures from `ledger/tests/support.py`; pin the frame's reproduction as a regression test.

## Phase 1: Roadmap and change record

### Overview

Make the roadmap say what is true and register this slice as S-16 in M-1. Documentation only.

### Changes Required:

#### 1. Roadmap

**File**: `context/foundation/roadmap.md`

**Intent**: S-12 is delivered by S-11, so mark it done everywhere it is listed. Add this slice as S-16 and make it
part of milestone M-1. Remove statements that call S-11 "the only item open".

**Contract**:
- `## At a glance`: S-12 row `Status` `proposed` → `done`; new row `S-16 | form-input-helpers | <outcome> | S-11 |
  FR-019, FR-020 (removed), FR-021 | in-progress`. The next free ID is S-16; S-12 and S-14 are never reused.
- S-12 body (`### S-12`): `- **Status:** done`. New `### S-16: …` body after it with Outcome, `Change ID:
  form-input-helpers`, PRD refs, Prerequisites S-11, Parallel with `—`, Blockers `—`, Unknowns "resolved in
  planning", Risk (the frame's "visible consequences" list: goals with no money and places no longer listed by money
  drop out; tests rewritten), `Status: in-progress`.
- Streams table, row C: chain `S-07 → S-15 → S-11 → S-16`; rewrite the note so S-11 is delivered and S-16 is the open
  item (its goal-transaction-history sibling, edits History code and the money forms).
- `## Backlog Handoff`: fix the stale S-11 and S-12 notes ("merge and the VPS deploy are still open" is no longer
  true: PR #1 merged) and add an S-16 row (`form-input-helpers`, ready for `/10x-plan` = no, planned).
- Milestone M-1: no text change needed beyond `Done when` already reading "every F-NN and S-NN"; add one sentence
  recording that S-16 joined on 2026-12-22, so the condition is open until S-16 is done.
- `## Parked`: add "Paste splitting for date/time inputs" (why parked: declined for this slice on 2026-12-22; wanted
  behaviour: pasting `dd-mm-yyyy hh:mm` into any part fills every part; the planning notes asked for a lenient
  parser that splits on any non-digit run and takes exactly 5 numbers (3 for date-only)).
- Bump the frontmatter `updated:` date.

#### 2. Change identity

**File**: `context/changes/form-input-helpers/change.md`

**Intent**: The title and notes still describe only the JS helpers.

**Contract**: title `Form input helpers and History summary rules (S-16)`; notes list the five tracks (limit hint,
auto-advance, double-submit guard in `forms.js`; History summary rules; "now" labels; removal of the earlier-history
option; docs). Leave `status` to the plan-persistence step. Keep frontmatter keys unchanged.

### Success Criteria:

#### Automated Verification:

- S-16 appears in the At a glance table, Streams, the item body and the Handoff: `grep -c "form-input-helpers" context/foundation/roadmap.md` is at least 4
- No S-12 line is still `proposed`: `grep -n "S-12.*proposed" context/foundation/roadmap.md` prints nothing
- Gate still green: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- The roadmap reads consistently: S-12 `done`, S-16 `in-progress`, M-1 still open, no "only item open" for S-11
- `change.md` title and notes describe all five tracks

**Implementation Note**: After this phase and its automated checks pass, pause for manual confirmation before Phase 2.

---

## Phase 2: History filter: remove the earlier-history option, add "now" labels

### Overview

Delete "Include earlier history of active places" end to end (the whole history stays) and relabel the status
filters. No summary rule changes yet.

### Changes Required:

#### 1. Read model

**File**: `ledger/history.py`

**Intent**: With the option gone, an active place always shows every line and is counted on every day it exists.
Remove the period narrowing and update the docstrings that describe it.

**Contract**: drop `HistoryFilter.include_earlier_active_history`, `_current_period_starts`, the `in_current_period`
guards on money and place-action lines, the `period_start` map and the `day_places` cut (`day_places` becomes
`shown_places`), and the now-unused `Max` import. The module and `HistoryFilter` docstrings stop mentioning the
option. `_place_states` and `PlaceStatusEvent` stay (status events are still a "change").

#### 2. Filter form

**File**: `ledger/forms.py`

**Intent**: Remove the field and its disable/`to_filter` plumbing, and say "now" where the status is chosen.

**Contract**: delete the `include_earlier_active_history` field, its `disabled` line and its `to_filter` argument;
delete `ACTIVE_PLACE_MODES` if nothing else uses it; update the `HistoryFilterForm` docstring. Labels in
`PLACE_MODE_CHOICES` / `GOAL_MODE_CHOICES` become `All`, `All active now`, `All retired now`, `Select active now`,
`Select retired now` and `All`, `All open now`, `All closed now`, `Select open now`, `Select closed now`. Mode
*values* do not change, so saved URLs keep working, and an old `include_earlier_active_history=on` in a URL is
ignored (Django drops unknown GET keys).

#### 3. Template, script, styles, kitchen sink

**Files**: `ledger/templates/ledger/history.html`, `ledger/static/ledger/history.js`,
`ledger/static/ledger/components.css`, `ledger/templates/ledger/kitchen_sink.html`

**Intent**: Remove the checkbox, its greying-out code and its styling; keep the kitchen-sink samples in step with
the real page.

**Contract**: delete the `filter-extra` block in `history.html` (`:47-49`); remove `ACTIVE_PLACE_MODES` and the
`updateEarlier` wiring from `history.js` (`:9`, `:83-88`); remove the `.filter-grid .filter-extra` rule if nothing
else uses it; remove the two checkbox samples (`kitchen_sink.html:46`, `:230`) and update the sample option texts
(`:37`, `:38`, `:40`, `:180`) to the new labels. The page intro sentence ("Status filters use the status now.") stays.

#### 4. Tests

**Files**: `ledger/tests/test_history.py`, `ledger/tests/test_history_http.py`

**Intent**: Delete what pinned the option; keep a pin on the behaviour that remains.

**Contract**: delete `EarlierActiveHistoryTests` (`test_history.py` ~710–924) and the form tests that reference the
field (`test_history_http.py` ~73–176). Re-pin the surviving behaviour as small tests: under `All active` a place that
was retired and reactivated shows its lines from before the retirement; goal actions are unaffected; a place retired
now is still never shown as active. Update the label assertions (`test_history_http.py:86`, `:113-114`) to the new
texts and add one test that the eight "now" labels render with unchanged option values.

### Success Criteria:

#### Automated Verification:

- No trace of the option in code: `grep -rn "include_earlier" ledger` prints nothing
- History tests pass: `scripts/test.sh ledger.tests.test_history ledger.tests.test_history_http ledger.tests.test_kitchen_sink`
- Full gate: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- The History page has no fourth checkbox, and the eight options read `… now`; a greyed id list copies the `… now` label
- Under `All active now`, a place that was retired and reactivated shows its pre-retirement lines too
- `/ui/kitchen-sink/` (DEBUG on) shows the relabelled drop-downs and no leftover checkbox

**Implementation Note**: After this phase and its automated checks pass, pause for manual confirmation before Phase 3.

---

## Phase 3: History summary rules (tests first)

### Overview

Change `build_history` so rows and `Total` follow what is listed, per "Desired End State". Write the tests first and
watch them fail against the Phase 2 code.

### Changes Required:

#### 1. Tests first

**Files**: `ledger/tests/test_history.py`, `ledger/tests/test_history_http.py`

**Intent**: Express the new rules as tests before touching the function. Rewrite the existing summary tests rather than
stacking new ones beside them (about 68 assertions mention Total or summaries, e.g. `test_history.py` 387–534,
643–681, 814–844 in the old numbering).

**Contract** (names are indicative):
- Goal blocks: a goal with no place row is left out under every place mode (fresh goal; emptied on an earlier day;
  closed with nothing that day; money only in places the mode hides, e.g. `All retired`). A block with one place row
  has no `Total`, also under `All`. A block with two rows has a bold `Total`, even when both rows are `0.00`
  (deposit and withdraw everything in both places on one day). A goal closed on D with a change that day still shows.
- Places summary: every filter-passing place that exists on D is listed at its value, including `0.00`, with and
  without a goal filter (one goal selected lists places that goal never touched). A place opened on D lists at `0.00`;
  one opened later never appears; one retired on D lists at `0.00` and is gone from D+1; a reactivated empty place lists
  from its reactivation day. `Total` only over 2 or more rows; one listed place has no `Total` also under `All`.
- Empty summaries: no rows gives `[]` in the file and the two empty messages on the page. **Regression for the frame's
  report**: `All retired` (page and `history_json`) on a saver whose only place is active, with a day that has only goal
  actions, gives both summaries empty and no `Total`.
- File: update the structure and single-place export tests in `HistoryJsonTests` to the new outputs.

#### 2. Rules

**File**: `ledger/history.py`

**Intent**: Implement the rules with fewer special cases than today.

**Contract**:
- Goal block: for each shown goal, place lines over `shown_places` where the end-of-day balance is non-zero or the
  `(goal, place)` pair is in `day_changed`. No `created_at` / `closed_at` check. Skip the goal when it has no lines.
  `total = sum(lines)` only when `len(lines) >= 2`, else `None`. Remove `single_place` / `single_goal`.
- Places summary: for each shown place with a `_place_states` entry for D where `state.active or state.changed`, one
  row with the sum of the shown goals' balances. No single-goal cut. `place_total` only when 2 or more rows.
- Update the `GoalSummaryRow` / `PlaceSummary` docstrings ("`None` unless the block lists 2 or more rows") and the module
  docstring so they describe the new rules and no longer mention the option or the filter-mode Total.
- `views.history_day_context` and the day template need no change; the `if rows:` guard there becomes always true and may
  be dropped.

### Success Criteria:

#### Automated Verification:

- Tests written first fail on the Phase 2 code, then pass: `scripts/test.sh ledger.tests.test_history.GoalSummaryTests ledger.tests.test_history.PlaceSummaryTests ledger.tests.test_history.HistoryJsonTests ledger.tests.test_history_http`
- The old special cases are gone: `grep -n "single_place\|single_goal\|created_at >= end" ledger/history.py` prints nothing
- Full gate: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- On the local `test` saver with `All retired now`, the days that hold only goal actions show "No goals to show." and "No places to show." and no `Total`
- A goal holding money in two places under `All` shows a bold `Total`; with money in one place it shows no `Total`
- An empty active place now appears at `0.00` in the Places summary, and the Download file for the same filter matches the page

**Implementation Note**: After this phase and its automated checks pass, pause for manual confirmation before Phase 4.

---

## Phase 4: History docs sync

### Overview

Make the PRD and `history-summaries.md` say exactly what the code now does, and say it once.

### Changes Required:

#### 1. PRD

**File**: `context/foundation/prd.md`

**Intent**: FR-019 states the new goal-block and places rules and the "status now" rule; FR-020 is removed.

**Contract**: rewrite FR-019 per "Desired End State" (goal block needs a place row; `Total` only over 2 or more rows,
also when all are `0.00`; places by the existence rule; the status filters judge by the status *now* on every day shown,
with the closed-goal / retired-place consequence). Replace FR-020 by a one-line "Removed 2026-12-22 (S-16)" note; do
not reuse the number and keep FR-021 as is. Fix any other PRD sentence that names the option.

#### 2. Summary rules document

**File**: `context/foundation/history-summaries.md`

**Intent**: Simplify, as agreed in the frame (candidates 1–5).

**Contract**: one row rule for goal blocks; the candidate tables of §2 and the status table of §3 reduce to the existence
rule for places; §5 (earlier history) is deleted; the "status is the status now" rule is stated once in §4 for goals
and places with the bank-mismatch example (`All open` leaves out a goal closed now, so place A shows 202.00 where the bank
held 505.00); §6 scenario rows 3, 4, 10, 14, 15 and the §2 special-cases table follow the new rules; the JSON examples
drop the `goal 3 … {"Total": 0.00}` block; the dead link to `history.json` is removed.

#### 3. Roadmap and leftovers

**File**: `context/foundation/roadmap.md`

**Intent**: The S-11 body (around line 483) still describes the option.

**Contract**: reword that Unknowns bullet to say the option was removed in S-16. Archived plans stay unchanged.

### Success Criteria:

#### Automated Verification:

- No stale wording in foundation docs: `grep -rn "Include earlier history\|include_earlier\|earlier history of active" context/foundation` prints nothing
- The dead link is gone: `grep -n "(../../history.json)" context/foundation/history-summaries.md` prints nothing
- Full gate: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- Scenarios 1, 3 and 10 of `history-summaries.md` §5 (was §6 before the earlier-history section was deleted), tried on the local History page, match what it says
- PRD FR-019 reads as one consistent rule and FR-020 is marked removed

**Implementation Note**: After this phase and its automated checks pass, pause for manual confirmation before Phase 5.

---

## Phase 5: `forms.js` form helpers

### Overview

One new shared script, loaded on every page, with three independent helpers. The server stays authoritative and every
page works without the script.

### Changes Required:

#### 1. Limit data for the money page

**Files**: `ledger/places.py` (read helper), `ledger/views.py` (`money_context`), `ledger/templates/ledger/money.html`

**Intent**: Give the script the numbers it needs without letting it compute any.

**Contract**: a read helper returns, for the page's active goals and active places, decimal strings:
`{"goalPlace": {"<goal id>": {"<place id>": "505.00"}}, "place": {"<place id>": "757.50"}}` (balances derived with
`Sum('amount_minor')` via `goal_place_balances` / `places_with_totals`; a missing pair means `"0.00"`; amounts via
`format_minor`). `money_context` adds it; `money.html` emits it with `json_script` and puts a hint element
(`class="muted"`, hidden by default) in each Amount cell. Mark the two forms `data-limit-form="movements"` and
`"entry"`. The same page re-renders after a form error with the posted choices selected, so the script reads the
current selects on load, not defaults.

#### 2. The script

**File**: `ledger/static/ledger/forms.js` (new; plain DOM calls, no dependency, no inline style)

**Intent**: Three small behaviours in one IIFE, each a no-op where its markup is absent.

**Contract**:
- *Limit hint*. Inside each `data-limit-form`, select fields by `name` (never by id: `id_place` / `id_amount` are
  duplicated across the two forms). Movements form: action `withdrawal` → limit = `goalPlace[goal][place]`; entry form:
  type `fee` → limit = `place[place]`. When a limit applies, set `amount.max` to the string, show
  `Available: <limit> in <place name>` (fee: `Fee limit: <limit> (place total)`) and keep it up to date on every change
  of goal, place or action. Otherwise remove `max` and hide the hint. A limit of `"0.00"` is applied like any other
  (browser blocks the submit). No parsing or arithmetic on amounts.
- *Auto-advance*. For `input` events from typed characters (`event.inputType === 'insertText'`, so spinner and arrow-key
  stepping do not count) in `.date-parts input`, when the value is all digits and its length equals the length of the
  input's `max` attribute (31 → 2, 9999 → 4, 23 and 59 → 2), focus and select the next input of the same widget. The last
  part does nothing.
- *Double-submit guard*. One delegated `submit` listener for every `form` whose method is POST: if the form is already
  marked submitting, cancel the event; otherwise mark it and disable its submit buttons (after the event finishes, so a
  named submit button would still be sent). On `pageshow` with `persisted`, clear the mark and re-enable the buttons.
  GET forms (History filter, Places lookup) are untouched.

#### 3. Wiring and rules

**Files**: `ledger/templates/ledger/base.html`, `ledger/templates/ledger/money.html`, `AGENTS.md`

**Intent**: Load the script once for all pages, remove the inline handlers, record the decision.

**Contract**: `base.html` adds `<script src="{% static 'ledger/forms.js' %}" defer>`; `money.html` loses both inline
`onsubmit` attributes; the AGENTS.md "UI" paragraph names the two allowed scripts (`history.js` on History, `forms.js`
everywhere), what `forms.js` does, that amount limits arrive as server-rendered strings, and that another script still
needs a decision.

#### 4. Kitchen sink

**File**: `ledger/templates/ledger/kitchen_sink.html`

**Intent**: The UI rule says new states are reviewed there.

**Contract**: add the limit hint to the money-card Amount sample (default state) and keep the existing disabled-button
sample as the guarded-submit state; update `test_kitchen_sink.py` only if it pins what changes.

#### 5. Tests (server side only, per decision)

**Files**: `ledger/tests/test_home_movements.py`, `ledger/tests/test_home_interest.py`, `ledger/tests/test_places.py`
(and a login/home page test)

**Intent**: Pin what the server renders; behaviour is covered by the manual checklist.

**Contract**: invert the two inline-`onsubmit` assertions (`test_home_movements.py:224`, `test_home_interest.py:238`) to
assert the attribute is absent and `forms.js` is loaded; assert the embedded limits JSON on the money page has the right
decimal strings for the saver's active goals and places and nothing from another saver or from retired places and closed
goals; assert `forms.js` is loaded on a non-money page (login) and `history.js` only on History. Assert on text and
parsed JSON, not on exact tag markup.

### Success Criteria:

#### Automated Verification:

- Server-side pins pass: `scripts/test.sh ledger.tests.test_home_movements ledger.tests.test_home_interest ledger.tests.test_places ledger.tests.test_kitchen_sink ledger.tests.test_saver_auth`
- No inline submit handler is left: `grep -rn "onsubmit" ledger/templates` prints nothing
- Full gate: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- Withdraw: choosing goal and place shows `Available: …`, an amount above it is stopped by the browser, changing goal or place updates it, switching to Deposit clears it
- A goal with nothing in the chosen place shows `Available: 0.00` and Apply is stopped by the browser
- Fee shows the place total as its limit and Interest shows no hint
- Typing 2 digits (4 for the year) moves focus on in every time widget (money forms, add goal/place, close, retire, reactivate) and in the date parts of History and the Places lookup; arrow keys and spinners do not move focus; typing one digit does not
- Double-clicking Apply on a money form records one entry; after a validation error or the browser Back button the button works again
- With JavaScript disabled the money forms still submit and the server still refuses an excess withdrawal

**Implementation Note**: After this phase and all automated verification passes, pause for manual confirmation that the browser checks passed before archiving the change.

---

## Phase 6: Goals summary: placeholder row and goal separators

### Overview

Added on 2026-12-22, after Phase 4's manual check, at the user's request. It **supersedes** the Phase 3 / Desired End
State rule "a goal block is listed only if it has at least one place row" for one case, and changes how the page
separates goal blocks. Phases 1–4 stay as committed; this phase updates the code, tests and docs they produced.

### Decisions taken (2026-12-22)

| Question | Decision |
| --- | --- |
| Which goals get the placeholder? | Under `Show places: All` only, an open goal with no place row on D: created before the end of D and not closed by the end of D (a goal closed on D, or earlier, with no change that day stays left out). Covers a fresh goal (scenario 3) and a goal emptied on an earlier day. |
| What does it show? | One row: Place `—` (the page's `NOT_APPLICABLE`), Amount `0.00`. One row, so no `Total`. In the file `{"goal": [{"—": 0.00}]}`. |
| Day D with money movement | Unchanged: the places with a balance or a change that day, plus `Total` over 2 or more rows. |
| Other place modes | No placeholder under `All active now`, `All retired now` or any `Select …` mode, so the `All retired now` regression (both summaries empty) holds. |
| Goal separators | **OPEN QUESTION.** Numbering `1)`, `2)`, `3)` is ruled out (the file has no such numbers). Choose between (A) a darker, thicker rule above each goal's first row with fainter lines inside a block, and (B) one thin rule between goals with the lines inside a block removed. The user wants to see both before deciding. |

### Changes Required:

#### 1. Tests first

**Files**: `ledger/tests/test_history.py`, `ledger/tests/test_history_http.py`

**Intent**: Pin the placeholder and its limits before touching `build_history`.

**Contract**: under `All`, a fresh goal and a goal emptied on an earlier day list one `—` / `0.00` row with no `Total`
from D (creation) and D+1 (emptied) on; a goal not yet created on D and a goal closed before or on D with no change
do not; day D itself keeps the places with money or a change and a `Total` over 2 or more; no placeholder under
`All active now`, `All retired now` or any `Select …` mode; the `All retired now` regression still gives two empty
summaries; the file carries the `—` row. Rewrite the Phase 3 tests that pinned "goal left out" for these cases.

#### 2. Rules

**File**: `ledger/history.py`

**Intent**: Add the placeholder with the smallest special case.

**Contract**: bring back the existence check (`created_at` before the end of D, not closed by the end of D) for the
placeholder only; the row rule for real place rows does not change. The placeholder applies when the place mode is
`All` and the goal has no place row. Update the `GoalSummaryRow` and module docstrings.

#### 3. Goal separators (both variants, then pick one)

**Files**: `ledger/templates/ledger/includes/history_day.html`, `ledger/static/ledger/components.css`,
`ledger/templates/ledger/kitchen_sink.html`, `ledger/views.py` (`history_day_context`, only if a row marker is needed)

**Intent**: Let the user compare (A) and (B) on `/ui/kitchen-sink/` and choose, then keep one.

**Contract**: mark the first row of each goal block (the row whose goal name is set). Build (A) and (B) as two
modifier classes, show a sample of each in the kitchen sink with the same data (blocks with 1, 2 and no `Total`
rows), and use no `style=` attributes and no new colour outside `theme.css` tokens. After the user picks, delete the
other variant and its sample.

#### 4. Docs

**Files**: `context/foundation/prd.md` (FR-019), `context/foundation/history-summaries.md`

**Intent**: Say what the code now does.

**Contract**: FR-019 and sections 1, 2, 5 and 6 of `history-summaries.md` (goal block rule, special cases, scenarios 3
and 4, the JSON examples) describe the placeholder and its limits; the `Total` rule is unchanged.

### Success Criteria:

#### Automated Verification:

- Tests written first fail on the Phase 4 code, then pass: `scripts/test.sh ledger.tests.test_history ledger.tests.test_history_http ledger.tests.test_kitchen_sink`
- Full gate: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- On the local `test` saver with `Show places: All`, a goal with no money shows `—` / `0.00` and no `Total`, from its creation day and from the day after it was emptied, until it is closed
- Day D of an emptying shows the places with money taken, plus `Total` when there are 2 or more
- The two separator variants are compared on `/ui/kitchen-sink/` and one is chosen; the other is removed
- The page and the Download file agree

**Implementation Note**: After this phase and all automated verification passes, pause for manual confirmation.

---

## Addendum (impl review, 2026-12-22)

Changes made during manual checks that the phases above do not describe:

- **History filter grid order**: `history.html` and the two kitchen-sink filter samples now list goals before
  places, then the From / To date pairs, then the Goals / Places actions and Money change boxes (the `components.css`
  comment follows). No behaviour change; no test pins it.
- **Roadmap `## Parked`**: besides "Paste splitting for date/time inputs", the parked list gained "Permanent
  deletion of retired places", "Language switch", "Help button" and "History download records its filter", and
  "Self-service signup" moved below the "very unlikely" divider. All are parked, none is built here.
- **Review fixes**: `views.NOT_APPLICABLE` now aliases `history.NO_PLACE` (one dash constant); two tests that matched
  tag markup now parse the embedded JSON and read the form's choices.

## Testing Strategy

### Unit Tests:

- `build_history`: goal-block inclusion, `Total` over 2+ rows (including all-zero rows), place existence rule, empty
  summaries, one goal selected, the reproduction from the frame (`All retired`, goal-only day)
- `history_json`: same rules in the file, `[]` for empty summaries, no `Total` under 2 rows
- Money limits helper: decimal strings, active only, saver-scoped

### Integration Tests:

- History page and download for the reproduction filter; relabelled options keep their values
- Money page renders the limits JSON and loads `forms.js`; no inline `onsubmit`

### Manual Testing Steps:

1. Phase 3 and 4 checks on the local `test` saver with `All retired now`, `All`, and one goal selected.
2. Phase 5 browser checklist, on `scripts/launch_locally.sh` and `/ui/kitchen-sink/`.

## Performance Considerations

None material. The limits helper adds two grouped `Sum` queries per money-page render; History does less work per day
than today (no period lookup).

## Migration Notes

No model or schema change, so no migration and no data reset. Existing History URLs keep working (mode values
unchanged; the removed query key is ignored).

## References

- Frame: `context/changes/form-input-helpers/frame.md`
- Rules being rewritten: `context/foundation/history-summaries.md`, `context/foundation/prd.md` FR-019 / FR-020
- Earlier agreement: `context/archive/2026-12-14-goal-transaction-history/plan.md`
- Code: `ledger/history.py:169-312`, `ledger/forms.py:317-479`, `ledger/views.py:117-130, 506-550`,
  `ledger/templates/ledger/money.html`, `ledger/static/ledger/history.js`
- Test helpers: `ledger/tests/support.py`

## Progress

> Convention: `- [ ]` pending, `- [x]` done. Append ` — <commit sha>` when a step lands. Do not rename step titles. See `references/progress-format.md`.

### Phase 1: Roadmap and change record

#### Automated

- [x] 1.1 S-16 appears in the At a glance table, Streams, the item body and the Handoff: `grep -c "form-input-helpers" context/foundation/roadmap.md` is at least 4 — 012b704
- [x] 1.2 No S-12 line is still `proposed`: `grep -n "S-12.*proposed" context/foundation/roadmap.md` prints nothing — 012b704
- [x] 1.3 Gate still green: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED` — 012b704

#### Manual

- [x] 1.4 The roadmap reads consistently: S-12 `done`, S-16 `in-progress`, M-1 still open, no "only item open" for S-11 — 012b704
- [x] 1.5 `change.md` title and notes describe all five tracks — 012b704

### Phase 2: History filter: remove the earlier-history option, add "now" labels

#### Automated

- [x] 2.1 No trace of the option in code: `grep -rn "include_earlier" ledger` prints nothing — 129d4f7
- [x] 2.2 History tests pass: `scripts/test.sh ledger.tests.test_history ledger.tests.test_history_http ledger.tests.test_kitchen_sink` — 129d4f7
- [x] 2.3 Full gate: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED` — 129d4f7

#### Manual

- [x] 2.4 The History page has no fourth checkbox, and the eight options read `… now`; a greyed id list copies the `… now` label — 129d4f7
- [x] 2.5 Under `All active now`, a place that was retired and reactivated shows its pre-retirement lines too — 129d4f7
- [x] 2.6 `/ui/kitchen-sink/` (DEBUG on) shows the relabelled drop-downs and no leftover checkbox — 129d4f7

### Phase 3: History summary rules (tests first)

#### Automated

- [x] 3.1 Tests written first fail on the Phase 2 code, then pass: `scripts/test.sh ledger.tests.test_history.GoalSummaryTests ledger.tests.test_history.PlaceSummaryTests ledger.tests.test_history.HistoryJsonTests ledger.tests.test_history_http` — 5a18153
- [x] 3.2 The old special cases are gone: `grep -n "single_place\|single_goal\|created_at >= end" ledger/history.py` prints nothing — 5a18153
- [x] 3.3 Full gate: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED` — 5a18153

#### Manual

- [x] 3.4 On the local `test` saver with `All retired now`, the days that hold only goal actions show "No goals to show." and "No places to show." and no `Total` — 5a18153
- [x] 3.5 A goal holding money in two places under `All` shows a bold `Total`; with money in one place it shows no `Total` — 5a18153
- [x] 3.6 An empty active place now appears at `0.00` in the Places summary, and the Download file for the same filter matches the page — 5a18153

### Phase 4: History docs sync

#### Automated

- [x] 4.1 No stale wording in foundation docs: `grep -rn "Include earlier history\|include_earlier\|earlier history of active" context/foundation` prints nothing — 3c4663c
- [x] 4.2 The dead link is gone: `grep -n "(../../history.json)" context/foundation/history-summaries.md` prints nothing — 3c4663c
- [x] 4.3 Full gate: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED` — 3c4663c

#### Manual

- [x] 4.4 Scenarios 1, 3 and 10 of `history-summaries.md` §5, tried on the local History page, match what it says — 3c4663c
- [x] 4.5 PRD FR-019 reads as one consistent rule and FR-020 is marked removed — 3c4663c

### Phase 5: `forms.js` form helpers

#### Automated

- [x] 5.1 Server-side pins pass: `scripts/test.sh ledger.tests.test_home_movements ledger.tests.test_home_interest ledger.tests.test_places ledger.tests.test_kitchen_sink ledger.tests.test_saver_auth` — 21fc23f
- [x] 5.2 No inline submit handler is left: `grep -rn "onsubmit" ledger/templates` prints nothing — 21fc23f
- [x] 5.3 Full gate: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED` — 21fc23f

#### Manual

- [x] 5.4 Withdraw: choosing goal and place shows `Available: …`, an amount above it is stopped by the browser, changing goal or place updates it, switching to Deposit clears it — 21fc23f
- [x] 5.5 A goal with nothing in the chosen place shows `Available: 0.00` and Apply is stopped by the browser — 21fc23f
- [x] 5.6 Fee shows the place total as its limit and Interest shows no hint — 21fc23f
- [x] 5.7 Typing 2 digits (4 for the year) moves focus on in every time widget (money forms, add goal/place, close, retire, reactivate) and in the date parts of History and the Places lookup; arrow keys and spinners do not move focus; typing one digit does not — 21fc23f
- [x] 5.8 Double-clicking Apply on a money form records one entry; after a validation error or the browser Back button the button works again — 21fc23f
- [x] 5.9 With JavaScript disabled the money forms still submit and the server still refuses an excess withdrawal — 21fc23f

### Phase 6: Goals summary: placeholder row and goal separators

#### Automated

- [x] 6.1 Tests written first fail on the Phase 4 code, then pass: `scripts/test.sh ledger.tests.test_history ledger.tests.test_history_http ledger.tests.test_kitchen_sink` — 7dbc390
- [x] 6.2 Full gate: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED` — 7dbc390

#### Manual

- [x] 6.3 On the local `test` saver with `Show places: All`, a goal with no money shows `—` / `0.00` and no `Total`, from its creation day and from the day after it was emptied, until it is closed — 7dbc390
- [x] 6.4 Day D of an emptying shows the places with money taken, plus `Total` when there are 2 or more — 7dbc390
- [x] 6.5 The two separator variants are compared on `/ui/kitchen-sink/` and one is chosen; the other is removed — 7dbc390
- [x] 6.6 The page and the Download file agree — 7dbc390
