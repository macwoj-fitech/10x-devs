<!-- IMPL-REVIEW-REPORT-V2 -->
# Implementation Review v2: Admin Credential Bootstrap Implementation Plan

- **Plan**: context/changes/admin-credential-bootstrap/plan.md
- **Supersedes**: context/changes/admin-credential-bootstrap/reviews/impl-review.md — **only for F1 and F2**, re-reasoned after the post-migrate signal GC fix (`a222be8`) and the auto-delete-stale-privileged-row fix (`341e615`) landed. F3/F4/F5 from v1 are unaffected by this file; see v1 for those (F5 is now **Fixed**, see note at the end).
- **Scope**: F1, F2, and one new finding (F6) surfaced while re-discussing F2's actual trigger conditions.
- **Date**: 2026-10-01

## Context carried over from v1 discussion

- F1 and F2 were originally written as two separate gaps (change-form permission check vs. change-form username validation). Re-examining them together shows they're the **same underlying gap**: the Django admin's auto-generated `UserChangeForm` has no awareness of the protected-admin concept at all, unlike the add form (`ProtectedAdminUserCreationForm`) and the delete path (`guard_admin_deletion` via `pre_delete`).
- F2's threat model was corrected during review discussion: Django's `username` field is `unique=True` and case-sensitive, so **in steady state** (admin row already exists under `ADMIN_USERNAME`), renaming any other row to that exact string already fails with a plain uniqueness error — no new protection needed there. The real gap is narrower: the window after `DJANGO_ADMIN_USERNAME` is rotated but before the next `migrate`, when no row yet holds the new name, so nothing blocks a differently-privileged row from being renamed into it ahead of `sync_admin_account`.
- F6 (new) is a related edge case found while tracing F2: the reserved-username check is case-insensitive (`is_protected_admin`, `validate_not_admin_username` both use `.lower()`), but the DB's uniqueness constraint on `username` is case-sensitive. A row named e.g. `Admin` can coexist with a row named `admin` at the DB level, which `sync_admin_account`'s `get_or_create(username__iexact=...)` can't disambiguate (`MultipleObjectsReturned` on the next `migrate`).

## Findings

### F1 — Protected admin account can be demoted or renamed through the admin "change" form

