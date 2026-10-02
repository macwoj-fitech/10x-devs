# Admin Creates a Saver Account (S-01) — Implementation Plan

## Overview

F-02 already delivered FR-001 by reusing Django's `UserAdmin`, so there is no creation form
to build. This plan narrows that reused surface to the PRD's two-role boundary — making the
owner's two rulings (*once handed over, the admin cannot get back into a saver's account*;
*a saver may never be promoted to staff/superuser*) enforced rather than assumed — and pins
the whole surface, including the already-working creation path, with regression tests.

## Current State Analysis

`ledger/admin.py` registers `ProtectedUserAdmin(DjangoUserAdmin)`, which overrides exactly two
things: `add_form` (to reserve the admin username) and `has_delete_permission` (to protect the
admin row). Everything else is stock Django 5.2.17. That leaves three powers the PRD forbids:

- **The admin password-change route.** `UserAdmin.get_urls()` registers `<id>/password/` →
  `user_change_password` (`.venv/.../django/contrib/auth/admin.py:105-116`), gated only by
  `has_change_permission(request, user)` (`:161-165`), which a superuser always passes. The
  admin can set any saver's password and then sign in as that saver. This voids FR-003's
  stated rationale — the admin must not be "holding working credentials for every saver's
  ledger indefinitely" (`context/foundation/prd.md:104-109`).
- **The permissions block on the change form.** Stock `fieldsets` renders `is_active`,
  `is_staff`, `is_superuser`, `groups`, `user_permissions` (`.venv/.../admin.py:46-60`), and
  `fieldsets` is not overridden. `guard_admin_integrity`'s three branches are each gated on
  `was_protected` or `becomes_reserved_name` (`ledger/admin_identity.py:50-62`), so a saver
  keeping their own username trips none of them and the save succeeds.
- **Username and `is_active` edits on a saver's row**, which lock a saver out permanently in a
  product with no reset path.

None of this is visible to the single-admin invariant: overwriting a saver's password leaves
the privileged-row count at exactly one, so `check_admin_in_sync` (`ledger/admin_identity.py:62-83`)
and `sync_admin_account` both see a correct state and the app boots cleanly.

Nothing in the repository proves the delivered behaviour either. `ProtectedAdminUserCreationFormTests`
(`ledger/tests/test_admin_identity.py:147-169`) asserts only that the reserved name is rejected —
it never calls `save()`. **No test creates a saver.** The repository has zero HTTP-level tests:
every test in `ledger/tests/` is unit-level, using `RequestFactory` and direct `ModelAdmin`
instantiation.

## Desired End State

An admin signed into `/admin/` can create a saver account with a username and an initial
password, see that saver in the user list, and delete that saver — and can do nothing else to
it. Opening a saver's row shows a readonly page with no Save buttons; the password route
returns 403; submitting the change form returns 403. Promotion is refused from the admin UI
*and* for any existing row saved through `User.save()`; `QuerySet.update()`, `bulk_*`, data
migrations and new privileged rows bypass it and are caught by the boot-time
`check_admin_in_sync` and `sync_admin_account` instead. Choosing "Disabled" for
password-based authentication is refused with an explicit error instead of silently minting
an unrecoverable account.

Verify by running `scripts/test.sh` (all phases green, including the repo's first HTTP-level
admin tests) and by the per-phase manual checks below.

### Key Discoveries:

- **One object-scoped override closes three gaps at once.** `user_change_password` checks
  `has_change_permission(request, user)` *with* the object (`.venv/.../auth/admin.py:161-165`);
  `_changeform_view` checks it with the object on POST (`.venv/.../admin/options.py:1868`) and
  forces every fieldset readonly on GET (`:1920`). But `_add_view` checks it with **no object**
  (`.venv/.../auth/admin.py:127-144`), and the changelist is gated by
  `has_view_or_change_permission(request)` with no object (`.venv/.../admin/options.py:1605`).
  So denying change only when `obj` is a saver kills impersonation and promotion through the
  UI while leaving FR-001 and FR-004 working.
