# Admin Credential Bootstrap Implementation Plan

## Overview

Make the admin identity operator-supplied rather than hand-created. Two new required environment
variables become part of the app's configuration contract, a `post_migrate` receiver creates or
adopts the matching `auth.User` row and keeps its password in sync with the environment, a shared
predicate reserves that username against saver creation, and a two-layer guard makes the account
undeletable. Finishes by adopting the `macwoj` superuser that already exists on the live server.

This is roadmap item **F-02** (`context/foundation/roadmap.md`), which unlocks S-01
(`admin-creates-saver-account`) and S-09 (`admin-user-list-and-deletion`).

## Current State Analysis

**Configuration is already env-only and already fails loudly.** `money_allocation/settings.py:23-27`
defines `_env()`, which raises `ImproperlyConfigured` on a missing or empty variable. It currently
guards `DJANGO_SECRET_KEY` (outside `DEBUG`) and all five `DJANGO_DB_*` variables. Nothing is read
from a file — `.env.example` is sourced by the shell locally, and `/etc/money-allocation.env` is
sourced identically by the OpenRC init script on the VPS. Adding two more required variables
follows an established pattern rather than introducing one.

**There is no first-party app.** `INSTALLED_APPS` (`money_allocation/settings.py:53-60`) holds six
`django.contrib` entries and nothing else. `money_allocation/` contains only `settings.py`,
`urls.py`, `views.py`, `wsgi.py`, `asgi.py` and `test_runner.py`. There are **zero migration
directories** in the repo — every one of the 18 applied migrations comes from `django.contrib`.

**An admin row already exists, created by hand.** `deployment-plan.md` step 12 and step 21 record
`createsuperuser` being run interactively on FROG, with the row confirmed in MariaDB. The same is
true of the local Docker database. So the mechanism this change introduces will meet a pre-existing
`auth_user` row rather than an empty table — "create the admin" is really "reconcile with one that
is already there".

**The admin surface is Django's built-in admin site** (`money_allocation/urls.py:23`), decided in
roadmap Open Question 4. That makes "the admin account cannot be deleted" a claim that has to hold
against the admin site's own per-object Delete button and its `delete_selected` bulk action, not
just against application code.

**The repo has no tests.** `money_allocation/test_runner.py` is a guarded runner
(`SafeDiscoverRunner`, refuses any database host outside `{127.0.0.1, ::1}`), not a test. CI already
runs `manage.py test --verbosity 2` (`.github/workflows/tests.yml:72-73`), so the first assertions
added here are executed on every push with no workflow change needed.

**Three environment surfaces must stay in sync**: `.env.example`, the CI `env:` block
(`.github/workflows/tests.yml:28-36`), and `/etc/money-allocation.env` on the VPS.

## Desired End State

Starting the app — under gunicorn, `manage.py`, CI, or the test runner — requires
`DJANGO_ADMIN_USERNAME` and `DJANGO_ADMIN_PASSWORD` to be present and non-empty; without either,
the process refuses to start with an `ImproperlyConfigured` naming the missing variable.

Running `manage.py migrate` leaves exactly one admin account whose username is the configured value,
with `is_staff`, `is_superuser` and `is_active` all true, and whose password matches
`DJANGO_ADMIN_PASSWORD`. Running it a second time changes nothing. Changing the environment value
and re-running rotates the password. On the live server this adopts the existing `macwoj` row rather
than creating a second account.

Attempting to delete that account — through the admin site's Delete button, through the admin site's
bulk action, or through a `QuerySet.delete()` in a shell — fails. Attempting to create a saver whose
username equals the configured admin's fails validation.

**Verify with**: `uv run python manage.py test` (all assertions below pass), a second
`uv run python manage.py migrate` producing no new user row, and — on FROG after Phase 4 —
`SELECT username, is_superuser FROM auth_user` returning the single expected row.

### Key Discoveries:

- `_env()` at `money_allocation/settings.py:23-27` is the existing fail-fast helper; the two new
  variables use it unchanged.
