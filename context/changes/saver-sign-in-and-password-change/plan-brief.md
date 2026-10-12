# Saver Sign-In, Sign-Out and Password Change — Plan Brief

> Full plan: `context/changes/saver-sign-in-and-password-change/plan.md`
> Research: `context/changes/saver-sign-in-and-password-change/research.md`

## What & Why

Savers need to sign in with a username and password, sign out, and change their own password (FR-002, FR-003). The password change matters because without it the admin keeps working credentials for every saver's ledger, which contradicts the privacy guardrail. Django supplies the auth logic. The real work is the repo's first HTML layout and keeping the admin off the saver surface.

## Starting Point

There are no saver routes or templates. Only `admin/` and `healthz` exist, and `ledger` has no views. Stock auth views would render admin-styled pages or fail, and the admin account would be accepted by a saver login form.

## Desired End State

An anonymous visitor reaches only `/accounts/login/`. A saver signs in, lands on a minimal home page at `/`, can change their password (session kept) and can sign out. The admin cannot use any of it and gets a 403 on saver pages.

## Key Decisions Made

| Decision | Choice | Why | Source |
| --- | --- | --- | --- |
| Sign-in URL | `/accounts/login/` | Matches Django's `LOGIN_URL` default | Research |
| Post-sign-in landing | Minimal home at `/`; logout → login | S-03 replaces the body without changing routing | Research |
| Admin on saver surface | Login rejects the admin; admin session gets a 403 | The session cookie is shared with `/admin/` | Research |
| Templates | Project templates under `ledger/` with explicit `template_name=` | Avoids admin-chrome `registration/*` fallthrough | Research |
| Throttling / session lifetime | Django defaults, out of scope | Closed population, demo data | Research |
| CSS | None; shared near-empty `base.html` | No static/test-storage dependency | Research |
| `/admin/` for savers | Left to Django's `has_permission` | Nothing extra to build | Research |
| Sign-out and password-change paths | `/accounts/logout/`, `/accounts/password-change/` (+ `done/`) | Matches the `/accounts/` namespace | Plan |
| Route layout | `ledger/urls.py` included at project root, unnamespaced names | The stock `success_url` needs `password_change_done` | Plan |
| Post-change page | Project done page | Keeps stock flow, no messages UI needed | Plan |

## Scope

**In scope:**
- Settings redirects.
- A saver-only guard and an admin-rejecting login form.
- Login, logout, home, password change and done views, with templates.
- HTTP tests.

**Out of scope:**
- Throttling, session changes, CSS, signup or reset.
- Goals or balances on `/`.
- Special handling of `/admin/`.

## Architecture / Approach

Stock `LoginView`, `LogoutView`, `PasswordChangeView` and `PasswordChangeDoneView` run behind a small `ledger` layer.

- A `SaverRequiredMixin` (anonymous → login, admin → 403) guards the home and password pages.
- A `SaverAuthenticationForm` rejects the admin with the generic error.
- All templates extend one `ledger/base.html`.

## Phases at a Glance

| Phase | What it delivers | Key risk |
| --- | --- | --- |
| 1. Access and settings | Redirect settings, guard mixin, admin-rejecting form | Guard must run before stock `login_required` in the MRO |
| 2. Views, URLs, templates | Working saver surface and first HTML layout | A route falling back to admin templates |
| 3. Tests and verification | Full HTTP coverage plus a break-check | Stale `.pyc` after the break-check restore |

**Prerequisites:** S-01 done.
**Estimated effort:** about 3 short phases, one session each at most.

## Open Risks & Assumptions

- The admin and a saver cannot be signed in simultaneously in one browser profile (shared cookie), which is accepted.
- No brute-force protection, which is accepted for the closed population.
- Local runs do not reproduce production's secure-cookie flags.

## Success Criteria (Summary)

- A saver can sign in, change their password and sign out. The old password stops working.
- The admin is rejected at the saver login and gets a 403 on saver pages.
- No saver page renders with admin chrome, and the full suite plus lint, typecheck and check pass.
