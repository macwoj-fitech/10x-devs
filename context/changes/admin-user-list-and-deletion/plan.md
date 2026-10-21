# Admin lists usernames and deletes a saver account — Implementation Plan

## Overview

Admin can already list saver usernames (FR-004) and delete a saver who has no goals. Deleting a saver who has goals fails: `Goal.saver` and `Transaction.goal` are `on_delete=PROTECT`. FR-005 requires admin deletion to remove the account together with its goals and transactions. The written rules forbid that: AGENTS.md makes transactions append-only, and FR-007 and the shape-notes goal-deletion decision allow goal deletion only at zero balance.

The decision is to amend the rules so that **admin account deletion removes the saver with all goals and transactions, regardless of balance**. A saver's own goal deletion keeps the zero-balance rule. The change adds a service-layer deletion path for admin use, wires it into the admin, limits what the confirmation page reveals, and updates the rule documents.

## Current State Analysis

- `ledger/models.py:9` — `Goal.saver` is `on_delete=models.PROTECT`; `ledger/models.py:31` — `Transaction.goal` is `on_delete=models.PROTECT`. Deleting a saver with any goal is refused by the database layer.
- `ledger/admin.py:32` — `ProtectedUserAdmin` overrides change and delete permissions. `has_delete_permission` (`ledger/admin.py:41`) only blocks the protected admin row. Goal-less savers are deletable, and `ledger/tests/test_admin_http.py` covers that (`test_deleting_a_saver_succeeds`).
- `ledger/admin.py:48` — `User` is registered with `ProtectedUserAdmin`. Django 5.2.17's delete view calls `ModelAdmin.get_deleted_objects`, which lists protected related objects and blocks the POST while any exist (`django/contrib/admin/options.py`, `delete_view`).
- `ledger/goals.py:61` — `delete_goal` locks the goal with `select_for_update`, enforces the zero-balance rule, deletes that goal's transactions, then the goal. `apply_movements` (`:76`), `apply_interest` (`:127`) and `apply_fee` (`:167`) lock goals before writing transactions.
- `ledger/admin_identity.py:27` — `guard_admin_deletion` is a `pre_delete` receiver that blocks deleting the protected admin from any code path. `ledger/admin_identity.py:98` — `sync_admin_account` ends with `.delete()` at `:149` on other privileged rows. The admin row never owns goals, so that path is not affected by this change.
- AGENTS.md "Domain rules" (lines 35–38) makes transactions append-only, with the zero-balance-goal exception. PRD FR-005 (`context/foundation/prd.md:116`) and FR-007 (`:134`) and the shape-notes decision (`context/foundation/shape-notes.md:37-38`) say the same.

### Key Discoveries:

- The block is the database guard, not the admin permission layer. `ProtectedUserAdmin.has_delete_permission` does not refuse savers with goals (`ledger/admin.py:41`).
- Django's default delete confirmation lists related objects using their string form. `Goal` has no `__str__`, so the page would show `Goal object (<pk>)`. Adding `__str__` to `Goal` would leak names onto that page and must not be done.
- Admin-name rotation is out of scope. Per the decision recorded in this planning session, the privileged admin row never owns goals.

## Decisions (from planning interview)

- **Rule:** amend. Admin deletion of a saver removes goals and transactions regardless of balance. (Answer: "amend".)
- **Exception scope:** admin account deletion only. A saver's own goal deletion stays zero-balance only. (Answer: `admin_only`.)
- **Rotation:** unchanged. The admin row never owns goals. (Answer: not applicable.)
- **Confirmation page:** counts and goal primary keys only. No names, balances, or transaction details. (Answer: `counts_pk`.)
- **Semantics:** hard delete in one database transaction. (Answer: `hard`.)
- **Audit:** no new audit record. (Answer: `no_audit`.)

## Desired End State