- **The readonly page is not a dead end.** With change denied, `submit_row` computes
  `can_save = False`, so no Save buttons render, `show_close` becomes `True` (a "Close" button
  back to the changelist), and `show_delete_link` stays `True` because it keys off
  `has_delete_permission` (`.venv/.../django/contrib/admin/templatetags/admin_modify.py:76-110`).
  FR-005 remains reachable from that page.
- **The model-layer precedent already exists.** `has_delete_permission`
  (`ledger/admin.py:22-25`) is the UI layer; `guard_admin_deletion` on `pre_delete`
  (`ledger/admin_identity.py:27-31`) is the rule that holds from any code path. A promotion
  prohibition belongs as a fourth branch in `guard_admin_integrity` (`pre_save`), with the
  permission override layered on top.
- **The bootstrap path is safe.** `sync_admin_account` adopts a row found by
  `get_or_create(username__iexact=ADMIN_USERNAME, ...)` (`ledger/admin_identity.py:88-91`), so
  `is_protected_admin(old)` is already `True` before the flags are flipped — a
  "non-protected row may not gain privilege" branch never fires on it.
  `test_still_adopts_a_non_staff_row_at_first_boot` is the existing test that proves it.
- **`usable_password` is a `ChoiceField(required=False, initial="true")`** whose only
  dangerous value is the literal string `"false"`
  (`.venv/.../django/contrib/auth/forms.py:168-178`). An absent key yields `""`, which the
  mixin correctly reads as *enabled*.
- **`SECURE_SSL_REDIRECT` is ambient-config dependent.** The security block in
  `money_allocation/settings.py:188-195` is gated on `not DEBUG`, and CI runs
  `DJANGO_DEBUG: "0"` (`.github/workflows/tests.yml:28`). CI is safe today because it never
  sets `DJANGO_SECURE_SSL_REDIRECT` and `_env_bool` defaults to `False` (`:29-31`), and local
  runs are safe because `.env.example` ships `DJANGO_DEBUG='1'` so the block is skipped
  entirely. The hazard is a developer who sets `DJANGO_DEBUG=0` *and* uncomments
  `DJANGO_SECURE_SSL_REDIRECT='1'` (`.env.example:33`) to reproduce a production issue — every
  test-client request would then 301.

## What We're NOT Doing

- **Not building a bespoke saver-creation form.** That work is already delivered and verified
  live on FROG. Planning one would be redundant.
- **Not re-litigating the single-admin invariant.** It is enforced and tested
  (`ledger/admin_identity.py:114-120,126-134`); this plan must preserve it, not revisit it.
- **Not trimming `fieldsets` / `get_fieldsets` for savers.** Owner's decision: leave the stock
  readonly form. Consequence accepted: the "Reset password" button still renders inside the
  password widget and returns 403 if clicked. The link is relative
  (`auth/widgets/read_only_password_hash.html`), so there is no `NoReverseMatch`.
- **Not overriding `response_add`.** Owner's decision: keep Django's forced `_continue`, so
  creating a saver still lands on the (now readonly) change page. Recovery is one "Close"
  click.
- **Not removing the `usable_password` field.** Owner's decision: keep it rendered and reject
  the "Disabled" choice in `clean()`.
- **Not blocking the admin from editing their own row.** The override delegates to `super()`
  when `obj` is the protected admin, preserving existing behaviour. The admin could change
  their own password via `<id>/password/`, which the next `migrate` resets from the
  environment; the env file remains the source of truth and no saver data is exposed.
- **Not changing the `createsuperuser` path.** `guard_admin_integrity` returns early for rows
  without a `pk` (`ledger/admin_identity.py:36-37`), so creating a new privileged row directly
  is still possible and still cleaned up by `sync_admin_account` at the next `migrate`.
- **Not registering `Goal` / `Transaction` with the admin.** `ledger/models.py` is empty; that
  obligation belongs to S-03 and is inherited context here, not scope.
- **No migrations.** This change touches no models.

