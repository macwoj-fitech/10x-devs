<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Admin Creates a Saver Account (S-01)

- **Plan**: context/changes/admin-creates-saver-account/plan.md
- **Scope**: Full plan (4 of 4 phases)
- **Reviewed phases**: 1, 2, 3, 4
- **Date**: 2026-10-02
- **Verdict**: APPROVED
- **Findings**: 0 critical, 2 warnings, 7 observations

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| Plan Adherence | PASS |
| Scope Discipline | PASS |
| Safety & Quality | WARNING |
| Architecture | PASS |
| Pattern Consistency | PASS |
| Success Criteria | WARNING |

## Findings

### F1 — Promotion guard is narrower than the plan claims

- **Severity**: ⚠️ WARNING
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Safety & Quality
- **Location**: ledger/admin_identity.py:44-62; plan.md (Overview, Phase 2 Overview)
- **Detail**: The plan says the prohibition holds "from a shell, a data migration, or any later code path". The `pre_save` receiver is connected with `sender=get_user_model()`, so it covers `Model.save()` on the real `User` class only. Not covered: data migrations (they use a historical model class, so the `sender` match fails), `QuerySet.update()`, `bulk_update`, `bulk_create`, proxy models, raw SQL, and creating a new privileged row (`create_superuser`, `User.objects.create(is_staff=True)`) because the guard returns early for rows without a `pk`. Row creation was deliberately left out of scope in the plan ("Not changing the createsuperuser path"); the data-migration and "any later code path" wording is the overclaim. The real backstop for all of these is the boot-time `check_admin_in_sync` plus `sync_admin_account`'s single-admin reconciliation at `migrate`.
- **Fix**: Narrow the wording in plan.md (Overview and Phase 2) and in the `guard_admin_integrity` docstring to "any existing row saved through `User.save()`", and name the boot-time check as the backstop for the paths above.
  - Strength: Matches what the code and the tests actually prove; no behaviour change and no risk to the boot path.
  - Tradeoff: Leaves the bypass paths open; they are covered only by the boot check, which rejects the state rather than preventing it.
  - Confidence: HIGH — the receiver wiring in `ledger/apps.py` and the early return are directly readable.
  - Blind spot: Whether the owner wants a create-time rule instead; that would need `HasChangePermissionTests.setUp` and `HasDeletePermissionTests.setUp` (both call `create_superuser`) reworked.
- **Decision**: FIXED via narrowed wording in plan.md and docstring

### F2 — HTTP test 5 cannot prove the permission override works

- **Severity**: ⚠️ WARNING
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Success Criteria
- **Location**: ledger/tests/test_admin_http.py (`test_promoting_a_saver_through_the_change_form_is_forbidden`)
- **Detail**: With the override removed, the superuser passes the permission check, the form saves, and the phase 2 `pre_save` branch raises `PermissionDenied`, which the admin turns into a 403. So test 5 stays green either way. This was observed live: during break-check 4.6, tests 3 and 4 failed and test 5 stayed green. The override is pinned only by the unit tests and by tests 3 and 4 (password route). Nothing at the HTTP level pins "the change form is closed to a harmless edit".
- **Fix**: Add one HTTP test that POSTs a harmless edit (for example `first_name`) to a saver's change form, asserting 403 and the field unchanged. That path can only be closed by `has_change_permission`. Keep the promotion test for the combined behaviour.
  - Strength: Gives the override its own route-level proof; also fixes the plan's break-check 4.6 prediction (tests 3, 4 and the new test would go red).
  - Tradeoff: One more test; the change-form payload is long and must stay valid for the "override removed" case to fail meaningfully.
  - Confidence: HIGH — the mechanism was observed during the break-check.
  - Blind spot: None significant.
- **Decision**: FIXED via new HTTP test for harmless change-form edit

### F3 — Plan text is imprecise or out of date

