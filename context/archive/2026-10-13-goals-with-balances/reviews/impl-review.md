<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Saver creates a goal and sees balances and the total

- **Plan**: [context/changes/goals-with-balances/plan.md](context/changes/goals-with-balances/plan.md)
- **Scope**: Full plan
- **Reviewed phases**: 1, 2, 3, 4
- **Date**: 2026-10-13
- **Verdict**: NEEDS ATTENTION
- **Findings**: 0 critical, 3 warnings, 5 observations

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| Plan Adherence | WARNING |
| Scope Discipline | WARNING |
| Safety & Quality | PASS |
| Architecture | PASS |
| Pattern Consistency | PASS |
| Success Criteria | WARNING |

## Findings

### F1 — Admin `Group` unregister is not in the plan

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: [ledger/admin.py](ledger/admin.py#L49)
- **Detail**: Commit d853de6 adds `admin.site.unregister(Group)` plus an import. It is not in the plan's Phase 4 Changes Required, but the Phase 4 manual check 4.3 ("admin lists only User") needs it, because Django auto-registers `Group`. The change is justified and fits the two-role model, but the plan does not record it.
- **Fix**: Add a short addendum to Phase 4 of the plan listing `ledger/admin.py` and the reason.
- **Decision**: FIXED — addendum added to plan Phase 4.

### F2 — DB-level case-insensitive uniqueness is not tested

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Success Criteria
- **Location**: [ledger/tests/test_goal_models.py](ledger/tests/test_goal_models.py#L17-L20)
- **Detail**: The plan's critical detail requires the DB unique constraint and the form's `name__iexact` check to agree. Phase 2 tests `holiday` vs `Holiday` only through the form pre-check. The model test uses exact case only, so the race path (DB `IntegrityError` on case-variant names) is never exercised. The live table uses `utf8mb4_general_ci`, so the index is case-insensitive, but no test pins that.
- **Fix**: Add a test that creates `Holiday` via `create_goal`, then calls `create_goal(saver, 'holiday', 0)` inside `transaction.atomic()` and asserts `IntegrityError`.
- **Decision**: FIXED — test `test_a_case_variant_of_an_existing_name_is_rejected_by_the_database`.

### F3 — Unplanned `.github/` tooling bundled into the feature commit

- **Severity**: ⚠️ WARNING
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Scope Discipline
- **Location**: commit c39740d (`.github/` manifest, copilot-instructions, `10x-roadmap` skill, new `10x-test-plan` skill of about 980 lines)
- **Detail**: The feature commit also carries tooling changes that the plan never mentions. They are unrelated to the goals feature. The application code is clean, but the history mixes concerns and makes this change harder to review or revert.
- **Fix A ⭐ Recommended**: Keep the commits as they are and note the tooling sync in the plan as an unrelated addendum.
  - Strength: No history rewrite; the record stays accurate.
  - Tradeoff: The feature commit stays noisy.
  - Confidence: HIGH — the code is correct and the scope is well-bounded.
  - Blind spot: Not checked whether `goals-with-balances` has already been pushed.
- **Fix B**: Split the `.github/` changes into their own commit with an interactive rebase.
  - Strength: Clean history; the feature commit matches its plan.
  - Tradeoff: Rewrites feature-branch history, which is risky if the branch is shared.
  - Confidence: MEDIUM — depends on whether the branch has been pushed or is shared.
  - Blind spot: Not verified whether origin has this branch.
- **Decision**: SKIPPED — excluded by user.

### F4 — Any `IntegrityError` in the POST path is reported as a duplicate name

- **Severity**: 🔍 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Safety & Quality
- **Location**: [ledger/views.py](ledger/views.py#L47)
- **Detail**: The `except IntegrityError` around `create_goal` adds a duplicate-name form error for any integrity failure. The deposit CHECK cannot fire through this path today, so the risk is low. A future constraint could be misreported as a duplicate.
- **Fix**: Re-raise unless the error message names `unique_goal_name_per_saver`.
- **Decision**: FIXED — `views.py` re-raises unrelated `IntegrityError`s; test added.

### F5 — No test that a forged `saver` POST field is ignored

- **Severity**: 🔍 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Safety & Quality
- **Location**: [ledger/tests/test_home_goals.py](ledger/tests/test_home_goals.py)
- **Detail**: Ownership is correct by construction, because the view takes the saver from `request.user`. No test pins that behavior against a POST that includes `saver`.
- **Fix**: Add a test that posts `saver=<other.pk>` and asserts the new goal belongs to the logged-in saver.
- **Decision**: FIXED — test `test_a_saver_field_in_the_post_is_ignored`.

### F6 — Manual checks marked complete without repo evidence

- **Severity**: 🔍 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Success Criteria
- **Location**: N/A (plan Progress: Phase 3 manual 3.4–3.6, Phase 4 manual 4.3)
- **Detail**: These browser checks are ticked `[x]` with no evidence in the diff or change folder. Phase 1 manual 1.4 and 1.5 were re-verified during this review against the live MariaDB 10.5 tables (`utf8mb4_general_ci`, `unique_goal_name_per_saver (saver_id, name)`, `deposit_amount_positive` CHECK). Phase 4 manual 4.3 is partly covered by `test_goal_isolation` admin tests, but the admin page itself is not.
- **Fix**: Record a short evidence note for 3.4–3.6 and 4.3 in the change folder, or reopen those checkboxes.
- **Decision**: SKIPPED — excluded by user.

### F7 — Roadmap S-03 status lags the change

- **Severity**: 🔍 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: [context/foundation/roadmap.md](context/foundation/roadmap.md#L71)
- **Detail**: The roadmap row for S-03 still reads `in-progress`, but `change.md` is `implemented`.
- **Fix**: Update the S-03 status in the roadmap to match the change.
- **Decision**: NOT APPLIED — `in-progress` stays until the change is archived (roadmap convention: `done` on archive).

### F8 — Deferred data-safety items for S-09

- **Severity**: 🔍 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Safety & Quality
- **Location**: [ledger/admin_identity.py](ledger/admin_identity.py) (`sync_admin_account`) and the admin delete confirmation
- **Detail**: (a) After an admin-name rotation, an old privileged row that owns goals makes `sync_admin_account` `.delete()` raise `ProtectedError`. It fails loudly, not silently. (b) The built-in admin delete confirmation for a saver with goals shows only "Goal object (N)", with no names or amounts. The plan defers both to S-09.
- **Fix**: No change now. Record both items in the S-09 scope.
- **Decision**: FIXED — both items recorded in the S-09 roadmap unknowns. Detail corrected: the plan defers (a) to S-09; (b) is a consequence of PROTECT that S-09 should consider.