## Implementation Approach

Two production edits and one form guard, each with its own tests, then an HTTP-level test
module that pins the actual routes.

The admin permission layer and the model signal layer are deliberately separate phases. The
permission override is pure UI and cannot affect the boot path; the `pre_save` branch runs on
every user save including `sync_admin_account`'s, so isolating it keeps a boot-path regression
from surfacing alongside unrelated admin changes.

Tests are split the same way: unit tests pin the *predicates* (does the method return `False`?
does the signal raise?) and give precise failure messages; HTTP tests pin the *routes* (is
`<id>/password/` actually closed?). Only the latter would catch a future `get_urls` change or
a Django upgrade that reopens the hole.

## Critical Implementation Details

- **The `_add_view` trap.** A blanket `has_change_permission = False` breaks account creation
  entirely: `_add_view` raises `PermissionDenied` when `has_change_permission(request)` is
  `False`, and that call passes **no object** (`.venv/.../auth/admin.py:134`). The override
  must therefore return `super()` whenever `obj is None`.
- **The trap's symptom differs between local and production.** When the override is wrong,
  `_add_view` raises `Http404` with an explanatory message if `settings.DEBUG` is true, and a
  bare `PermissionDenied` otherwise (`.venv/.../auth/admin.py:135-144`). Locally
  `.env.example` ships `DJANGO_DEBUG='1'`, so a broken override shows up as a *404 with
  advice*, not a 403 — do not read that 404 as "the add URL is missing".
- **Rejecting `usable_password` produces three errors, not one.** `clean_usable_password`
  raising drops the key from `cleaned_data`; `SetUnusablePasswordMixin.validate_passwords`
  then pops `None`, reads `None != "false"` as *usable*, and adds "required" errors to both
  password fields (`.venv/.../django/contrib/auth/forms.py:181-209`). This is correct — the
  admin does need to supply a password — but the test should assert on the `usable_password`
  key specifically rather than on the error count.
- **Signal tests must wrap the raise in `transaction.atomic()`.** The existing
  `AdminIntegrityGuardTests` idiom is `with transaction.atomic(): with self.assertRaises(...)`
  (`ledger/tests/test_admin_identity.py:212-221`) — without it, the `PermissionDenied` poisons
  the outer test transaction on MariaDB.
- **After the phase 4 deliberate-break check, clear `__pycache__`.** See
  `context/foundation/lessons.md` — a restored file with an mtime in the same second as the
  test run makes Python reuse the broken bytecode, producing a red suite that exactly matches
  the break-check's failures.

---

## Phase 1: Close the impersonation route at the admin layer

### Overview

Make `ProtectedUserAdmin` refuse change permission for any row that is not the protected
admin, which simultaneously closes `<id>/password/`, the change-form POST, username edits and
`is_active` edits — without touching account creation or the user list.

### Changes Required:

#### 1. Object-scoped change permission

**File**: `ledger/admin.py`

**Intent**: Deny change permission on a saver's row so the admin cannot overwrite their
password, rename them, or deactivate them — while leaving creation, listing and deletion
intact.

**Contract**: Add `has_change_permission(self, request, obj=None)` to `ProtectedUserAdmin`,
mirroring the existing `has_delete_permission` shape. It must return `False` only when `obj`
is not `None` **and** `is_protected_admin(obj)` is `False`; every other case delegates to
`super()`. The `obj is None` delegation is load-bearing — it is what keeps `_add_view` working.

#### 2. Unit tests for the predicate

**File**: `ledger/tests/test_admin_identity.py`

**Intent**: Pin all three branches of the new override, including the `obj=None` case that the
Django trap turns on.

**Contract**: A new `HasChangePermissionTests` class following `HasDeletePermissionTests`
(`:244-261`) exactly — `@override_settings(ADMIN_USERNAME=..., ADMIN_PASSWORD=...)`, a `setUp`
that builds `ProtectedUserAdmin(get_user_model(), AdminSite())` and a `RequestFactory` request
with a superuser attached. Three tests: `False` for an ordinary saver, `True` for the protected
admin, `True` when `obj` is `None`.

