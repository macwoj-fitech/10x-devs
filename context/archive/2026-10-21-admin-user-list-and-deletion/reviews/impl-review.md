<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Admin lists usernames and deletes a saver account

- **Plan**: context/changes/admin-user-list-and-deletion/plan.md
- **Scope**: Full plan
- **Reviewed phases**: 1, 2, 3
- **Date**: 2026-10-21
- **Verdict**: APPROVED
- **Findings**: [0 critical] [1 warning] [2 observations]

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| Plan Adherence | WARNING |
| Scope Discipline | PASS |
| Safety & Quality | PASS |
| Architecture | PASS |
| Pattern Consistency | PASS |
| Success Criteria | PASS |

## Findings

### F1 — S-09 status changed to in-progress in the Phase 3 commit

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: context/foundation/roadmap.md (S-09 table row and block `Status` line)
- **Detail**: Phase 3 of the plan states "The `Status` line is not changed in this phase; `/10x-implement` and `/10x-archive` own later status changes." Commit 7fed669 (Phase 3) flipped S-09 from `proposed` to `in-progress` in both the table row and the block. The change is consistent with the status-ownership convention, but it was made inside the Phase 3 commit and is not recorded as a deliberate exception.
- **Fix**: Keep `in-progress` and add a one-line note in plan.md that `/10x-implement` set it (or revert both cells to `proposed` if the contract should be followed strictly).
- **Decision**: ACCEPTED — user chose accept, do not fix. S-09 stays `in-progress`.

### F2 — Goal created between the lock and user delete would surface as a 500

- **Severity**: 👁️ OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Safety & Quality
- **Location**: ledger/accounts.py:7
- **Detail**: `delete_saver_account` locks existing goal rows with `select_for_update`, but a goal inserted concurrently after the lock would make `Goal.saver` (PROTECT, ledger/models.py:9) raise an unhandled `ProtectedError` at `user.delete()`. The atomic block rolls back, so no partial deletion occurs, but the admin would show a 500. Likelihood is low. Not verified whether `create_goal` takes a lock that would serialize with this path.
- **Fix**: Lock the saver row first (`User.objects.select_for_update().get(pk=user.pk)`) if `create_goal` takes the same lock; otherwise catch `ProtectedError` and show a message.
- **Decision**: ACCEPTED — user chose accept, do not fix. Low likelihood; the atomic block rolls back, so no partial deletion.

### F3 — apply_fee lock order differs from the new service (pre-existing)

- **Severity**: 👁️ OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Pattern Consistency
- **Location**: ledger/goals.py:172
- **Detail**: `apply_fee` locks goals without `order_by`, so it falls back to the model default `created_at, id`. `delete_saver_account`, `apply_movements` (goals.py:85-87) and `apply_interest` (goals.py:132-134) lock by pk. This predates the change and is already recorded as a follow-up in plan Progress 1.4, so it is not a regression.
- **Fix**: `apply_fee` now locks with `order_by('pk')` and sorts the locked goals by `(created_at, pk)` before the fee split, so lock order matches the other paths and the split still runs oldest first. Covered by `test_the_fee_remainder_goes_to_the_oldest_goal_even_when_it_has_the_higher_pk` in ledger/tests/test_fee.py.
- **Decision**: FIXED — applied via Fix. `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`.