- An admin can delete a saver with any goals and transactions in one action; the saver row, goals and transactions are removed together and the result is final.
- The confirmation page shows counts and goal primary keys only.
- The protected admin account remains undeletable through every admin path.
- A saver's own goal deletion still requires a zero balance.
- The written rules (AGENTS.md, PRD FR-005/FR-007, shape-notes) state the admin-only exception.

## What We're NOT Doing

- No change to `on_delete` on `Goal.saver` or `Transaction.goal`. The database guard stays as it is; the admin path uses an explicit service function.
- No soft delete, purge job, or undo window (decided: hard delete).
- No audit table or new log line (decided: no audit record).
- No change to saver self-service deletion, which stays out of scope (PRD, shape-notes).
- No change to a saver's own goal deletion rule (`ledger.goals.delete_goal` keeps the zero-balance check).
- No change to `sync_admin_account` rotation behaviour.
- No change to the username list (FR-004). The built-in changelist already lists usernames.
- No `__str__` on `Goal`.

## Implementation Approach

Add one service function that performs the whole deletion in a single transaction and is the only admin-side route to goal and transaction removal. The admin's single and bulk delete paths call that function. The confirmation builder is overridden so it reports counts and goal primary keys. The existing `pre_delete` guard still runs, because the service ends by calling `user.delete()`. The protected admin cannot be deleted through any path. The rule documents are then amended to match.

## Critical Implementation Details

- **Lock order.** The service must lock the saver's goals with `select_for_update` before deleting transactions, matching `apply_movements`, `apply_interest` and `apply_fee`. Reversing the order risks deadlocks with concurrent ledger writes.
- **Bulk path.** The changelist "delete selected" action calls `ModelAdmin.delete_queryset`, not `delete_model`. Both must route to the service.

## Phase 1: Saver deletion service

### Overview

Add the service that deletes a saver with all goals and transactions, with unit tests. No admin wiring yet.

### Changes Required:

#### 1. Saver deletion service

**File**: `ledger/accounts.py` (new)

**Intent**: Provide `delete_saver_account(user)` that deletes, in one transaction, the saver's transactions, goals, and then the user row. It locks the saver's goals first, following the same lock order as the ledger write functions in `ledger/goals.py`. It must not bypass the `pre_delete` guard on the protected admin: the function ends by calling `user.delete()`.

**Contract**: Signature `delete_saver_account(user: AbstractBaseUser) -> tuple[int, int]` returns the deleted goal count and transaction count. Raises whatever the protected-admin guard raises for the protected admin. Does not touch `ledger/goals.py:delete_goal`.

#### 2. Unit tests

**File**: `ledger/tests/test_accounts.py` (new)

**Intent**: Cover the service behaviour that the admin tests will not isolate.

**Contract**: Tests for: a saver with non-zero goals and transactions is fully removed; a saver with zero-balance goals is removed; a saver with no goals is removed; another saver's goals and transactions are untouched; the returned counts match what was deleted; the protected admin is still refused.

### Success Criteria:

#### Automated Verification:

- Service tests pass: `scripts/test.sh ledger.tests.test_accounts`
- Lint passes: `scripts/lint.sh`
- Type check passes: `scripts/typecheck.sh`

#### Manual Verification:

- Lock order in `delete_saver_account` matches `apply_movements`, `apply_interest` and `apply_fee` in `ledger/goals.py` (reviewer reads both).

## Phase 2: Admin deletion path

### Overview

Route the admin's single and bulk saver delete through the service, limit the confirmation page, and test the HTTP behaviour.

### Changes Required:

#### 1. Admin delete routing

**File**: `ledger/admin.py`

**Intent**: In `ProtectedUserAdmin`, override `delete_model` and `delete_queryset` so that deleting a saver calls `delete_saver_account`. The protected admin remains undeletable: `has_delete_permission` keeps its existing check, and the service still runs through `user.delete()` so the `pre_delete` guard applies.