### Success Criteria:

#### Automated Verification:

- New `HasChangePermissionTests` pass: `scripts/test.sh ledger.tests.test_admin_identity.HasChangePermissionTests`
- Whole suite stays green: `scripts/test.sh`
- Linting passes: `scripts/lint.sh`
- Type checking passes: `scripts/typecheck.sh`

#### Manual Verification:

- In the local admin, create a saver via `/admin/auth/user/add/` — creation still completes
- Open that saver's row: fields render readonly, no Save buttons, "Close" and "Delete" present
- Clicking "Reset password" on that row returns 403
- The user changelist still lists the saver's username

---

## Phase 2: Make the promotion prohibition an invariant

### Overview

Add the model-layer rule so "a saver may never become staff or superuser" holds for any
existing row saved through `User.save()` — not only through the admin UI. Paths that skip
`pre_save` (`QuerySet.update()`, `bulk_*`, data migrations, row creation) are backstopped by
the boot-time `check_admin_in_sync` and `sync_admin_account` at `migrate`.

### Changes Required:

#### 1. Fourth branch in the integrity guard

**File**: `ledger/admin_identity.py`

**Intent**: Refuse any save that grants `is_staff` or `is_superuser` to a row that is not the
configured admin, matching the `guard_admin_deletion` precedent for rules that must hold
everywhere.

**Contract**: Append a branch to `guard_admin_integrity` after the existing three
(`:50-62`). It fires when `was_protected` is `False` and the instance gains a privilege flag
the stored row did not have — i.e. `(instance.is_staff and not old.is_staff)` or
`(instance.is_superuser and not old.is_superuser)` — and raises `PermissionDenied`. Gating on
the *transition* rather than the absolute value is what keeps `sync_admin_account`'s adopted
row unaffected; the name-squat case is already refused by the preceding branch. No change to
the signal wiring in `ledger/apps.py` — the receiver is already connected.

#### 2. Unit tests for the branch

**File**: `ledger/tests/test_admin_identity.py`

**Intent**: Pin both privilege flags and prove the bootstrap path is untouched.

**Contract**: Two tests added to the existing `AdminIntegrityGuardTests` class, using its
`with transaction.atomic(): with self.assertRaises(PermissionDenied):` idiom — one promoting a
saver to `is_staff`, one to `is_superuser` — each re-reading the row afterwards to assert the
flag did not persist. `test_ordinary_saver_edits_are_unaffected` (`:248-256`) and
`test_still_adopts_a_non_staff_row_at_first_boot` must both stay green unmodified.

### Success Criteria:

#### Automated Verification:

- New promotion tests pass: `scripts/test.sh ledger.tests.test_admin_identity.AdminIntegrityGuardTests`
- Bootstrap path unaffected: `scripts/test.sh ledger.tests.test_admin_identity.SyncAdminAccountTests`
- Whole suite stays green: `scripts/test.sh`
- The boot path still reconciles: `set -a; . ./.env; set +a; uv run python manage.py migrate` completes without raising
- Linting passes: `scripts/lint.sh`
- Type checking passes: `scripts/typecheck.sh`

#### Manual Verification:

- In `manage.py shell`, `u = User.objects.get(username='<saver>'); u.is_superuser = True; u.save()`
  raises `PermissionDenied`
- Restarting the local server still boots cleanly (`check_admin_in_sync` passes)

---

## Phase 3: Refuse the unrecoverable-account escape hatch

### Overview

Reject the "Disabled" password-based-authentication choice on the add form, so the admin
cannot mint an account that can never sign in and — after phase 1 — can never be given a
password either.

### Changes Required:

#### 1. Field-level validator on the creation form

**File**: `ledger/admin.py`

**Intent**: Refuse the one `usable_password` value that produces an account with no recovery
path, with a message that explains why rather than a generic validation failure.

