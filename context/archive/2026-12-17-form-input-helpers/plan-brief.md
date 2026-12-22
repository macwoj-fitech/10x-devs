# Form input helpers + History summary rules (S-16) — Plan Brief

> Full plan: `context/changes/form-input-helpers/plan.md`
> Frame brief: `context/changes/form-input-helpers/frame.md`

## What & Why

> The History summary rules decide `Total` by filter mode and list empty goal blocks. That produces a Total over
> nothing (`Total: 0.00` with zero rows). The rules should decide both by what is actually listed: a goal or place
> appears only with something to show, and `Total` appears only over 2+ rows. *(Frame, with one change below: places
> are listed by existence, not by money.)*

The same slice also carries the original form helpers (withdrawal/fee limit hint, date/time auto-advance,
double-submit guard), removes the "Include earlier history of active places" option, writes "now" into the status
filter labels, and clears up a stale roadmap.

## Starting Point

`build_history` gives every shown goal a block even with no place row, writes `Total` by filter mode, and writes a
Places `Total` over zero rows (reproduced with `All retired` on the local `test` saver). The earlier-history option
narrows active places through `include_earlier_active_history` in the form, template, script and read model. The money
page uses inline `onsubmit` handlers; no script touches the date/time parts. The roadmap still lists S-12 as proposed.

## Desired End State

Summaries list a goal only if it has a place row and a place whenever it passes the filter and exists that day; `Total`
(bold) appears only over 2+ rows, on the page and in `history.json`. The History filter has no fourth checkbox and says
"now" on its eight status options. The money page shows the available amount for a withdrawal (place total for a fee)
and sets `max`. Date/time parts advance on their own at full length and no POST form can be submitted twice. The
roadmap, PRD and `history-summaries.md` match the code.

## Key Decisions Made

| Decision | Choice | Why | Source |
| --- | --- | --- | --- |
| Goal block rule | Listed only with 1+ place row; `Total` only over 2+ rows (even if all `0.00`) | A Total over nothing is nonsense; one rule for every filter mode | Frame |
| Places summary row rule | Every filter-passing place that exists on D, whatever it holds | User chose listing by existence over the frame's "money or change" rule | Plan (supersedes Frame) |
| Which days a place counts on | Today's rule: from opening, on retiring day, not after | Keeps the change small; only the money condition goes | Plan |
| Candidate tables for goals | Dropped | Implied by the row rule (zero balance, no change) | Frame |
| Earlier-history option | Removed; whole history stays | Only mode-dependent time cut; `Date from` covers it | Frame |
| Status wording | "now" in the eight option labels; rule stated once in docs | The cost of the status-now rule is invisible today | Frame |
| Slice ID / milestone | S-16, joins M-1 | S-12 is never reused; M-1 stays open until S-16 is done | Frame / Plan |
| JS verification | Server assertions + manual checklist | No new tooling or build step | Plan |
| Zero limit | Always set `max`, show the hint | One rule at every balance; browser blocks the submit | Plan |
| Auto-advance | Only at full length | Simplest rule | Plan |
| Paste splitting | Not now; parked | User declined for this slice | Plan |
| Double-submit | Disable button, re-enable on `pageshow` | A duplicate deposit would be accepted by the server | Plan |

## Scope

**In scope:** summary rules in `history.py` and their tests; option removal; "now" labels; PRD FR-019/FR-020,
`history-summaries.md`, roadmap and `change.md`; `forms.js` with three helpers, limit data on the money page, AGENTS.md
script rule, kitchen-sink samples.

**Out of scope:** paste splitting, language switch, History Help button, download recording its filter, any change to
services, models or migrations, JS test tooling, backspace navigation between date parts.

## Architecture / Approach

History: delete the option first so `build_history` loses its period logic, then rewrite the goal and place loops
(tests first); the page and file already render from one `HistoryDay` structure, so they follow. Forms: the server
renders balances as decimal strings in a `json_script` block; `forms.js` copies them into `max` and a hint (no
arithmetic), advances focus from `max`'s digit count, and guards POST forms with one delegated `submit` listener.

## Phases at a Glance

| Phase | What it delivers | Key risk |
| --- | --- | --- |
| 1. Roadmap and change record | S-12 done, S-16 in M-1, `change.md` updated | Stale text left behind in Streams / Handoff |
| 2. History filter | Option removed, eight "now" labels | Tests that pin the option or labels are widespread |
| 3. History summary rules | New goal/place/Total rules, tests first | About 68 assertions to rewrite; places now list at `0.00` |
| 4. History docs sync | PRD FR-019/FR-020, `history-summaries.md`, roadmap line | Docs and code drifting again |
| 5. `forms.js` helpers | Limit hint, auto-advance, double-submit guard | Duplicate ids on the money page; untested JS (manual only) |

**Prerequisites:** none (S-11 is merged; no migration).
**Estimated effort:** ~3-4 sessions across 5 phases; Phase 3 and Phase 5 are the largest.

## Open Risks & Assumptions

- A place retired on day D disappears from the Places summary on D+1 even under `All retired now`, so later days can
  show an empty summary. Accepted; the alternative (list retired places forever) was declined.
- Places now list at `0.00` when empty, and with one goal selected every place appears. The frame had cut these.
- Auto-advance relies on `inputType === 'insertText'` to ignore spinner steps; verify in Chrome and Firefox.
- The limit hint is a snapshot from page load; the server still refuses an excess if another tab changed the balance.

## Success Criteria (Summary)

- `All retired now` no longer shows a `Total` over nothing, and no summary shows a `Total` over fewer than 2 rows.
- The money page shows the available amount and blocks an excess before submitting; a double click records one entry.
- `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED` and the docs describe the same rules as the code.