- `post_migrate.connect(receiver, sender=self)` inside `AppConfig.ready()` fires **exactly once per
  `migrate` run**, after the tables exist — including when there is nothing to migrate, because
  `emit_post_migrate_signal()` runs unconditionally at the end of the command. This is what makes
  re-sync happen on every deploy without an extra deploy step.
- MariaDB's `utf8mb4_general_ci` collation (memory: server variables, verified 2026-09-25) makes the
  `auth_user.username` unique index **case-insensitive**, so `macwoj` and `MacWoj` already collide
  at the database level. The reserved-username check must compare case-insensitively to match.
- Django's `SafeExceptionReporterFilter.HIDDEN_SETTINGS` regex matches `PASS`, so a setting named
  `ADMIN_PASSWORD` is automatically masked in debug error pages — no extra redaction needed.
- `django.contrib.auth.admin.UserAdmin` is registered by `django.contrib.admin`'s autodiscovery;
  overriding it requires `admin.site.unregister(User)` before registering the subclass.
- `AUTH_PASSWORD_VALIDATORS` (`money_allocation/settings.py:122-136`) are form-level only.
  `set_password()` does not consult them, and neither will this change (see What We're NOT Doing).

## What We're NOT Doing

- **Not introducing a custom `AUTH_USER_MODEL`.** Decided during planning: the PRD closes every path
  that would force the swap (no email, no OAuth, no signup, no reset, no profile fields), and the
  window for a free swap closed when 18 `contrib` migrations were applied to a production database
  holding real rows. All code here uses `get_user_model()` and `settings.AUTH_USER_MODEL` so the
  option stays open; a future per-saver field goes on a `OneToOneField` profile model instead.
- **Not validating the env-supplied admin password against `AUTH_PASSWORD_VALIDATORS`.** The
  operator sets it deliberately outside any form, and `createsuperuser --noinput` does not validate
  either. Adding a boot-failure mode for a weak operator password is not a requirement anywhere in
  the PRD.
- **Not trimming `email` / `first_name` / `last_name` from the admin site's user form.** They will be
  blank and unused, but removing them is cosmetic and belongs with S-01's account-creation UI.
- **Not building the saver-creation form.** This change exports the reserved-username predicate;
  S-01 consumes it.
- **Not registering any model with the admin site.** Per roadmap F-02 and S-03, `Goal` and
  `Transaction` must stay unregistered or the admin gains exactly the visibility the PRD forbids.
- **Not adding mypy or ruff configuration.** That is F-01's scope (`ledger-app-foundation`).
- **Not adding a password-reset path.** PRD non-goal.
- **Not automating the deploy.** Phase 4 uses the existing manual SSH runbook; automation is S-10.

## Implementation Approach

Four phases, ordered so that nothing is half-wired at any commit boundary.

Phase 1 adds the configuration contract and all three environment surfaces in one commit — split
across commits, CI goes red and the VPS stops booting. Phase 2 creates the app and the reconciliation
receiver, which is where the behaviour actually lands. Phase 3 adds the two protections that S-01 and
S-09 will depend on. Phase 4 applies the new variables to the live server.

The single-source-of-truth idea matters more than any individual guard: `ledger/admin_identity.py`
is the **one module that knows which account is special**. The reserved-username check, the deletion
guard and the admin-site permission hook all consult it, so a future feature has one obvious place to
look rather than three scattered checks to rediscover.

## Critical Implementation Details

**Ordering on the VPS.** The new variables must be written to `/etc/money-allocation.env` *before*
the code that requires them is pulled and the service restarted. The reverse order leaves the
service refusing to start. Because the currently deployed code ignores these variables, adding them
early is harmless.

**`post_migrate` runs during test database setup.** Every test in this repo will therefore start
with the configured admin already present in `test_db_f3541`. Tests that assert on user counts must
account for it, and tests of the create-vs-adopt branches should call the sync function directly
after arranging rows rather than relying on the implicit run.

**Use the `using` kwarg.** `post_migrate` passes the database alias it ran against; the receiver must
scope its queries with `.using(using)` rather than assuming `default`, or it will write to the wrong
connection during test setup.

**`PermissionDenied`, not a bare exception.** Raising `django.core.exceptions.PermissionDenied` from
the `pre_delete` receiver renders as a 403 page in the admin site rather than a 500, which is the
difference between a comprehensible refusal and an apparent crash.

## Phase 1: Configuration contract

### Overview

Make the two admin variables required across every entrypoint, and update all three environment
surfaces in the same commit so nothing that currently boots stops booting.

### Changes Required:

#### 1. Settings

**File**: `money_allocation/settings.py`

**Intent**: Read the operator-supplied admin credentials through the existing fail-fast helper, so
a missing or empty value refuses the boot exactly the way a missing database name already does.

**Contract**: Two new module-level settings, `ADMIN_USERNAME` and `ADMIN_PASSWORD`, both via
`_env()` with no default and no `DEBUG` exemption. Place them near the auth-related block, not
inside the `if not DEBUG:` security section. Also append `'ledger'` to `INSTALLED_APPS` — the app
package itself arrives in Phase 2, so this line lands with Phase 2's commit if `ledger/` does not
yet exist (see Phase 2).

#### 2. Local environment template

**File**: `.env.example`

**Intent**: Give a working local default so `cp .env.example .env` still produces a bootable shell.

**Contract**: `DJANGO_ADMIN_USERNAME` and `DJANGO_ADMIN_PASSWORD` entries with a comment matching the
existing `DJANGO_SECRET_KEY` convention — a placeholder value explicitly marked as development-only
and never to be reused in production.

#### 3. CI environment

**File**: `.github/workflows/tests.yml`

**Intent**: Keep CI green on the commit that makes the variables required.

**Contract**: Two entries added to the existing `env:` block (currently lines 28–36). Values are
CI-only placeholders in the same spirit as `DJANGO_SECRET_KEY: ci-only-not-a-real-secret`. No step
changes.

### Success Criteria:

#### Automated Verification:

- A shell missing `DJANGO_ADMIN_USERNAME` fails: `uv run python manage.py check` raises
  `ImproperlyConfigured` naming that variable
- With `.env` sourced, `uv run python manage.py check` exits 0
- `uv run python manage.py check --deploy` still reports exactly the two accepted warnings locally
  beyond the known `W009` placeholder finding (`W004`, `W008`)
- CI passes on the commit

#### Manual Verification:

- `.env.example` reads clearly enough that a fresh clone knows the placeholder is not for production

---

## Phase 2: Admin reconciliation on `post_migrate`

### Overview

Create the `ledger` app and the receiver that creates-or-adopts the configured admin account and
keeps its password in sync with the environment. This is where the behaviour lands.

### Changes Required:

#### 1. App package

**File**: `ledger/` (new — `__init__.py`, `apps.py`, `migrations/__init__.py`)

**Intent**: Give the change a first-party home. F-01 (`ledger-app-foundation`) also creates this app;
whichever change lands first creates the bare package and the other builds on it.

**Contract**: `LedgerConfig` with `default_auto_field` and `name = 'ledger'`. Its `ready()` connects
the receivers — `post_migrate` with `sender=self` (which makes it fire exactly once per `migrate`
run) and `pre_delete` from Phase 3. `ready()` must not execute queries itself.

#### 2. Admin identity module

**File**: `ledger/admin_identity.py` (new)

**Intent**: The single module that knows which account is the protected admin. Everything else in
this change — and S-01's validator use, and any future feature that must treat the admin specially —
consults it rather than re-deriving the rule.

**Contract**: Exposes `get_admin_username()`, `is_protected_admin(user)` (case-insensitive
comparison, matching the database collation), and `sync_admin_account(using)`. `sync_admin_account`
looks the user up by username on the given alias, creates it when absent, forces `is_staff`,
`is_superuser` and `is_active` true on an existing row, and calls `set_password()` **only when
`check_password()` against the configured value returns False** — so an unchanged environment leaves
the stored hash byte-identical. Saves only when something actually changed.

#### 3. Tests

**File**: `ledger/tests/test_admin_identity.py` (new, with `ledger/tests/__init__.py`)

**Intent**: The repo's first assertions; they pin the create-vs-adopt branches and the
password-rotation rule, which are the parts a later refactor would silently break.

**Contract**: Covers — creates the account when absent; adopts an existing row by username without
creating a second; promotes an adopted non-staff row to `is_staff`/`is_superuser`/`is_active`;
rotates the password when the configured value changes; leaves the stored hash unchanged when it has
not. Use `override_settings` for the credential values and call `sync_admin_account` directly, since
`post_migrate` has already run once during test database setup.

### Success Criteria:

#### Automated Verification:

- `uv run python manage.py test` passes with the new tests discovered
- `uv run python manage.py migrate` on a fresh database creates exactly one admin row
- A second `uv run python manage.py migrate` changes no rows and creates no duplicate
- Changing `DJANGO_ADMIN_PASSWORD` and re-running `migrate` changes the stored hash
- CI passes

#### Manual Verification:

- Signing in at `/admin/` with the configured credentials succeeds against the local Docker database

---

## Phase 3: Identity protection

### Overview

Reserve the admin username against saver creation, and make the account undeletable through both
the guaranteeing path and the user-facing one.

### Changes Required:

#### 1. Reserved-username validator

**File**: `ledger/admin_identity.py`

**Intent**: Give S-01 a ready-made check so the reserved-username rule is enforced at account
creation rather than discovered at sign-in.

**Contract**: A callable raising `django.core.exceptions.ValidationError` when the candidate username
matches the configured admin under the same case-insensitive comparison `is_protected_admin` uses.
Shaped for use as a form/field validator so S-01 can attach it without adapting it, and attached to
the admin add form below so the rule has a live caller from the moment it exists.

#### 2. Deletion guarantee

**File**: `ledger/admin_identity.py`, connected in `ledger/apps.py`

**Intent**: Block every deletion route, including queryset and bulk deletes that never touch a form.

**Contract**: A `pre_delete` receiver on the user model that raises `PermissionDenied` when
`is_protected_admin(instance)`. Django emits `pre_delete` per object for queryset deletes too, so
this one hook covers the admin site, future application code, and `manage.py shell`.

#### 3. Admin-site refusal message

**File**: `ledger/admin.py` (new)

**Intent**: Turn the raw refusal into a comprehensible one in the only UI that exists today.

**Contract**: Unregister the default `User` admin and register a `UserAdmin` subclass whose
`has_delete_permission(request, obj)` returns `False` when `obj` is the protected admin and defers to
`super()` otherwise. This hides the per-object Delete button and makes `delete_selected` refuse with
Django's standard "you don't have permission" message rather than erroring.

#### 4. Reserved username enforced on the admin add form

**File**: `ledger/admin.py`

**Intent**: Give the reserved-username rule a live enforcement point now. The admin add form is
currently the only way any account gets created, so leaving the validator unwired would mean the rule
exists in code while nothing calls it until S-01.

**Contract**: The `UserAdmin` subclass supplies an `add_form` — a `UserCreationForm` subclass whose
`username` field runs the validator from change #1 — and sets `add_fieldsets` accordingly if the
default does not carry over. Rejection surfaces as a normal field error on the form, not an
exception. S-01 attaches the same validator to the saver-creation form rather than re-deriving it.

#### 5. Tests

**File**: `ledger/tests/test_admin_identity.py`

**Contract**: Covers — the validator rejects the reserved username and accepts an unrelated one;
rejection holds for a different-cased variant; the admin add form is invalid when given the reserved
username and reports it as a `username` field error; deleting the admin instance raises
`PermissionDenied`; a queryset delete matching the admin is blocked; deleting an ordinary saver still
succeeds; `has_delete_permission` is `False` for the admin and `True` for a saver.

### Success Criteria:

#### Automated Verification:

- `uv run python manage.py test` passes with all Phase 3 assertions
- CI passes

#### Manual Verification:

- Navigating directly to `/admin/auth/user/<admin-id>/delete/` returns 403, not the delete
  confirmation page — the URL is refused, not merely unlinked
- The admin's own change page at `/admin/auth/user/<admin-id>/change/` shows no Delete control in
  the submit row
- Selecting only the admin row in the changelist and applying "Delete selected users" never offers a
  confirm button; afterwards the admin row is still listed and still signs in
- A throwaway saver created through `/admin/auth/user/add/` is removed by that same bulk action and
  disappears from the changelist, confirming the guard is not over-broad
- Submitting `/admin/auth/user/add/` with the configured admin's username is rejected with a field
  error on the form, and with a differently-cased variant of it too

---

## Phase 4: Live adoption

### Overview

Apply the new variables to FROG and confirm the deploy adopts the existing `macwoj` row rather than
creating a second account.

### Changes Required:

#### 1. VPS environment file

**File**: `/etc/money-allocation.env` (operational — not in the repo)

**Intent**: Supply the credentials the newly deployed code will require, before it requires them.

**Contract**: `DJANGO_ADMIN_USERNAME='macwoj'` plus the account's current password, single-quoted to
match the file's existing convention, preserving `root:app` ownership and mode `0640`. Written
**before** the code is pulled and the service restarted.

#### 2. Deploy

**File**: none — follows `context/changes/deployment/local-to-vps-deploy-instruction.md`

**Intent**: Land the change using the validated manual runbook.

**Contract**: The runbook's existing sequence — `git pull`, `uv sync` per the memory-recorded
mysqlclient procedure, `manage.py migrate`, `rc-service money-allocation restart`. `migrate` is what
triggers the adoption. Never `uv run` on the VPS.

### Success Criteria:

#### Automated Verification:

- `https://frog03-20541.wykr.es/healthz` returns 200 after restart
- `manage.py migrate` completes without error on FROG
- `SELECT username, is_staff, is_superuser FROM auth_user` returns the single expected `macwoj` row

#### Manual Verification:

- Signing in at `https://frog03-20541.wykr.es/admin/` with the configured credentials succeeds
- Removing `DJANGO_ADMIN_USERNAME` from the env file and restarting makes the service refuse to
  start (then restore it) — the boot-refusal requirement demonstrated on the real host

---

## Testing Strategy

### Unit Tests:

- `sync_admin_account` create branch, adopt branch, promote-flags branch
- Password rotation on change; hash stability when unchanged
- Reserved-username validator, including a different-cased variant
- The admin add form surfaces the rejection as a `username` field error rather than an exception
- `is_protected_admin` boundary: the configured name vs a name containing it as a substring

### Integration Tests:

- `pre_delete` guard via both `instance.delete()` and `QuerySet.delete()`
- `has_delete_permission` through the `UserAdmin` subclass for admin and saver
- An ordinary saver deletes successfully, confirming the guard is not over-broad

### Manual Testing Steps:

1. Source `.env`, run `docker compose up -d`, `migrate`, sign in at `/admin/`
2. In `/admin/auth/user/`, confirm the admin's change page has no Delete button
3. Bulk-select the admin, apply "Delete selected users", confirm a permission refusal
4. Create a throwaway saver in the admin, bulk-delete it, confirm success
5. Change `DJANGO_ADMIN_PASSWORD`, re-source, `migrate`, confirm the old password no longer signs in
6. After Phase 4, repeat step 1 against `https://frog03-20541.wykr.es`

## Performance Considerations

None meaningful. The receiver runs one indexed lookup per `migrate`, and `check_password()` on a
single row costs one PBKDF2 hash per deploy. The `pre_delete` receiver adds a settings comparison
per deleted user, which is irrelevant at this scale.

## Migration Notes

No schema migration. The `ledger/migrations/` directory is created empty so the app is
migration-ready for F-01 and S-03; this change adds no model and therefore no migration file.

The only data reconciliation is the existing `macwoj` row on FROG and in the local Docker database,
which `sync_admin_account` adopts by username. Nothing is deleted or rewritten beyond the password
hash when the environment value differs from what is stored.

Rollback is a revert plus a restart. The env-file entries can stay — code that does not read them is
unaffected by their presence.

## References

- Roadmap item: `context/foundation/roadmap.md` — F-02 `admin-credential-bootstrap`
- Product requirements: `context/foundation/prd.md` — Access Control, NFR §admin-credential
- Change identity: `context/changes/admin-credential-bootstrap/change.md`
- Deploy runbook: `context/changes/deployment/local-to-vps-deploy-instruction.md`
- Existing superuser evidence: `context/changes/deployment/deployment-plan.md` steps 12, 21
- Fail-fast config pattern: `money_allocation/settings.py:23-27`
- Guarded test runner: `money_allocation/test_runner.py`
- CI environment block: `.github/workflows/tests.yml:28-36`

## Progress

> Convention: `- [ ]` pending, `- [x]` done. Append ` — <commit sha>` when a step lands. Do not rename step titles. See `references/progress-format.md`.

### Phase 1: Configuration contract

#### Automated

- [x] 1.1 Missing `DJANGO_ADMIN_USERNAME` makes `manage.py check` raise `ImproperlyConfigured` naming it — 4ef40bb
- [x] 1.2 `manage.py check` exits 0 with `.env` sourced — 4ef40bb
- [x] 1.3 `manage.py check --deploy` warning set is unchanged locally — 4ef40bb
- [x] 1.4 CI passes on the commit — 4ef40bb

#### Manual

- [x] 1.5 `.env.example` marks the placeholder as development-only — 4ef40bb

### Phase 2: Admin reconciliation on `post_migrate`

#### Automated

- [x] 2.1 `manage.py test` passes with the new tests discovered — 76aec66
- [x] 2.2 `migrate` on a fresh database creates exactly one admin row — 76aec66
- [x] 2.3 A second `migrate` creates no duplicate and changes no rows — 76aec66
- [x] 2.4 Changing `DJANGO_ADMIN_PASSWORD` and re-running `migrate` changes the stored hash — 76aec66
- [x] 2.5 CI passes — 76aec66

#### Manual

- [x] 2.6 Sign-in at local `/admin/` with the configured credentials succeeds — 76aec66

### Phase 3: Identity protection

#### Automated

- [x] 3.1 `manage.py test` passes with all Phase 3 assertions — 0a5dd51
- [x] 3.2 CI passes — 0a5dd51

#### Manual

- [x] 3.3 `/admin/auth/user/<admin-id>/delete/` returns 403 rather than the confirmation page — 0a5dd51
- [x] 3.4 Admin's change page shows no Delete control in the submit row — 0a5dd51
- [x] 3.5 Bulk delete of the admin offers no confirm button; the account survives and still signs in — 0a5dd51
- [x] 3.6 A throwaway saver created in the admin is removed by the same bulk action — 0a5dd51
- [x] 3.7 The admin add form rejects the reserved username, and a differently-cased variant, as a field error — 0a5dd51

### Phase 4: Live adoption

#### Automated

- [x] 4.1 `https://frog03-20541.wykr.es/healthz` returns 200 after restart — 291bc20
- [x] 4.2 `migrate` completes without error on FROG — 291bc20
- [x] 4.3 `auth_user` holds the single expected `macwoj` row — 291bc20

#### Manual

- [x] 4.4 Sign-in at the live `/admin/` succeeds — 291bc20
- [x] 4.5 Removing the variable and restarting makes the service refuse to start, then restore it — 291bc20
