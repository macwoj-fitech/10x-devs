# Admin Credential Bootstrap — Plan Brief

> Full plan: `context/changes/admin-credential-bootstrap/plan.md`

## What & Why

The product has no route to a first account: the PRD removes self-service signup entirely, so every
saver account is created by an admin — and today that admin exists only because someone ran
`createsuperuser` by hand on the server. This change makes the admin identity arrive from operator
configuration, refuses to boot without it, and protects it from deletion. It is roadmap **F-02**, and
it unlocks S-01 (admin creates saver accounts) and S-09 (admin lists and deletes savers).

## Starting Point

Configuration is already environment-only and already fails loudly — `_env()` in
`money_allocation/settings.py:23-27` guards the secret key and all five database variables with no
fallback. What is missing is any first-party app (`INSTALLED_APPS` is six `django.contrib` entries),
any test (the repo has zero), and any concept of an admin beyond a `macwoj` superuser row that was
typed in interactively on FROG and in the local Docker database. The admin UI is Django's built-in
admin site, which today will happily delete that row.

## Desired End State

Starting the app anywhere — gunicorn, `manage.py`, CI, tests — requires two new variables or the
process refuses to start. Running `migrate` leaves exactly one admin account matching the configured
username, with the configured password, whether or not one already existed. Deleting that account
fails through the admin site, through application code, and through the shell. Creating a saver with
the admin's username fails validation.

## Key Decisions Made

| Decision | Choice | Why (1 sentence) | Source |
| --- | --- | --- | --- |
| Code home | F-01's `ledger` app | Domain code belongs in a first-party app, not the project package. | Plan |
| Row materialization | `post_migrate` receiver | Runs *after* tables exist, unlike `AppConfig.ready()`, which would break the first `migrate` on an empty database. | Plan |
| Password semantics | Re-sync when it differs | Makes the environment authoritative, so rotation is an env edit plus a deploy. | Plan |
| Existing `macwoj` row | Adopt by username | A live account already exists in both databases; creating a second would be worse than useless. | Plan |
| Reserved username | Shared predicate, enforced at creation | Attached to the admin add form now so the rule has a live caller, and imported by S-01 rather than re-derived. | Plan |
| Deletion guard | `pre_delete` **and** `has_delete_permission` | The signal is the guarantee across all routes; the admin hook is the comprehensible message. | Plan |
| Boot refusal scope | Everywhere, including tests and CI | One configuration contract, no environment-specific exemptions. | Plan |
| `AUTH_USER_MODEL` | Stay on built-in `auth.User` | The PRD closes every path that would force a swap, and 18 migrations are already applied against production rows. | Plan |

## Scope

**In scope:** two required env variables across all three environment surfaces; the `ledger` app
package; a create-or-adopt `post_migrate` receiver with password sync; a reserved-username
validator wired into the admin add form; a two-layer deletion guard; the repo's first tests;
adoption on the live server.

**Out of scope:** custom user model; validating the operator's password against
`AUTH_PASSWORD_VALIDATORS`; the saver-creation form (S-01); mypy/ruff config (F-01); registering any
domain model with the admin site; password reset; deploy automation (S-10).

## Architecture / Approach

One module, `ledger/admin_identity.py`, is the single place that knows which account is special. It
exposes the predicate, the reconciliation function, and the validator; `ledger/apps.py` wires the
receivers in `ready()`; `ledger/admin.py` supplies the admin-site refusal. Everything that must treat
the admin differently consults that one module, so a future feature has one obvious thing to look at
rather than three scattered checks to rediscover.

## Phases at a Glance

| Phase | What it delivers | Key risk |
| --- | --- | --- |
| 1. Configuration contract | Two required variables; `.env.example`, CI and settings updated together | Splitting the surfaces across commits turns CI red and stops the VPS booting |
| 2. Reconciliation on `post_migrate` | The `ledger` app and the create-or-adopt receiver | `post_migrate` also fires during test DB setup, so the admin pre-exists in every test |
| 3. Identity protection | Reserved-username validator plus the deletion guard | The admin hook alone would leave shell and ORM deletes unguarded |
| 4. Live adoption | FROG running on operator-supplied credentials | Env file must be written *before* the code that requires it is deployed |

**Prerequisites:** the `ledger` app package must exist — F-01 creates it too, so whichever change
lands first creates it and the other builds on it. No other dependency; F-02 no longer waits on F-01
for the identity model.

**Estimated effort:** small — four phases, roughly six repository files plus one operational file,
and no schema migration.

## Open Risks & Assumptions

- **Phase 1 is a breaking boot change.** The moment it merges, any shell or host without the two new
  variables fails to start. That is the requirement working as intended, but it makes Phase 4
  mandatory rather than optional cleanup.
- **F-01 overlap.** Both changes create the `ledger` app. Whichever lands second must not re-run
  `startapp`.
- **MariaDB collation is case-insensitive** (`utf8mb4_general_ci`), so `macwoj` and `MacWoj` already
  collide at the unique index; the reserved-username comparison matches that rather than Django's
  case-sensitive default.
- **A future password-reset feature must exclude the configured admin**, or a reset would survive
  only until the next deploy re-synced it from the environment.
- **Assumption:** the current `macwoj` password is known and can be written into
  `/etc/money-allocation.env`. If it is not, the row is adopted and its password rotated to whatever
  the env file says — recoverable either way.

## Success Criteria (Summary)

- A host missing either variable refuses to start, naming the variable — demonstrated on FROG.
- `migrate` run twice leaves exactly one admin account, and the live server keeps `macwoj` rather
  than gaining a second admin.
- The admin account cannot be deleted from the admin site, from a queryset, or from the shell, while
  an ordinary saver still can.
