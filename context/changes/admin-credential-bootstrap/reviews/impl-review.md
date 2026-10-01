<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Admin Credential Bootstrap Implementation Plan

- **Plan**: context/changes/admin-credential-bootstrap/plan.md
- **Scope**: Full plan
- **Reviewed phases**: 1, 2, 3, 4
- **Date**: 2026-10-01
- **Verdict**: NEEDS ATTENTION (at the time — see status note below)
- **Findings**: 0 critical, 2 warnings, 3 observations

> **Status (2026-10-01)**: F1 and F2 were re-reasoned and fixed in `reviews/impl-review_v2.md`
> (its own F1/F2, plus a related F6). F5 was fixed in the same stretch (see v2's "Note on F5").
> F3 and F4 were never revisited and remain the live record for those two observations. A full
> re-review of the plan's current state, including three further live-incident fixes (F7, F8,
> F9) found after this file was written, lives in `reviews/impl-review_v3.md` (verdict: APPROVED).

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| Plan Adherence | PASS |
| Scope Discipline | WARNING |
| Safety & Quality | WARNING |
| Architecture | WARNING |
| Pattern Consistency | PASS |
| Success Criteria | PASS |

## Findings

### F1 — Protected admin account can be demoted or renamed through the admin "change" form

- **Severity**: ⚠️ WARNING
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Safety & Quality
- **Location**: ledger/admin.py:19-26
- **Detail**: `ProtectedUserAdmin` overrides `has_delete_permission` (and supplies a guarded `add_form`), but never overrides `has_change_permission` or `form` (the change form stays Django's default `UserChangeForm`). Any user with existing staff access who opens `/admin/auth/user/<admin-id>/change/` can uncheck "Staff status"/"Superuser status"/"Active", or rename the account away from `settings.ADMIN_USERNAME`. The account stays demoted/renamed until the next `migrate` re-runs `sync_admin_account` — and if renamed, the next sync *creates a second row* under the configured username rather than correcting the first, since nothing re-links the old row back to `is_protected_admin`. This is a plan gap rather than drift: the plan's contract text says only "the account cannot be deleted" and Phase 3's success criteria test deletion, not edit/demotion — but the practical effect of an unguarded change form is operationally equivalent to deletion (the admin is locked out) for anyone who reaches that page.
- **Fix A ⭐ Recommended**: Override `has_change_permission(request, obj)` to return `False` for the protected admin, mirroring the existing `has_delete_permission` pattern exactly.
  - Strength: Zero new concepts — same shape as the guard that already exists in this file. Fully closes the edit-based lockout path. Consistent with the change's own design principle that the environment is authoritative for this account (password already only rotates via `migrate`, never via the admin UI).
  - Tradeoff: No superuser can ever hand-edit the account's name/email/groups from the admin UI, even for benign reasons — any such change has to go through the env file + `migrate`.
  - Confidence: HIGH — directly precedented by `has_delete_permission` in the same class.
  - Blind spot: Haven't checked whether a planned future feature (S-01/S-09) expects to edit this row via the admin UI.
- **Fix B**: Add a `pre_save` receiver (symmetric to `guard_admin_deletion`) that re-asserts `is_staff`/`is_superuser`/`is_active`/username on the protected admin whenever it's about to be saved with a different value, self-healing instead of blocking the page.
  - Strength: Keeps the edit page usable for other fields while making privilege-stripping or renaming ineffective.
  - Tradeoff: More code than a permission check; a silently-reverted edit could confuse whoever made it.
  - Confidence: MEDIUM — straightforward with Django signals, but more surface area than Fix A.
  - Blind spot: Signal ordering relative to the form's own save flow isn't verified.
- **Decision**: SUPERSEDED — re-reasoned and fixed by the unified `pre_save` guard (`guard_admin_integrity`) in `reviews/impl-review_v2.md`'s F1, commit `4686361`.

### F2 — Reserved-username validator only wired to the admin add form, not the change form

- **Severity**: ⚠️ WARNING
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Safety & Quality
- **Location**: ledger/admin.py:11-16
- **Detail**: `validate_not_admin_username` runs from `ProtectedAdminUserCreationForm.clean_username` (the `add_form`), but `ProtectedUserAdmin.form` is left as Django's default `UserChangeForm`, which never calls it. Renaming an *existing* ordinary saver to the reserved admin username via the edit page isn't blocked at the application layer today — it currently only fails via a raw DB `IntegrityError` (ugly 500, not a clean field error) once a row with that username already exists, and could succeed silently in the narrow window before the protected admin row exists (e.g., right after `DJANGO_ADMIN_USERNAME` changes but before the next `migrate` runs). This sits alongside F1 — whichever fix is chosen there (a shared `pre_save` guard vs. a permission check) determines the natural place to close this gap too.
- **Fix**: Also override `clean_username` on the change form (or add the check to a shared `pre_save` signal on `get_user_model()`, following the same pattern as `guard_admin_deletion`) so every save path validates the reserved username, not just account creation.
  - Strength: Closes the gap with the same validator already written and tested; no new logic, just a second wiring point.
  - Tradeoff: Requires picking a form-level vs. signal-level mechanism, which should be decided together with F1 rather than independently.
  - Confidence: HIGH — the validator itself is already correct and tested; this is purely a wiring gap.
  - Blind spot: None significant.
- **Decision**: SUPERSEDED — re-reasoned (narrower threat model: not exploitable in steady state, only around a username rotation) and fixed by the same unified `pre_save` guard in `reviews/impl-review_v2.md`'s F2, commit `4686361`.

### F3 — Two benign file touches outside the plan's "Changes Required" list

- **Severity**: 👁️ OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Scope Discipline
- **Location**: .vscode/settings.json; context/changes/deployment/local-to-vps-deploy-instruction.md:52-56
- **Detail**: Phase 2's commit (76aec66) also added `.vscode/settings.json` (auto-approve rules for `scripts/check.sh`/`scripts/test.sh` in the chat agent's terminal) and corrected the local dev runbook's stale `createsuperuser` step, which the new `post_migrate` behavior makes actively wrong (it would create a second, unmanaged admin). Both are outside the plan's listed files but were called out explicitly in the commit body, are small, and don't touch runtime behavior.
- **Fix**: No action needed — both are accepted as sensible incidental fixes. Optionally note them in the plan as an addendum for future readers who diff the plan against the commit.
- **Decision**: ACCEPTED — no action taken; still the live record for this observation (not revisited in v2/v3).

