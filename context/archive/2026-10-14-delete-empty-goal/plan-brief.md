# Saver deletes a goal whose balance is zero — Plan Brief

> Full plan: `context/changes/delete-empty-goal/plan.md`

## What & Why

A saver can delete a goal only when its balance is zero (PRD FR-007, roadmap S-08). Deleting
discards that goal's transaction history, which is the one sanctioned exception to the append-only
rule, so the zero-balance check is what bounds it.

## Starting Point

Goals can be created and given movements. `Transaction.goal` is PROTECT, so a goal with any history
cannot be deleted today. The home page has no delete action.

## Desired End State

A zero-balance goal shows a Delete link on the home page. It opens a confirmation page with the name
and the number of transactions that will be removed. Confirming removes the goal and its history
atomically, then returns the saver home. Non-zero, missing, and other savers' goals are refused on
the server.

## Key Decisions Made

| Decision | Choice | Why (1 sentence) | Source |
| --- | --- | --- | --- |
| Delete control placement | Delete link in each goal row | Acts on the goal the saver is looking at, with no extra page or dropdown | Plan |
| Non-zero goals in the table | No Delete link on non-zero rows | The saver never sees a delete that will fail | Plan |
| Confirmation | Dedicated confirmation page (GET) before POST | Works without JavaScript and can show how many transactions will be removed | Plan |
| After success | Redirect home, no message | The redirect shows the updated table, and no messages setup is needed | Plan |
| Delete mechanism | `delete_goal` deletes transactions then goal, under a saver-scoped row lock | Mirrors `apply_movements` locking, and satisfies the PROTECT FK | Plan |
| Refusal responses | Non-zero returns the explanation page with HTTP 200; missing or non-owned returns 404 | Matches `MovementsView` refusals; avoids leaking other savers' goal ids | Plan |

## Scope

**In scope:** `delete_goal` service, GET confirmation page, POST delete, Delete link on zero-balance
rows, tests for rules and atomicity, AGENTS.md exception wording.

**Out of scope:** Deleting goals with a balance, archiving or undo, success messages, JavaScript
confirm dialogs, admin-side deletion (S-09), editing or deleting individual transactions, schema
or migration changes.

## Architecture / Approach

Rule in the domain layer (`ledger/goals.py`): lock the saver's goal, re-read the balance, then either
refuse or delete transactions and the goal in one atomic block. `GoalDeleteView` reuses
`SaverRequiredMixin`, renders the confirmation page on GET, and calls the service on POST. The home
table adds a Delete link per zero-balance row, which is a plain link, so it does not nest a form
inside the movements form.

## Phases at a Glance

| Phase | What it delivers | Key risk |
| --- | --- | --- |
| 1. Deletion service and confirmation page | Guarded delete service, GET confirmation, POST delete, service and view tests | Lock order and PROTECT ordering; a mistake leaves orphaned or partially deleted data |
| 2. Home page Delete link and AGENTS.md update | Delete link on zero-balance rows, home tests, documented exception | A stale page must still hit the server-side refusal |

**Prerequisites:** S-03 (goal creation and movements) is done.
**Estimated effort:** Small. Two phases, one service function, one view, one template, one link column.