**Contract**: Add `clean_usable_password(self)` to `ProtectedAdminUserCreationForm`,
alongside the existing `clean_username` (`:12-16`). It raises `ValidationError` **only** when
the cleaned value equals the literal string `"false"`, and returns the value otherwise. The
empty string (produced when the key is absent from POST data, since the field is
`required=False`) must pass through — the mixin already reads it as *enabled*. Use a distinct
error `code` so the test can assert on it.

#### 2. Form tests

**File**: `ledger/tests/test_admin_identity.py`

**Intent**: Pin the rejection, the boundary, and — for the first time in this repository — that
the form actually creates a usable, unprivileged saver.

**Contract**: Extend `ProtectedAdminUserCreationFormTests` (`:147-169`), reusing its
`_form_data` helper. Four tests: `usable_password='false'` is invalid with an error under the
`usable_password` key; an absent `usable_password` key is still valid; `'true'` is still valid
(existing); and a new test that calls `form.save()` and asserts the resulting row has
`is_staff=False`, `is_superuser=False` and `check_password(STRONG_PASSWORD)` is `True`.

### Success Criteria:

#### Automated Verification:

- New form tests pass: `scripts/test.sh ledger.tests.test_admin_identity.ProtectedAdminUserCreationFormTests`
- Whole suite stays green: `scripts/test.sh`
- Linting passes: `scripts/lint.sh`
- Type checking passes: `scripts/typecheck.sh`

#### Manual Verification:

- On `/admin/auth/user/add/`, selecting "Disabled" and submitting re-renders the page with an
  explicit error and creates no account
- Selecting "Enabled" with a matching password pair still creates the saver

---

## Phase 4: Pin the routes with HTTP-level tests

### Overview

Add the repository's first `self.client`-driven tests, exercising the real admin URLs an
attacker or a careless operator would reach. Unit tests prove the predicates; only these prove
the routes.

### Changes Required:

#### 1. New HTTP test module

**File**: `ledger/tests/test_admin_http.py`

**Intent**: Prove end to end that a saver can be created and can then sign in, that the
password and promotion routes are refused, and that FR-004's list and FR-005's delete still
work.

**Contract**: One `TestCase` class decorated
`@override_settings(ADMIN_USERNAME=TEST_USERNAME, ADMIN_PASSWORD=TEST_PASSWORD, SECURE_SSL_REDIRECT=False)`
— the `SECURE_SSL_REDIRECT=False` pin makes the class independent of the ambient shell. It is
not needed for CI or for a default `.env` (see Key Discoveries), but a developer running with
`DJANGO_DEBUG=0` and `DJANGO_SECURE_SSL_REDIRECT='1'` would otherwise get a 301 on every
request. `setUp` follows the existing convention: delete all users, call
`sync_admin_account('default')`, then `self.client.force_login(...)` the resulting admin row,
and create one saver.

All URLs are resolved through `reverse()` with the `admin:` namespace —
`auth_user_add`, `auth_user_changelist`, `auth_user_change`, `auth_user_delete`, and
`auth_user_password_change` — so a future `get_urls` change fails loudly rather than silently
passing. Eight tests:

1. GET the add page → 200
2. POST the add form with `usable_password='true'` and `STRONG_PASSWORD` → redirects, the row
   exists with `is_staff=False` / `is_superuser=False`, and `authenticate()` succeeds with
   that password
3. GET `auth_user_password_change` for the saver → 403
4. POST to it → 403, and the saver's password hash is unchanged
5. POST the saver's change form with `is_superuser='on'` → 403, and the saver stays unprivileged
6. GET the changelist → 200 and contains the saver's username (FR-004 preserved)
7. POST the saver's delete confirmation → the row is gone (FR-005 preserved)
8. GET `auth_user_password_change` for the **admin's own** row → 200, proving the override is
   object-scoped rather than a blanket denial

`STRONG_PASSWORD` is required because `AUTH_PASSWORD_VALIDATORS` is configured
(`money_allocation/settings.py:125`); reuse the constant already defined in
`ledger/tests/test_admin_identity.py:21`.