- **Severity**: 👁 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: plan.md Phase 4 (decorator contract), Progress 4.6
- **Detail**: (a) The Phase 4 contract lists the decorator without `STORAGES`; the implementation adds a `STORAGES` override because `staticfiles/` is gitignored and CI never runs `collectstatic`. The agents judged it justified and benign. (b) Progress row 4.6 says removing the override fails tests 3, 4 and 5; only 3 and 4 fail. Progress titles must not be renamed.
- **Fix**: Add a short addendum under Phase 4 recording the `STORAGES` override and the corrected 4.6 outcome.
- **Decision**: PENDING

### F4 — Phase 2 commit carries unrelated files

- **Severity**: 👁 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Scope Discipline
- **Location**: commit 9ca57e5
- **Detail**: Besides the planned files, the commit contains `.github/` skills and manifest, `context/foundation/lessons.md`, `roadmap.md`, and `scripts/launch_locally.sh` and `launch_vps.sh`. This was your explicit "Stage all" choice at the phase 2 dirty-path prompt. `launch_locally.sh` looks unfinished: no `&&` between lines, a trailing space after a backslash, and a bare `&`.
- **Fix**: Fix or drop `scripts/launch_locally.sh` in a separate commit; nothing to change in S-01.
- **Decision**: PENDING

### F5 — "Disabled" error is shown with the password fields hidden

- **Severity**: 👁 OBSERVATION
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Safety & Quality
- **Location**: ledger/admin.py:19-27; ledger/tests/test_admin_identity.py (form tests)
- **Detail**: The stock add template hides the password fields while "Disabled" is selected, so the rejection error renders next to hidden fields. No account is created, so this is UX only, and it was the owner's decision to keep the field and reject in `clean()`. Separately, nothing pins the real guarantee that a saver cannot be created with no password at all (key absent and no `password1`/`password2`).
- **Fix**: Add one form test: no `usable_password` key and no passwords is invalid. Leave the UX as decided.
- **Decision**: PENDING

### F6 — Change protection rests on `list_editable` staying empty

- **Severity**: 👁 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Architecture
- **Location**: ledger/admin.py:32-35
- **Detail**: The only stock route that checks `has_change_permission(request)` with no object is the `list_editable` bulk save. It is unused today. If someone adds it, the object-scoped override would not stop saver edits there, and only the `pre_save` rule (promotion only) would still hold.
- **Fix**: None now; note it in `AGENTS.md` or a lessons entry if the team wants it surfaced.
- **Decision**: PENDING

### F7 — `HasChangePermissionTests` passes partly by accident

- **Severity**: 👁 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Pattern Consistency
- **Location**: ledger/tests/test_admin_identity.py (`HasChangePermissionTests.test_true_for_the_protected_admin`)
- **Detail**: `sync_admin_account` queryset-deletes every other privileged row, including the `requesting-superuser` created in `setUp`. The assertion still passes because `has_perm` short-circuits on the stale in-memory superuser object. `HasDeletePermissionTests` has the same shape, which is the pattern the new class copied as the plan asked.
- **Fix**: Create the requester after the sync call in the new class.
- **Decision**: PENDING

### F8 — Test constants imported across test modules

- **Severity**: 👁 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Pattern Consistency
- **Location**: ledger/tests/test_admin_http.py:5
- **Detail**: `STRONG_PASSWORD`, `TEST_PASSWORD` and `TEST_USERNAME` are imported from `test_admin_identity`. It works and does not double-collect tests, but it couples the two modules. The plan itself directed reuse of that constant.
- **Fix**: Move the constants to a small shared module such as `ledger/tests/constants.py` if a third test module needs them.
- **Decision**: PENDING

### F9 — Reserved-name check runs before username normalization

- **Severity**: 👁 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Safety & Quality
- **Location**: ledger/admin_identity.py:18-24 (pre-existing from F-02)
- **Detail**: `clean_username` runs before Django applies NFKC normalization, so a full-width variant of the admin name is only caught later by `validate_unique`. Pre-existing and outside S-01's plan; no way to end up protected, because the name is rejected either way.
- **Fix**: Normalize with `User.normalize_username` inside `validate_not_admin_username` if this ever matters.
- **Decision**: PENDING