**Contract**: `delete_model(request, obj)` and `delete_queryset(request, queryset)` call the service per user. No change to `has_change_permission`, `has_delete_permission`, or the registration at `ledger/admin.py:48`.

#### 2. Confirmation content

**File**: `ledger/admin.py`

**Intent**: Override `get_deleted_objects` so the confirmation lists, per saver, the number of goals and transactions that will be deleted plus the goal primary keys. No names, balances, or transaction details. Keep the permission check from the default implementation; replace the related-object listing and the protected list, so the POST is not blocked for savers with goals.

**Contract**: Returns the `ModelAdmin.get_deleted_objects` tuple shape: `(to_delete, model_count, perms_needed, protected)`, where `protected` is empty. Verify the exact tuple and call site in `django/contrib/admin/options.py` before writing.

#### 3. HTTP tests

**File**: `ledger/tests/test_admin_http.py`

**Intent**: Extend `AdminSaverRoutesTests` with the goal-bearing cases. Keep the existing goal-less delete test and the protected-admin tests as they are.

**Contract**: New tests in the same class. Use the `ledger` models directly for setup, with the existing `self.saver` fixture or a new fixture that creates goals and transactions.

### Success Criteria:

#### Automated Verification:

- Single delete of a saver with goals and transactions returns 302 and removes the saver, goals, and transactions: `scripts/test.sh ledger.tests.test_admin_http`
- Bulk "delete selected" action removes savers with goals and their transactions: `scripts/test.sh ledger.tests.test_admin_http`
- Confirmation page for a saver with goals shows goal counts and goal primary keys, and does not contain goal names or balances: `scripts/test.sh ledger.tests.test_admin_http`
- POST delete of the protected admin returns 403 and the admin row remains: `scripts/test.sh ledger.tests.test_admin_http`
- Existing goal-less delete and changelist tests still pass: `scripts/test.sh ledger.tests.test_admin_http`

#### Manual Verification:

- Run the app locally, log in as admin, open the delete page for a saver with goals, and confirm the page shows counts and goal IDs with no names or balances.
- Confirm the changelist still lists saver usernames (FR-004).

## Phase 3: Rule amendments and verification

### Overview

Bring the written rules into line with the decision, update the S-09 roadmap unknowns, and run the full gate.

### Changes Required:

#### 1. Amend the rules

**File**: `context/foundation/prd.md` (FR-005 at line 116, FR-007 at line 134, and any Business Logic or Non-Goal text that states append-only)

**Intent**: Record that admin account deletion removes a saver with goals and transactions regardless of balance. FR-007 stays as the saver's own rule.

**Contract**: FR-005 and FR-007 carry the admin-only exception. No change to FR-004 or the access-control model.

**File**: `AGENTS.md` (lines 35–38, "Domain rules")