### Success Criteria:

#### Automated Verification:

- New HTTP tests pass: `scripts/test.sh ledger.tests.test_admin_http`
- Whole suite stays green: `scripts/test.sh`
- Linting passes: `scripts/lint.sh`
- Type checking passes: `scripts/typecheck.sh`
- CI is green on the branch (`.github/workflows/tests.yml` against `mariadb:10.5`)

#### Manual Verification:

- Deliberate-break check: temporarily remove the `has_change_permission` override and confirm
  tests 3, 4 and 5 fail; restore it, delete `ledger/__pycache__/*.pyc` and
  `ledger/tests/__pycache__/*.pyc`, then confirm the suite is green again
- Deliberate-break check: temporarily remove the phase 2 signal branch and confirm the unit
  promotion tests fail while HTTP test 5 still passes — proving the two layers are independent

---

## Testing Strategy

### Unit Tests:

- `has_change_permission` returns `False` for a saver, `True` for the protected admin, `True`
  when `obj` is `None`
- `guard_admin_integrity` refuses a saver gaining `is_staff` or `is_superuser`, and still
  permits unrelated saver edits and the admin bootstrap adoption
- `ProtectedAdminUserCreationForm` rejects `usable_password="false"`, accepts an absent key,
  and `save()` produces an unprivileged row with a working password

### Integration Tests:

- The eight HTTP-level scenarios in phase 4, covering the create → hand over → cannot return
  lifecycle plus the preserved FR-004 and FR-005 routes

### Manual Testing Steps:

1. Create a saver through `/admin/auth/user/add/` and note the password typed
2. Sign out, sign in as that saver, confirm the credentials work
3. Sign back in as admin, open the saver's row — confirm readonly, no Save buttons
4. Click "Reset password" — confirm 403
5. Click "Close" — confirm return to the changelist with the saver listed
6. Delete the saver from the changelist — confirm it succeeds

## Performance Considerations

The `pre_save` branch adds no query: `guard_admin_integrity` already fetches the stored row
(`ledger/admin_identity.py:39-42`) for its existing three branches, and the new branch reuses
that same `old` instance. The permission override is a string comparison. No measurable impact.

## Migration Notes

None. No models change, so no migration is generated. Existing saver rows are unaffected — the
new rules govern future saves only, and any saver row that is already privileged would already
have been deleted by `sync_admin_account`'s single-admin reconciliation.

## References

- Frame brief: `context/changes/admin-creates-saver-account/frame.md`
- Lessons: `context/foundation/lessons.md` (reused-framework-surface rule; stale `.pyc` rule)
- Source to modify: `ledger/admin.py:11-29`, `ledger/admin_identity.py:33-62`,
  `ledger/tests/test_admin_identity.py:147-261`
- Patterns to follow: `ledger/admin.py:22-25` (UI-layer permission),
  `ledger/admin_identity.py:27-31` (model-layer guard),
  `ledger/tests/test_admin_identity.py:244-261` (`ModelAdmin` + `RequestFactory` test idiom),
  `:212-221` (`transaction.atomic()` around an expected `PermissionDenied`)
- Django 5.2.17 source verified: `.venv/.../django/contrib/auth/admin.py:46-69,92-116,127-165,222-235`,
  `.venv/.../django/contrib/auth/forms.py:36-79,119-220,308-321,609-619`,
  `.venv/.../django/contrib/admin/options.py:438,578-590,608-626,1605,1846-1947`,
  `.venv/.../django/contrib/admin/templatetags/admin_modify.py:76-110`
- Product sources: `context/foundation/prd.md:89-120,228-235`,
  `context/foundation/roadmap.md` (S-01, S-02, S-03, S-09)
- Prior decisions: `context/archive/2026-09-30-admin-credential-bootstrap/plan-brief.md:50-51`,
  `.../plan.md:96-99`, `.../reviews/impl-review.md:41`
- Config constraints: `.github/workflows/tests.yml:28`, `money_allocation/settings.py:125,188-195`

