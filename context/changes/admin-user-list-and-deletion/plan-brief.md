# Admin lists usernames and deletes a saver account — Plan Brief

> Full plan: `context/changes/admin-user-list-and-deletion/plan.md`
> Frame brief: `context/changes/admin-user-list-and-deletion/frame.md`

## What & Why

Let the admin delete a saver account together with its goals and transactions, so an account
can be removed even after it has money in it. Today the database refuses the delete for any saver
who has goals, because `Goal.saver` and `Transaction.goal` are `PROTECT`. The written rules
(AGENTS.md, FR-007, shape-notes) also forbid removing non-zero goals, which conflicts with FR-005.
The rule conflict is the real blocker, so this plan changes the rule as well as the code.

## Starting Point

- Admin can already list saver usernames (FR-004 is met by the default user changelist).
- Admin can delete a saver who has no goals. `ProtectedUserAdmin` blocks only the protected admin row.
- Deleting a saver with goals fails with a `ProtectedError`, and the confirmation page lists goals
  only as `Goal object (<pk>)`.

## Desired End State

An admin deletes a saver from the admin (single or bulk) and the saver, all of its goals and all of
its transactions are removed in one step. The confirmation page shows counts and goal IDs only. The
protected admin stays undeletable. A saver's own goal deletion still requires a zero balance.

## Key Decisions Made

| Decision                    | Choice                                                   | Why (1 sentence)                                                              | Source |
| --------------------------- | -------------------------------------------------------- | ----------------------------------------------------------------------------- | ------ |
| Rule conflict               | Amend FR-005/FR-007, AGENTS.md, shape-notes              | FR-005 requires cascade deletion; the old rule blocks it                      | Frame / Plan |
| Scope of the exception      | Admin account deletion only                              | Saver self-service goal deletion keeps the zero-balance guard                 | Plan |
| Delete semantics           | Hard delete, one DB transaction                          | PRD has no export and no undo; soft delete adds state with no requirement     | Plan |
| Audit record                | None                                                     | Not required by PRD; avoids a new table                                       | Plan |
| Confirmation page content   | Counts and goal PKs only                                 | Admin must not see goal names, balances or transactions (privacy)             | Plan |
| Mechanism                   | Service function; `on_delete` on models unchanged        | Scopes the cascade to the admin path; leaves the database guard for all else  | Plan |
| Admin-name rotation         | Unchanged                                                | The privileged admin row never owns goals, so rotation never hits PROTECT     | Plan |

## Scope

**In scope:**
- Service `delete_saver_account` (new `ledger/accounts.py`), with tests.
- Admin single and bulk delete routed through the service; confirmation content limited to counts and PKs.
- HTTP tests for goal-bearing delete, confirmation content, and protected-admin refusal.
- Rule amendments: PRD FR-005/FR-007, AGENTS.md domain rules, shape-notes goal-deletion decision,
  roadmap S-09 unknowns.

**Out of scope:**
- Changing `on_delete` on `Goal.saver` or `Transaction.goal`.
- Soft delete, undo, purge, or audit logging.
- Saver self-service account deletion or password reset.
- Changes to `sync_admin_account` rotation.
- Changes to `ledger.goals.delete_goal` (saver's own zero-balance rule).

## Architecture / Approach

Admin delete calls a single service function that locks the saver's goals (same order as the ledger
write paths), deletes transactions, then goals, then the user, all in one transaction. The service
ends with `user.delete()`, so the existing `guard_admin_deletion` `pre_delete` receiver still blocks
the protected admin on every path. The admin's `get_deleted_objects` is overridden to report counts
and goal PKs with an empty protected list, so Django does not refuse the POST.

## Phases at a Glance

| Phase                              | What it delivers                                              | Key risk                                                        |
| ---------------------------------- | ------------------------------------------------------------- | --------------------------------------------------------------- |
| 1. Saver deletion service          | `delete_saver_account` with unit tests                        | Lock order must match ledger writes to avoid deadlocks          |
| 2. Admin deletion path             | Admin single/bulk delete, limited confirmation, HTTP tests    | Django delete-confirmation internals; the protected admin must still get 403 |
| 3. Rule amendments and verification | FR-005/FR-007, AGENTS.md, shape-notes, S-09 unknowns; full gate | Wording drift between PRD, AGENTS.md and shape-notes             |

**Prerequisites:** S-04 ledger models are in place (they are: `ledger/models.py`). Local MariaDB 10.5
via `docker compose up -d`; tests run on MariaDB, not SQLite.
**Estimated effort:** ~1–2 sessions across 3 phases.

## Open Risks & Assumptions

- The admin row never owns goals (confirmed in planning). If that ever changes, `sync_admin_account`
  still fails loudly with `ProtectedError`. This is accepted.
- The confirmation page reveals goal counts and goal PKs to the admin. Names, balances and
  transactions stay hidden. This is a deliberate, minimal disclosure.
- Hard delete is irreversible; a saver's balance history is lost on delete.
- Django delete-confirmation internals are read from source (Django 5.2.17), not yet exercised in a browser;
  Phase 2 manual checks cover that.

## Success Criteria (Summary)

- An admin can delete a saver with goals and transactions in one action, and all of those rows are gone.
- The confirmation page shows no goal names, balances or transaction details.
- The protected admin cannot be deleted, and a saver's own goal deletion still requires zero balance.
- `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`, and the written rules agree with the code.