- **Severity**: ⚠️ WARNING (unchanged)
- **Impact**: 🔎 MEDIUM (lowered from v1 — see below)
- **Dimension**: Safety & Quality
- **Location**: ledger/admin.py:19-26
- **What changed since v1**: the "creates a permanent orphaned duplicate" half of this finding is gone. If the admin is renamed away via the change form, the next `migrate` now creates a fresh row under `ADMIN_USERNAME` *and* the `341e615` auto-delete step removes the renamed-away row (it's still `is_staff`/`is_superuser` with a different `pk`). What remains is the lockout window itself: the account is demoted/unusable from the moment of the edit until the next `migrate` actually runs.
- **Decision**: PENDING → recommend **Fix (unified with F2 and F6 below)**.

### F2 — Reserved-username validator only wired to the admin add form, not the change form

- **Severity**: ⚠️ WARNING (unchanged)
- **Impact**: 🔎 MEDIUM (corrected framing — see below)
- **Dimension**: Safety & Quality
- **Location**: ledger/admin.py:11-16
- **Corrected detail**: this is **not** exploitable in steady state — the DB's plain `unique=True` on `username` already blocks a rename into an existing admin's exact name with a (clean-enough) form error. It's only exploitable in the narrow window around a `DJANGO_ADMIN_USERNAME` rotation, where the old row is still live under the old name and nothing yet occupies the new name. The actor is realistically **the admin themself**, operating the one privileged Django-admin UI account that exists under the two-role model (not a saver — savers have no self-service UI of any kind today; see [money_allocation/views.py](../../../../money_allocation/views.py), [ledger/models.py](../../../../ledger/models.py)).
- **Decision**: PENDING → recommend **Fix (unified with F1 and F6 below)**.

### F6 — Case-insensitive reserved-username check vs. case-sensitive DB uniqueness (new)

- **Severity**: 👁️ OBSERVATION
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Safety & Quality
- **Location**: ledger/admin_identity.py (`is_protected_admin`, `validate_not_admin_username`)
- **Detail**: Both helpers compare usernames with `.lower()`, but Django's `username` uniqueness is case-sensitive. A row named `Admin` can exist alongside a row named `admin` at the DB level without ever tripping a uniqueness error. `sync_admin_account`'s `get_or_create(username__iexact=username, ...)` would then raise `MultipleObjectsReturned` on the very next `migrate` if both rows exist — turning a cosmetic case mismatch into a deploy-time crash.
- **Decision**: PENDING → recommend **Fix (unified below)**.

## Unified fix — one `pre_save` guard, no admin.py changes required

All three findings share one root cause (the change form path has none of the protections the add/delete paths already have) and one fix closes all three with the **smallest possible diff**: mirror the existing `pre_delete` → `guard_admin_deletion` pattern with a `pre_save` receiver on the same signal-wiring site in `ledger/apps.py`. No new form classes, no `admin.py` changes, no second code path to keep in sync with the add form.

### Why this is the minimal option

- Reuses `is_protected_admin` as-is — no new comparison logic.
- Reuses the `PermissionDenied` pattern already established by `guard_admin_deletion`, which Django's exception-handling middleware converts to a clean 403 automatically (the same reason F2's "raw 500 via IntegrityError" complaint doesn't apply to this path).
- One function, one `.connect()` line. Covers the admin UI, the Django shell, and any future API/management command that calls `.save()` — F1's `has_change_permission` override and a separate change-form `clean_username` override would each only cover the admin UI, and would need to be kept in sync with each other.
- Naturally closes F6 too: blocking any *existing* row from being saved under the reserved name (case-insensitively) means two differently-cased rows holding it can never coexist via a normal save path.

### Proposed change — `ledger/admin_identity.py`

```python
def guard_admin_integrity(sender, instance, **kwargs):
    """`pre_save` receiver: stop the protected admin from being demoted/renamed away,
    and stop any other row from being renamed into the reserved admin username."""
    if not instance.pk:
        return  # new rows: the add form's validator already blocks the reserved name

    try:
        old = sender.objects.using(instance._state.db).get(pk=instance.pk)
    except sender.DoesNotExist:
        return

    was_protected = is_protected_admin(old)
    becomes_reserved_name = is_protected_admin(instance)

    if was_protected and not becomes_reserved_name:
        raise PermissionDenied('The configured admin account cannot be renamed.')
    if was_protected and not (instance.is_staff and instance.is_superuser and instance.is_active):
        raise PermissionDenied('The configured admin account cannot be demoted.')
    if not was_protected and becomes_reserved_name:
        raise PermissionDenied('This username is reserved for the configured admin account.')
```

### Proposed change — `ledger/apps.py`

```python
from .admin_identity import guard_admin_deletion, guard_admin_integrity, sync_admin_account
...
pre_delete.connect(guard_admin_deletion, sender=get_user_model())
pre_save.connect(guard_admin_integrity, sender=get_user_model())
```

(plus importing `pre_save` alongside the existing `pre_delete, post_migrate` import)

### Known limitation (consistent with F4's existing caveat)

`pre_save` doesn't fire for `QuerySet.update()` or `bulk_create()`/`bulk_update()` — same bypass already accepted for `pre_delete` in F4. Not a regression; noted for completeness, not a blocker for this fix.

### Suggested tests (names only, following the existing deliberate-break convention in `ledger/tests/test_admin_identity.py`)

- `test_demoting_the_protected_admin_via_save_is_blocked`
- `test_renaming_the_protected_admin_via_save_is_blocked`
- `test_renaming_another_user_into_the_reserved_username_is_blocked`
- `test_ordinary_saver_edits_are_unaffected`

## Note on F5 (from v1)

F5 ("rotating `DJANGO_ADMIN_USERNAME` leaves the old row as an orphaned, still-privileged superuser") is **already Fixed** as of commit `341e615` (auto-delete of stale privileged rows in `sync_admin_account`), independent of this file's F1/F2/F6 fix. v1's `impl-review.md` Decision field for F5 still reads PENDING and should be updated to Fixed when this file is reconciled back.