## Progress

> Convention: `- [ ]` pending, `- [x]` done. Append ` — <commit sha>` when a step lands. Do not rename step titles. See `references/progress-format.md`.

### Phase 1: Close the impersonation route at the admin layer

#### Automated

- [x] 1.1 New `HasChangePermissionTests` pass: `scripts/test.sh ledger.tests.test_admin_identity.HasChangePermissionTests` — cbaa26a
- [x] 1.2 Whole suite stays green: `scripts/test.sh` — cbaa26a
- [x] 1.3 Linting passes: `scripts/lint.sh` — cbaa26a
- [x] 1.4 Type checking passes: `scripts/typecheck.sh` — cbaa26a

#### Manual

- [x] 1.5 In the local admin, create a saver via `/admin/auth/user/add/` — creation still completes — cbaa26a
- [x] 1.6 Open that saver's row: fields render readonly, no Save buttons, "Close" and "Delete" present — cbaa26a
- [x] 1.7 Clicking "Reset password" on that row returns 403 — cbaa26a
- [x] 1.8 The user changelist still lists the saver's username — cbaa26a

### Phase 2: Make the promotion prohibition an invariant

#### Automated

- [x] 2.1 New promotion tests pass: `scripts/test.sh ledger.tests.test_admin_identity.AdminIntegrityGuardTests` — 9ca57e5
- [x] 2.2 Bootstrap path unaffected: `scripts/test.sh ledger.tests.test_admin_identity.SyncAdminAccountTests` — 9ca57e5
- [x] 2.3 Whole suite stays green: `scripts/test.sh` — 9ca57e5
- [x] 2.4 The boot path still reconciles: `set -a; . ./.env; set +a; uv run python manage.py migrate` completes without raising — 9ca57e5
- [x] 2.5 Linting passes: `scripts/lint.sh` — 9ca57e5
- [x] 2.6 Type checking passes: `scripts/typecheck.sh` — 9ca57e5

#### Manual

- [x] 2.7 In `manage.py shell`, `u = User.objects.get(username='<saver>'); u.is_superuser = True; u.save()` raises `PermissionDenied` — 9ca57e5
- [x] 2.8 Restarting the local server still boots cleanly (`check_admin_in_sync` passes) — 9ca57e5

### Phase 3: Refuse the unrecoverable-account escape hatch

#### Automated

- [x] 3.1 New form tests pass: `scripts/test.sh ledger.tests.test_admin_identity.ProtectedAdminUserCreationFormTests` — 3df8d9b
- [x] 3.2 Whole suite stays green: `scripts/test.sh` — 3df8d9b
- [x] 3.3 Linting passes: `scripts/lint.sh` — 3df8d9b
- [x] 3.4 Type checking passes: `scripts/typecheck.sh` — 3df8d9b

#### Manual

- [x] 3.5 On `/admin/auth/user/add/`, selecting "Disabled" and submitting re-renders the page with an explicit error and creates no account — 3df8d9b
- [x] 3.6 Selecting "Enabled" with a matching password pair still creates the saver — 3df8d9b

### Phase 4: Pin the routes with HTTP-level tests

#### Automated

- [x] 4.1 New HTTP tests pass: `scripts/test.sh ledger.tests.test_admin_http` — 759f69e
- [x] 4.2 Whole suite stays green: `scripts/test.sh` — 759f69e
- [x] 4.3 Linting passes: `scripts/lint.sh` — 759f69e
- [x] 4.4 Type checking passes: `scripts/typecheck.sh` — 759f69e
- [x] 4.5 CI is green on the branch (`.github/workflows/tests.yml` against `mariadb:10.5`) — 759f69e

#### Manual

- [x] 4.6 Deliberate-break check: removing the `has_change_permission` override fails tests 3, 4 and 5; restore, clear `__pycache__`, suite green again — 759f69e
- [x] 4.7 Deliberate-break check: removing the phase 2 signal branch fails the unit promotion tests while HTTP test 5 still passes — 759f69e
