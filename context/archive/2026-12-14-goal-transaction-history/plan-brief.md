# Goal transaction history (S-11 + S-12, extended) — Plan Brief

> Full plan: `context/changes/goal-transaction-history/plan.md`
> Frame brief: `context/changes/goal-transaction-history/frame.md`

## What & Why

The ledger doesn't record its actions as one ordered sequence that can carry a message. Money changes,
goal actions and place actions live in three stores with no shared order and nowhere to put a message.
So neither the History page's tie rule nor messages on goal and place actions can be built on today's
model. This slice adds that record, builds a filtered History page and a JSON download on top of it,
and delivers the time-rule, lookup and home fixes requested alongside.

## Starting Point

`Transaction`, `PlaceStatusEvent` and the `Goal.created_at` / `closed_at` columns each keep their own
ids. Interest and fee rows are grouped by an `entry_id` UUID. `checked_entry_time` stops at the first
failing bound and doesn't know movement kinds. Data is still DISPOSABLE, so the single migration can
be regenerated.

## Desired End State

Every action writes one `Entry`, with its typed time, an optional message (up to 200 characters) and
an id that gives the recording order. A History page filters by place, goal, date range and action
category. It shows days newest first, with end-of-day Goals and Places summaries. Download saves the
same data as a `history.json`-shaped file. A deposit and a withdrawal can't share a minute in one
place, and every time error names the time that would be accepted.

## Key Decisions Made

| Decision | Choice | Why (1 sentence) | Source |
| --- | --- | --- | --- |
| Record of actions | `Entry` header table; `Transaction` and `PlaceStatusEvent` point to it | Most flexible: a new action kind adds a `kind` value, not columns on a shared table | Plan |
| Split entries in history | One line per receiving goal with its share and the entry's message | Matches the revised `history.json` and the per-goal rows | Frame |
| Filter interaction | Independent axes: goal actions ← goal filter, place actions ← place filter, money ← both | A goal opening is never hidden by a place filter | Plan |
| "All open / closed / active / retired" | Status now | Matches the R2 lists exactly | Plan |
| Goal `Total` | Sum of shown place lines; skipped when one place is selected | Summaries add up line by line | Plan |
| Place lines under a goal | Non-zero at end of day, or changed that day (shows `place A: 0.00` on the day it empties) | Matches `history.json` and keeps the day it emptied visible | Plan |
| Single place selected | Goals with nothing in that place are left out of the summary | User choice | Plan |
| Places summary | Mirrors the goal rules: sum of filtered goals' balances; single-goal omits empty places | Both summaries agree on every number | Plan |
| Days shown | Only days with at least one shown line | Readable output; open date ranges stay bounded | Plan |
| File order | Same as page (newest first, later id on top) | One ordering, one builder | Plan |
| Message | Optional, ≤200 characters, one per entry | Roadmap S-12 unknowns resolved | Plan |
| Live filters | One small static vanilla `history.js` that rebuilds the R2 list (never hides options); server re-validates | AGENTS.md forbids a JS dependency, not a script; rebuilding works in every engine | Frame / Plan |
| Browser support | Any mainstream desktop browser (PRD: latest two majors); only MDN "Baseline widely available" features; manual checks in Firefox | Works in Chrome, Edge, Firefox and Safari without a hand check in each | User |
| Download | GET form, Download button uses `formaction`; `Content-Disposition: attachment` | A real download with no script | Frame |
| Time errors | Report the latest (binding) bound with its time; future → current time or today | The first failing bound sent the saver to a time that is still refused | Frame |
| Scope vs PRD | Lift "summaries, reports, exports" non-goal; S-12 folds into this change | User decision | Frame |

## Scope

**In scope:**
- `Entry` journal and messages on all 7 time-stamping forms
- Mixed deposit/withdrawal same-minute rule and binding-time error messages
- Places lookup: one balance column, status drop-down, button layout; home "Record money change" availability
- History builder, page, filter script and JSON download; "History" button on home
- PRD, AGENTS.md, CLAUDE.md, migrations doc and roadmap updates; VPS data reset

**Out of scope:**
- Charts, CSV/PDF export, balance snapshots for quiet days
- Multi-select filters, status-as-of-range filtering
- Editing or deleting entries or messages; admin access to entries
- Playwright/E2E setup or automated cross-browser testing; any change to split arithmetic

## Architecture / Approach

Writers keep their lock order (saver → goals → place) and add one `Entry` per action after validation,
so `Entry.id` is the recording order across all kinds. `checked_entry_time` collects every bound of an
action, including close and status-change bounds passed in by the callers, and raises for the latest.
`ledger/history.py` turns a validated `HistoryFilter` into days → lines → summaries. The History page
and `history_json` both render from that single structure.

## Phases at a Glance

| Phase | What it delivers | Key risk |
| --- | --- | --- |
| 1. Entry journal + messages | `Entry` model, every writer records it, message box on 7 forms, regenerated migration | The migration must get a new name, or unwiped databases silently keep the old schema |
| 2. Time rules | Mixed-kind minute rule; errors name the accepted time | ≈43 existing message assertions to update |
| 3. Lookup and home tweaks | One balance column, status drop-down, button gating | Low; mechanical |
| 4. History builder + JSON | All agreed summary/filter rules, `history.json` serializer | Rule subtleties (Totals, omissions); exact two-decimal JSON numbers |
| 5. History page + download | Filter grid, script, day tables, attachment, home link | Live behaviour is verified by hand only |
| 6. Docs + data reset | PRD/AGENTS/CLAUDE/roadmap; VPS tables dropped before merge | The merge auto-deploys, so the wipe must come first |

**Prerequisites:** MariaDB 10.5 running locally (`docker compose up -d`); S-15 done (it is); operator access to the VPS DB for the reset.
**Estimated effort:** ~4–6 sessions across 6 phases (Phases 1, 2 and 4 are the heavy ones).

## Open Risks & Assumptions

- The VPS reset is manual and must happen before the merge to `main`. A missed wipe fails the deploy loudly, which is intended.
- Summaries assume small data (one pass per request). Revisit if a saver's history grows to many thousands of rows.
- JS behaviour has no automated test, because the project has no E2E stack. The server-side validation is the safety net.
- Manual checks run in Firefox only. Chrome, Edge and Safari are covered by the Baseline-widely-available rule and the no-script fallback, not by a check in each browser.
- Message length 200 was set during planning without a stated user preference.

## Success Criteria (Summary)

- A saver can open History, filter it, and get the same day-grouped data on the page and in a downloaded `history.json`-shaped file, with each action's message.
- Same-minute ties across kinds read back in recording order, and the summaries follow the agreed Total and omission rules.
- Time errors always name a time that will be accepted, and a deposit and a withdrawal no longer share a minute in one place.
