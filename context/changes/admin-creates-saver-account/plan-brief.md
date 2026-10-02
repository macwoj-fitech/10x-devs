# Admin Creates a Saver Account (S-01) — Plan Brief

> Full plan: `context/changes/admin-creates-saver-account/plan.md`
> Frame brief: `context/changes/admin-creates-saver-account/frame.md`

## What & Why

F-02 already delivered FR-001 by reusing Django's user admin, so S-01's real work is not
building a creation form — it is narrowing the reused surface to the PRD's role boundary and
pinning the already-working behaviour with a regression test.

The owner has since ruled two of those boundaries into requirements: **once handed over, the
admin cannot get back into a saver's account — only delete it**, and **promoting a saver to
staff or superuser is prohibited**. This plan makes both true.

## Starting Point

`ProtectedUserAdmin` overrides exactly two things — `add_form` and `has_delete_permission` —
so everything else is stock Django 5.2.17. That leaves the admin able to overwrite any saver's
password through `<id>/password/` and then sign in as them, to flip `is_staff`/`is_superuser`
on the change form, and to rename or deactivate a saver in a product with no reset path. None
of it is visible to the single-admin startup check, because none of it changes the
privileged-row count. Separately, **no test in the repository creates a saver** — the delivered
behaviour is unproven, and the repo has no HTTP-level tests at all.

## Desired End State

An admin can create a saver with a username and initial password, see that saver in the user
list, and delete them — and can do nothing else. Opening a saver's row shows a readonly page
with no Save buttons and a working "Close" and "Delete"; the password route and any change POST
return 403. Promotion is refused from the admin UI *and* from a shell or data migration.
Choosing "Disabled" for password authentication is refused with an explicit error instead of
silently minting an unrecoverable account.

## Key Decisions Made

| Decision | Choice | Why (1 sentence) | Source |
| --- | --- | --- | --- |
| Is there a form to build? | No — narrow, don't build | Capability was verified live on FROG and locally; planning a bespoke form would be redundant work. | Frame |
| Admin re-entry after handover | Prohibited outright | Owner ruled the lockout is a product property, not an aspiration. | Frame |
| Saver promotion | Prohibited outright | Owner ruled it prohibited, not merely "detected at the next migrate". | Frame |
| Enforcement layer | Both admin and model layer | Mirrors the existing `has_delete_permission` / `guard_admin_deletion` pair, so the rule holds from a shell or future S-09 code, not just the UI. | Plan |
| How to close the UI | Object-scoped `has_change_permission` | One override closes the password route, promotion, rename and `is_active` at once — and `_add_view`'s object-less check keeps FR-001 alive. | Plan |
| `usable_password` hatch | Keep the field, reject `"false"` in `clean()` | Smaller diff than deleting the field, and gives an explicit message explaining why a password is required. | Plan |
| Saver's change page | Leave the stock readonly form | Permission denial already prevents every write; the dead "Reset password" button is accepted as a known wart. | Plan |
| Post-create landing | Keep Django's forced `_continue` | The readonly page is fully navigable — Close, Delete and breadcrumbs all work — so no override is warranted. | Plan |
| Test level | Unit **and** HTTP | Unit tests prove the predicate returns `False`; only an HTTP test proves the route is closed, and the finding is a route. | Plan |

## Scope

**In scope:**

- Object-scoped `has_change_permission` on `ProtectedUserAdmin`
- A fourth `guard_admin_integrity` branch refusing privilege gain on a non-admin row
- `clean_usable_password` on `ProtectedAdminUserCreationForm`
- Unit tests for all three, including the first test that proves a saver can actually be created
- The repository's first HTTP-level admin tests, in a new `ledger/tests/test_admin_http.py`

**Out of scope:**

- A bespoke saver-creation form — already delivered
- Re-litigating the single-admin invariant — enforced, tested, and preserved here
- Trimming `fieldsets`, overriding `response_add`, or removing the `usable_password` field
- Restricting the admin's edits to their *own* row
- Registering `Goal` / `Transaction` with the admin — inherited context, owned by S-03
- Any migration — no models change

