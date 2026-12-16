# Frame Brief: Goal transaction history (S-11 + S-12, extended)

> Framing step before /10x-plan. This document captures what is *actually*
> at issue, separated from what was initially assumed.

## Reported Observation

The saver has no way to look back at what happened in the ledger: there is no history page, no
message saying why an entry was made, and no export. Alongside that, the Places deposit lookup shows
both "Date largest balance" and "Current balance" for today and filters with a row of buttons; time
errors do not say which time would be accepted; and "Record money change" stays clickable with no
active place. Full request (8 points) and the export example: `prompt.md`, `history.json` (repo root).

## Initial Framing (preserved)

- **User's stated cause or approach**: One slice that delivers S-11 (history) and S-12 (messages),
  extends messages to goal and place actions, and exports a nested JSON shaped like `history.json`.
  Points 4–8 ride along. Open worry: the nested structure may not be readable on the page, and a
  direct download may not be possible.
- **User's proposed direction**: Build the 8 points as listed. If the page can't show the nesting
  readably, show raw JSON (Firefox's viewer, Ctrl+S to save).
- **Pre-dispatch narrowing**: All 8 points are equally core, so this is one slice. Point 4 came from
  an observed symptom: "the lookup peak looked wrong". It refuses any mix of deposit and withdrawal
  in one place in one minute: goal 1 deposits into A at 10:00, then goal 2 withdrawing from A at
  10:00 is refused. Same-kind entries may share the minute.

## Dimension Map

1. **Data model**: actions live in three unrelated stores, with no message and no common order.
2. **Product scope**: the PRD forbids part of what is asked.
3. **Presentation and export**: the nested shape can't be shown on the page or downloaded. ← initial framing
4. **Interactivity**: the filters change live, but the pages carry almost no script.
5. **Time-rule writer (points 4, 7)**: the bound check can't express the new rule or name the binding bound.
6. **Lookup and home tweaks (points 5, 6, 8)**: hidden premises, if any.

## Hypothesis Investigation

Verdict means how strongly the evidence says the hard part of the request lies in that dimension.
It doesn't rate how much the requirement matters. WEAK means the requirement stays fully in scope
but needs no special design work.

| Hypothesis | Evidence | Verdict |
| --- | --- | --- |
| 1. No single ordered, message-carrying record of actions | Money changes are `Transaction` rows (`ledger/models.py:66-107`). Place actions are `PlaceStatusEvent` rows (`models.py:45-63`). Goal opening and closing are only two columns, `Goal.created_at` / `closed_at` (`models.py:15-17`), with no recording stamp and nowhere for a message. The three tables keep separate ID sequences, so "same minute → order by ID" can't compare a goal opening with a deposit. Those ties are legal: `create_goal` checks only "not in future" (`goals.py:120-123`), and an unrelated place can share any minute. Every writer locks the saver row first (`goals.py:55`), so a single recording order does exist; it just isn't stored in a form that works across kinds. | STRONG |
| 2. Scope crosses the PRD | Non-goal "No charts, summaries, reports or exports" (`prd.md:322`); FR-009 covers one goal's transactions only (`prd.md:146`); S-12 has no FR (`roadmap.md:500-506`). The user **lifts the non-goal deliberately**. | STRONG (decided, needs doc work) |
| 3. Nested data can't be shown and download isn't possible | Not supported. The nesting is date → time-ordered lines → two end-of-day summaries, which reads as a table grouped by day with two summary sub-tables per day, all plain HTML and CSS. An attachment download is an ordinary HTTP response header with no browser dependency. The first example put a whole place-level interest under a single goal. The user revised `history.json` on 2026-12-16: a split entry is now one line per goal (`goal 1 → place B → interest <share>`, `goal 2 → place B → interest <share>`), each with the same message. That fits the goal → place nesting and the existing per-goal `Transaction` rows that share an `entry_id`. | WEAK |
| 4. Live filter behaviour needs script | R1→R2 enabling, choices that depend on R1, and greying out Show/Download when no box is ticked all change while the user edits. The templates' only script is two inline `onsubmit` handlers (`money.html:10,49`); AGENTS.md forbids a JS *dependency* and build step, not small inline script. A convention decision for the plan, not a blocker. | WEAK |
| 5a. Point 4 fixes the lookup peak | `places_on_date` replays the day by `(occurred_at, id)` and takes the running max (`places.py:117-126`). Within one minute, deposits alone or withdrawals alone reach the same peak in any order; a mix depends on recording order. Interest/fee are already isolated by the strict whole-place bound (`goals.py:78-83`). The user's rule is exactly the minimal one. `checked_entry_time` receives only place → goal ids, not kinds (`goals.py:34-38`), so its inputs must grow. | STRONG (framing confirmed) |
| 5b. Point 7 needs the binding bound | `checked_entry_time` raises at the **first** failing bound (goal creation, then place reopen, then interest/fee, then own entry; `goals.py:60-94`). The bound that matters is the **latest** applicable one. Example: goal created 10:00, place reactivated 11:00, typed 09:00 → the message cites 10:00, the saver types 10:30 and is refused again. Other raise sites: `close_goal` (`goals.py:181-191`), `_require_after_last_event` (`places.py:23-30`), the lookup's future date (`forms.py:139-143`), and `_time_error_message` (`views.py:112-115`). None carries the time it compared against. | STRONG |
| 6. Points 5, 6, 8 hide a premise | Point 5: the template shows both columns when `is_today` (`places_lookup.html:39-49`). Point 6: the status switch is links outside the form with a hidden `status` (`:11,25-29`). Point 8: the button greys out only with no goals (`home.html:39-43`); with no active place, `MoneyChangeView` redirects with a notice (`views.py:214-216`). All mechanical. | NONE |

## Narrowing Signals

- Point 4 has a real symptom (the lookup peak), and the requested rule is precisely the one that
  removes the dependence on recording order. The framing held.
- An interest or fee is typed once for a place and split across goals. History and export show it as
  **one line per receiving goal with that goal's calculated share**, repeating the entry's single
  message (`history.json` revised 2026-12-16). With a goal filter, only that goal's share line
  appears. The rows of one entry share the minute, so the "later ID is upper" rule orders them.
- Filters pick **exactly one** place or goal; "many" means one of the "All …" options. No multi-select.
- Day summaries list **only the filtered** goals and places (goal 1 → its balance in place A only).
- The PRD non-goal on summaries and exports is **lifted on purpose**. PRD, AGENTS.md and roadmap
  wording must follow (S-12 folds into this change, and the history covers goal and place actions).

## Cross-System Convention

Every prior slice put the time rules in `checked_entry_time` and read history as
`(occurred_at, id)`, which only works inside a single table. Ledgers that show mixed actions
on one timeline normally record them in one append-only journal (or share one ordering key), and
attach notes to the *entry*, not to each derived row. This project already does that for interest
and fee (`entry_id`). Nothing in `context/archive/` decided anything about export or messages.

## Reframed (or Confirmed) Problem Statement

> **The actual problem to plan around is**: the ledger doesn't record its actions as one ordered,
> annotatable sequence. Money changes, goal actions and place actions live in three stores with no
> shared order and no place for a message, so neither the History page's tie rule nor messages on
> goal and place actions can be met on today's model.

Presentation is not the hard part. The page can show the same information as a day-grouped table,
and the file can be a real download, so the raw-JSON fallback isn't needed. The revised
`history.json` shape works: split entries appear once per receiving goal with that goal's share.
The point 4 framing held as stated. Point 7 is more than wording: the
check must find the binding (latest) bound, not the first one that fails. Points 5, 6 and 8 are
mechanical. DATA STATUS is still DISPOSABLE, so a schema reset is allowed
(`context/foundation/migrations-and-data.md`).

## Confidence

**HIGH.** Every claim above has a file:line reference, the user's answers settled the four open
positions, and the one framing the user doubted (presentation) is not where the difficulty lies.

## What Changes for /10x-plan

Start from the record of actions: one ordered, message-carrying history across money, goal and
place actions, with a single message per interest or fee entry. Build the History page, the filters
and the export on top of it, with split entries shown per goal as in `history.json`. Change the time check
to know entry kinds (point 4) and to report the binding bound (point 7). Points 5, 6 and 8 are
independent phases. The docs (PRD non-goal, FR-009 and new FRs, the AGENTS.md time rule, and the
roadmap S-11/S-12 merge) are part of the slice.

## References

- Source files: `ledger/models.py:15-17,45-107`, `ledger/goals.py:34-94,120-123,168-196`,
  `ledger/places.py:23-30,95-136`, `ledger/forms.py:139-143`, `ledger/views.py:112-115,206-216`,
  `ledger/templates/ledger/places_lookup.html`, `ledger/templates/ledger/home.html:39-43`,
  `ledger/templates/ledger/money.html:10,49`
- Docs: `context/foundation/prd.md:146,315-322`, `context/foundation/roadmap.md:464-507`
- Inputs: `prompt.md`, `history.json` (repo root, untracked)
- Investigation tasks: none spawned. Each dimension was read directly; the surface was small enough.