**Intent**: Extend the append-only exception to admin account deletion, with the same scope as the decision (a saver's own goal deletion stays zero-balance).

**Contract**: The bullet names the admin account deletion exception and points at `ledger/accounts.py:delete_saver_account`.

**File**: `context/foundation/shape-notes.md` (goal deletion semantics, lines 37–38)

**Intent**: Add the admin exception to the decision and a revision note.

**Contract**: Decision text carries the admin-only exception; revision note records this change.

#### 2. Roadmap unknowns

**File**: `context/foundation/roadmap.md` (S-09 block, lines 317–333)

**Intent**: Record the three open unknowns as resolved: hard delete; rotation unchanged (the admin row owns no goals); pk-only confirmation page.

**Contract**: The S-09 `Unknowns` list is replaced with resolved notes. The `Status` line is not changed in this phase; `/10x-implement` and `/10x-archive` own later status changes.

### Success Criteria:

#### Automated Verification:

- No written rule still says transactions are append-only without the admin exception: `grep -n "append-only" AGENTS.md context/foundation/prd.md context/foundation/shape-notes.md`
- Full gate passes: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- Reader confirms the amended FR-005, FR-007, shape-notes and AGENTS.md wording matches the admin-only exception, and that the saver's own goal deletion is still zero-balance only.

## Testing Strategy

### Unit Tests:

- Service: non-zero goals and transactions removed; zero-balance goals removed; no goals removed; other savers untouched; counts returned; protected admin refused.

### Integration Tests:

- HTTP: single delete, bulk delete, confirmation content, protected-admin 403, existing goal-less delete and changelist.

### Manual Testing Steps:

1. Start the app with `.env` sourced, log in as the admin, open a saver with goals and transactions, and open the delete page. Confirm counts and goal IDs, with no names or balances.
2. Confirm the delete action removes the saver; confirm another saver's goals still show after login.
3. Confirm the protected admin row cannot be deleted from the admin.

## Performance Considerations

Deletion touches one saver's goals and transactions. Expected row counts are small, so one transaction with a row-level lock per goal is acceptable.

## Migration Notes

No schema migration. Existing savers and goals are unchanged. The only data-level behaviour change is that admin deletion of a saver now succeeds when goals exist.

## References

- Frame brief: `context/changes/admin-user-list-and-deletion/frame.md`
- Roadmap item: `context/foundation/roadmap.md` (S-09)
- PRD: `context/foundation/prd.md` (FR-004, FR-005, FR-007)
- Shape notes: `context/foundation/shape-notes.md` (goal deletion semantics)
- Ledger write lock order: `ledger/goals.py:76`, `:127`, `:167`
- Existing delete path: `ledger/goals.py:61`; admin: `ledger/admin.py:32`
- Precedent: `context/archive/2026-10-02-admin-creates-saver-account/plan.md`

## Open Risks & Assumptions

- The admin row never owns goals (confirmed in planning). If that ever changes, `sync_admin_account` still fails loudly with `ProtectedError`; this is accepted.
- The confirmation page discloses a saver's goal counts and goal primary keys to the admin. It does not disclose names, balances, or transactions. This is a deliberate, minimal disclosure.
- Hard deletion is irreversible. The amended rule accepts that the saver's balance history is lost.

## Progress

> Convention: `- [ ]` pending, `- [x]` done. Append ` — <commit sha>` when a step lands. Do not rename step titles. See `references/progress-format.md`.

### Phase 1: Saver deletion service

#### Automated

- [x] 1.1 Service tests pass: `scripts/test.sh ledger.tests.test_accounts` — f2f05ab
- [x] 1.2 Lint passes: `scripts/lint.sh` — f2f05ab
- [x] 1.3 Type check passes: `scripts/typecheck.sh` — f2f05ab

#### Manual

- [x] 1.4 Lock order in `delete_saver_account` matches `apply_movements` and `apply_interest` (pk order); `apply_fee` predates this change and locks by `created_at, id` — follow-up — f2f05ab

### Phase 2: Admin deletion path

#### Automated

- [x] 2.1 Single delete of a saver with goals and transactions returns 302 and removes all rows — 7426253
- [x] 2.2 Bulk "delete selected" removes savers with goals and their transactions — 7426253
- [x] 2.3 Confirmation page shows counts and goal primary keys, with no goal names or balances — 7426253
- [x] 2.4 POST delete of the protected admin returns 403 and the admin row remains — 7426253
- [x] 2.5 Existing goal-less delete and changelist tests still pass — 7426253

#### Manual

- [x] 2.6 Local confirmation page shows counts and goal IDs with no names or balances — 7426253
- [x] 2.7 Changelist still lists saver usernames — 7426253

### Phase 3: Rule amendments and verification

#### Automated

- [x] 3.1 No written rule states append-only without the admin exception — 7fed669
- [x] 3.2 `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED` — 7fed669

#### Manual

- [x] 3.3 Amended FR-005, FR-007, shape-notes and AGENTS.md wording matches the admin-only exception — 7fed669