### F4 — `pre_delete` guard disables Django's bulk "fast delete" for the whole `User` model

- **Severity**: 👁️ OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Safety & Quality
- **Location**: ledger/apps.py:17
- **Detail**: Connecting `pre_delete` for `get_user_model()` makes Django's deletion `Collector` disable the single-batch-`DELETE` fast path for the entire `User` model, so bulk-deleting many savers now issues one query per row instead of one batch statement. This is an accepted, essentially unavoidable trade-off for the deletion guarantee, and saver counts are expected to stay small per the PRD's scale.
- **Fix**: No action needed at current/expected scale; revisit only if saver counts grow large enough for bulk-delete latency to matter.
- **Decision**: ACCEPTED — no action taken; still the live record for this observation. Note: `reviews/impl-review_v2.md` later connected a second `pre_save` receiver on the same model (`guard_admin_integrity`), which carries the identical fast-delete-disabling trade-off noted there as "consistent with F4's existing caveat."

### F5 — Rotating `DJANGO_ADMIN_USERNAME` leaves the old row as an orphaned, still-privileged superuser

- **Severity**: 👁️ OBSERVATION
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Architecture
- **Location**: ledger/admin_identity.py:32-50
- **Detail**: If the configured admin username ever changes between deploys, `sync_admin_account` creates/adopts a row under the *new* username but never revokes `is_staff`/`is_superuser` on the *old* row — it simply stops being treated as "protected" (so it becomes deletable again, but isn't auto-demoted or flagged). The plan's adoption story only covers first-boot adoption of the one pre-existing `macwoj` row, not a later rename, so this is a documented scope gap rather than a bug today.
- **Fix**: Add a note to the deploy runbook that renaming the admin username requires manually demoting/deleting the old row, since the sync logic will not do it automatically.
  - Strength: Cheap, and prevents a real operational surprise the next time the username changes.
  - Tradeoff: Still manual; doesn't close the gap in code.
  - Confidence: MEDIUM — reasonable stopgap, though a future change could automate it (e.g., demote any other `is_superuser=True` row that doesn't match the configured username).
  - Blind spot: Haven't checked whether username rotation is actually an anticipated operation anywhere in the roadmap.
- **Decision**: FIXED — automated (not just documented) in `reviews/impl-review_v2.md`'s "Note on F5": `sync_admin_account` now auto-deletes stale privileged rows on rotation, commit `341e615`.