## Architecture / Approach

Two layers, deliberately kept distinct because this project already draws that line for
deletion. The **admin permission layer** (`has_change_permission`) is the UI gate: Django
consults it with the object in `user_change_password` and in `_changeform_view`, but **without**
the object in `_add_view` and on the changelist — so denying change only for savers closes
impersonation and promotion through the UI while FR-001 and FR-004 keep working. The **model
signal layer** (`guard_admin_integrity` on `pre_save`) is the invariant: it refuses privilege
gain from any code path, and gates on the *transition* rather than the absolute flag value so
`sync_admin_account`'s legitimate bootstrap promotion is unaffected.

Tests mirror the split: unit tests pin the predicates with precise failure messages, HTTP tests
pin the real URLs so a future `get_urls` change or Django upgrade cannot silently reopen the
hole.

## Phases at a Glance

| Phase | What it delivers | Key risk |
| --- | --- | --- |
| 1. Close the impersonation route | `has_change_permission` override + unit tests | A blanket denial would break account creation — `_add_view` passes no object, so the `obj is None` delegation is load-bearing |
| 2. Make promotion an invariant | Fourth `guard_admin_integrity` branch + unit tests | Runs on the boot path; must not break `sync_admin_account`'s bootstrap adoption |
| 3. Refuse the unrecoverable hatch | `clean_usable_password` + form tests | Rejecting drops the key from `cleaned_data`, so the mixin adds two extra "required" errors — assert on the key, not the count |
| 4. Pin the routes | First HTTP-level tests in the repo | Pin `SECURE_SSL_REDIRECT=False` on the class so a developer running with `DJANGO_DEBUG=0` doesn't get a 301 on every request |

**Prerequisites:** F-02 (done). Local MariaDB 10.5 running via `docker compose up -d`, `.env`
sourced. No new dependencies.

**Estimated effort:** Small — roughly 20 lines of production code across two files, with the
bulk of the work in roughly 17 new tests across 4 phases.

## Open Risks & Assumptions

- **The bootstrap-compatibility argument is reasoned, not yet executed.**
  `sync_admin_account` adopts its row via `get_or_create(username__iexact=...)`, so
  `is_protected_admin(old)` should already be `True` when the flags flip and the new branch
  should never fire. `test_still_adopts_a_non_staff_row_at_first_boot` is the existing test that
  would catch it if that reasoning is wrong — phase 2 is not done until it is green.
- **The admin can still change their own password through the admin UI**, which creates drift
  from the environment file until the next `migrate` resets it. Judged acceptable: the env file
  remains the source of truth and no saver data is exposed. If that judgement is wrong, it
  becomes a follow-up, not a blocker.
- **Accepted UX wart:** a saver's readonly row still shows a "Reset password" button that
  returns 403. The owner chose this over a `get_fieldsets` override.
- **This slice's scope was arrived at adversarially** (see the frame's "How this scope was
  found"). Every fact carries a verified `file:line`, but both requirements came from owner
  challenge rather than the initial sweep — a further challenge breaking an assumption would be
  consistent with how this was built.
- **S-02 inherits a trap:** its implementer will wire `PasswordChangeForm` and may assume its
  old-password check closes the admin's door. It does not — `AdminPasswordChangeForm` has no
  `old_password` field. Phase 1 is what actually closes it. S-09 inherits the same narrowing
  decision for FR-004/FR-005.

## Success Criteria (Summary)

- An admin can create a saver, hand over the credentials, and that saver can sign in — proven
  by a test, for the first time.
- After handover the admin has exactly three powers over that account: see the username, delete
  it, and nothing else. Every other route returns 403.
- A saver cannot be promoted to staff or superuser from the admin UI, a shell, or any other
  code path — and the single-admin invariant and its existing tests remain untouched.
