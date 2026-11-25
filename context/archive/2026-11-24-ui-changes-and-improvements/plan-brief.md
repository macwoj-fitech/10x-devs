# Refine saver UI and separate financial actions — Plan Brief

> Full plan: `context/changes/ui-changes-and-improvements/plan.md`
> Research: `context/changes/ui-changes-and-improvements/research.md`

## What & Why

The saver home mixes goal balances with three forms and account controls at the top, which is hard to read and makes the sign-out and password controls look out of place. This change makes the home a goals list with four clear actions and moves each kind of input onto its own page.

## Starting Point

Today `/` holds the username line, a sign-out button, a text "Change password" link, the goals table with per-row Delete links, the goal-creation form, and the interest/fee form. Sign-in and the delete confirmation do not use the Ocean Breeze component classes.

## Desired End State

The saver signs in to a goals list with balances and a total, and four bottom buttons: Create a goal, Record money change, Sign out, Change password. Creating a goal and recording money changes each happen on their own page, and the page stays on the form with a notice after a successful save. Delete is a button in each row: enabled for empty goals, disabled for funded goals. Sign-in and the auth pages use the shared Ocean Breeze components.

## Key Decisions Made

| Decision | Choice | Why (1 sentence) | Source |
| --- | --- | --- | --- |
| Money page label | "Record money change" | Names what the page does, not just the allocation | Plan |
| Home action set | Create a goal, Record money change, Sign out, Change password, bottom of page | Matches the requested four actions, with the account controls moved down | Research |
| Account actions on subpages | Home only; subpages get a "Back to goals" link | Keeps subpages focused and avoids duplicate sign-out forms | Plan |
| Money page with no goals | Redirect home with a short notice; home's money button disabled | One visible disabled state, and no empty page reachable from anywhere | Plan |
| Funded goal Delete | Disabled Delete button | Keeps row controls aligned and the zero-balance rule visible | Plan |
| Post-save behaviour | Stay on the page with a success notice (PRG) | Gives clearer confirmation and avoids resubmits on refresh | Plan |
| Ocean Breeze restyle scope | Sign-in, password change, password done and delete confirmation | Extends the component language to every saver-facing page the user touches | Plan |
| Domain rules and endpoints | Unchanged | The change is presentation and navigation only | Research |

## Scope

**In scope:** goal-creation page; money-change page; narrowed home; bottom action group; notices; Ocean Breeze classes on sign-in, password change, password done and delete confirmation; kitchen sink update; rewritten route-boundary tests.

**Out of scope:** domain rules and services; POST endpoints and their semantics; direct delete from the home row; new auth flows; mobile layout; JavaScript; token values; PRD and roadmap.

## Architecture / Approach

`HomeView` becomes read-only. A new goal-create view and a new money-change view each render one page. `/movements/` and `/entries/` keep their services and forms, and on success redirect back to `/money/` with a notice; on error they re-render `/money/`. Notices use the already-installed Django messages framework, styled with a token-based component class.

## Phases at a Glance

| Phase | What it delivers | Key risk |
| --- | --- | --- |
| 1. Route split | Goal-create and money-change pages; home narrowed; error and success paths | Error paths must render the right page |
| 2. Home dashboard | Goal rows, Delete button or disabled state, bottom action group, notices | Zero-goal disabled state must be obvious |
| 3. Ocean Breeze restyle | Sign-in, password, delete confirmation use the components | Login behaviour (hidden `next`, CSRF, generic error) must not change |
| 4. Kitchen sink and verification | Seven-state reference and rewritten tests | Tests bound to the old layout must be rewritten, not deleted |

**Prerequisites:** none beyond the current dev stack (`docker compose up -d`, `scripts/verify.sh`).
**Estimated effort:** about 2–3 sessions across 4 phases.

## Open Risks & Assumptions

- After a successful goal create, the creation form is re-rendered empty with a notice. Confirm during Phase 1 manual review.
- With no goals, the money POST endpoints redirect home with the same notice and change nothing. This is an assumption consistent with the GET behaviour.
- Rewriting home-layout tests may hide a regression if the assertions weaken; keep the balance, isolation, CSRF and validation cases intact.

## Success Criteria (Summary)

- A saver can create a goal and record every money change without leaving the flow the page implies.
- Home shows only goals, balances, the total and four actions; funded goals cannot be deleted from the row.
- Sign-in and the delete confirmation match the Ocean Breeze components, and `scripts/verify.sh` passes.
