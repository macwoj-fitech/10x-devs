---
date: 2026-10-09T15:26:17+02:00
researcher: Maciej Wojtyś
git_commit: e1283e44132c5d510aacaac2b793218c8d71e860
branch: saver-sign-in-and-password-change
repository: 10xdevs
topic: "What exists today that S-02 (saver sign-in, sign-out, own-password change) builds on or collides with?"
tags: [research, codebase, auth, django, templates, admin-identity, S-02]
status: complete
last_updated: 2026-10-09
last_updated_by: Maciej Wojtyś
---

# Research: What exists today that S-02 builds on or collides with?

**Date**: 2026-10-09T15:26:17+02:00
**Researcher**: Maciej Wojtyś
**Git Commit**: e1283e44132c5d510aacaac2b793218c8d71e860 (working tree has uncommitted changes under `.github/`; none under inspected app code)
**Branch**: saver-sign-in-and-password-change
**Repository**: 10xdevs

## Research Question

For change `saver-sign-in-and-password-change` (roadmap S-02; PRD FR-002, FR-003, plus sign-out): what auth, session, template and URL infrastructure exists, what do Django 5.2's stock auth views supply, and which prior decisions or hazards must the plan honor?

## Summary

- **Nothing saver-facing exists.** The only routes are `admin/` and `healthz` (`money_allocation/urls.py:18-19`); no `.html` files and `TEMPLATES['DIRS'] = []` (`settings.py:79`); `ledger/models.py` is empty.
- **Django supplies the auth logic.** In installed Django 5.2.17, `LoginView`, `LogoutView`, `PasswordChangeView` and `PasswordChangeDoneView` cover sign-in, sign-out, and old-password-checked password change with `AUTH_PASSWORD_VALIDATORS` applied and the current session kept. No built-in throttling or lockout exists in `django/contrib/auth/`.
- **Settings gap.** `LOGIN_URL`, `LOGIN_REDIRECT_URL`, `LOGOUT_REDIRECT_URL` are not set in `settings.py` (grep, this file only), so Django defaults apply: `/accounts/login/`, `/accounts/profile/`, `None` (`global_settings.py:532-536`). Neither default target exists as a route.
- **Template hazard.** With no project templates, `PasswordChangeView`, `PasswordChangeDoneView` and `LogoutView` would silently resolve to `django.contrib.admin`'s `registration/*.html`, which extend `admin/base_site.html` (admin chrome). `LoginView` would instead fail: admin ships no `registration/login.html` (its login is `admin/login.html`).
- **Admin identity interacts with the slice.** Login runs `update_last_login`, which calls `user.save(update_fields=["last_login"])` (`auth/models.py:24`) and therefore fires `guard_admin_integrity` (`admin_identity.py:32-57`); for both the admin and an ordinary saver this save passes the guard's checks. The admin account is a normal `User`, so a saver login page would also admit it unless the plan decides otherwise.

## Detailed Findings

### Current routes, settings and templates

- Routes: `admin/` and `healthz` only (`money_allocation/urls.py:18-19`). `/` is unrouted (404), recorded in `context/foundation/infrastructure.md` (per the prior-decisions sweep; not re-read here).
- Middleware order includes `SessionMiddleware`, `CsrfViewMiddleware`, `AuthenticationMiddleware`, `MessageMiddleware` (`settings.py:66-70`).
- `TEMPLATES`: `DIRS: []`, `APP_DIRS: True` (`settings.py:79-80`). Context processors include `request`, `auth`, `messages` (per the code sweep, `settings.py:82-86`).
- `AUTHENTICATION_BACKENDS`, `LOGIN_URL`, `LOGIN_REDIRECT_URL`, `LOGOUT_REDIRECT_URL`, `SESSION_COOKIE_AGE`, `SESSION_ENGINE`: not set in `settings.py` (grep this file); defaults are `ModelBackend`, `/accounts/login/`, `/accounts/profile/`, `None`, two weeks, DB sessions (`global_settings.py:486,503,532-536`).
- Only when `not DEBUG`: `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SECURE_CONTENT_TYPE_NOSNIFF` are on (`settings.py:189-191`); `CSRF_TRUSTED_ORIGINS` comes from env (`settings.py:48`). `SECURE_PROXY_SSL_HEADER` is deliberately unset and W004/W008 are accepted (roadmap "Parked"; `settings.py:183` comment).
- `AUTH_PASSWORD_VALIDATORS`: four validators (UserAttributeSimilarity, MinimumLength, CommonPassword, Numeric) per the code sweep (`settings.py:126-138`).
- Built-in admin remains the only auth-aware UI; its login is `/admin/login/`, gated by `has_permission` = `is_active and is_staff` (`django/contrib/admin/sites.py:202-206`).

### Stock Django views (installed 5.2.17, `.venv/.../django/contrib/auth/`)

- `LoginView`: template `registration/login.html` (`views.py:72`); `redirect_authenticated_user=False` default (`views.py:75`); `next` validated with `url_has_allowed_host_and_scheme` (`views.py:45-55`); `@csrf_protect` (`views.py:78-79`).
- `AuthenticationForm`: unknown user and wrong password raise the same `invalid_login` error (`forms.py:335-339`), so this path does not enumerate usernames; inactive users are rejected (`forms.py:369-375`, `backends.py:91-95`).
- `LogoutView`: `http_method_names = ["post", "options"]` (`views.py:126`) — a plain link (GET) cannot sign out; the control must be a POST form with a CSRF token. Redirects to `next_page`, else `LOGOUT_REDIRECT_URL`, else the current path (`views.py:143-152`); template `registration/logged_out.html` (`views.py:127`).
- `PasswordChangeView`: `@login_required` (`views.py:362-364`), validates old password (`forms.py:554-561`), applies `AUTH_PASSWORD_VALIDATORS` via `validate_password_for_user` (`forms.py:524`, `forms.py:143-152`), calls `update_session_auth_hash` so the current session survives (`views.py:372-374`); `success_url` is `reverse_lazy("password_change_done")` (`views.py:357`) — a URL name the project must define; templates `registration/password_change_form.html` / `password_change_done.html` (`views.py:359`, `views.py:384`).
- No throttling, lockout or rate-limit code under `django/contrib/auth/` (search of that package only).

### Template resolution with no project templates

- Loader order: filesystem (`DIRS`) then app directories (`django/template/engine.py:37-41`).
- `django/contrib/admin/templates/registration/` contains `logged_out.html`, `password_change_form.html`, `password_change_done.html` (and the `password_reset_*` set), each extending `admin/base_site.html` (grep of that directory). There is no `registration/login.html` there; admin login is `admin/login.html` (`sites.py:445`).
- Consequence (inference from the above): without a project template, a saver on the stock password-change or logout page would see admin-styled pages; sign-in would raise `TemplateDoesNotExist`. The first project templates also have to avoid depending on `admin/` base templates, since the roadmap flags this as "the first HTML layout in a repository that currently has none".

### Admin identity: what a saver login surface touches

- Admin is a plain `auth.User` identified by username (`admin_identity.py:13-15`), forced `is_staff`, `is_superuser`, `is_active` by `sync_admin_account` (`admin_identity.py:154-157` per code sweep).
- `pre_save` guard `guard_admin_integrity` (`admin_identity.py:32-57`): for the admin row it requires staff+superuser+active and an unchanged reserved name; for any other row it blocks staff/superuser promotion. Login's `last_login` save and `PasswordChangeForm.save()` keep those fields unchanged, so they pass for the admin and for savers (reasoning from the guard's branches; not exercised by a test run).
- `sync_admin_account` re-sets the admin password to the env value whenever `check_password` fails (`admin_identity.py`, `if not user.check_password(password): user.set_password(password)`); it runs post-migrate. Any password the admin changed through a saver-facing form would therefore be reverted at the next `migrate` (deploy). Whether the admin may use saver pages at all is undecided.
- Admin-site constraints from S-01 stay in force: `ProtectedUserAdmin.has_change_permission` denies every non-admin object (`ledger/admin.py:27-30`), so after S-02 the saver's own password change is the only path to a new saver password.

### Test conventions to follow

- DB tests use `django.test.TestCase`, `SimpleTestCase` for pure logic, `@override_settings` (incl. `ADMIN_USERNAME`, `ADMIN_PASSWORD`, and `STORAGES=PLAIN_STORAGES` to avoid the staticfiles manifest) (`ledger/tests/test_admin_http.py:14-17,26-32`, `ledger/tests/test_admin_identity.py:33-34`, `ledger/tests/test_money.py:7`).
- HTTP tests use `self.client`, `force_login`, `reverse()`; setUp clears `User` and calls `sync_admin_account('default')` (`test_admin_http.py:26-35`).
- `SafeDiscoverRunner` refuses non-local DB hosts (`money_allocation/test_runner.py`); tests run via `scripts/test.sh` (source `.env`, then `manage.py test`).
- Under `CompressedManifestStaticFilesStorage` (`settings.py:169-170`) a template that uses `{% static %}` will fail in tests unless `STORAGES` is overridden or `collectstatic` has run — inference from the existing `PLAIN_STORAGES` override and the manifest backend; not exercised here.

## Code References

- `money_allocation/urls.py:18-19` - the only two routes
- `money_allocation/settings.py:63-71` - middleware stack
- `money_allocation/settings.py:76-80` - `TEMPLATES` (`DIRS` empty, `APP_DIRS` on)
- `money_allocation/settings.py:189-195` - production-only cookie and SSL settings
- `ledger/admin_identity.py:13-15,32-57` - `is_protected_admin`, `guard_admin_integrity`
- `ledger/admin.py:27-30` - `has_change_permission` override
- `django/contrib/auth/views.py` (installed 5.2.17) `:72,:126,:143-152,:357-374` - view defaults
- `django/contrib/auth/models.py:24` - `update_last_login` save
- `django/conf/global_settings.py:532-536` - `LOGIN_URL` and redirect defaults
- `django/contrib/admin/templates/registration/*.html` - admin templates that stock views would pick up

## Architecture Insights

- The project follows "framework supplies the logic, project narrows it" (S-01 narrowed `UserAdmin`). The lesson in `context/foundation/lessons.md` ("Enumerate what a reused framework surface grants beyond the requirement") applies directly: the stock auth views grant, beyond the requirement, admin-chrome templates, default redirect targets (`/accounts/login/`, `/accounts/profile/`) the project has not routed, and admin-account access through the saver login.
- All settings come from `os.environ` only (AGENTS.md); no config file path is available for new auth knobs.
- Lesson on weak signal receivers is relevant only if S-02 adds signals.

## Historical Context (from prior changes)

Claims below are from the prior-decisions sweep and were not all re-read line by line; anchors are the files named.

- `context/foundation/prd.md` FR-002, FR-003 and "Access Control": sign-in is username+password only; a saver may change their own password; no reset, no email, no signup; unauthenticated visitors reach the sign-in screen and nothing else. FR-003's Socrates note states the reason: otherwise the admin keeps working credentials for every ledger.
- `context/foundation/roadmap.md` S-02: "The real work is not the auth logic — Django supplies it — but the first HTML layout in a repository that currently has none." Unknowns: none recorded.
- `context/archive/2026-10-02-admin-creates-saver-account/` (S-01) — supported: savers are created unprivileged, with a usable password enforced (`ledger/admin.py:20-26`); admin-side change/reset of savers is denied. Review F1 (guard covers `Model.save()` only) is relevant if S-02 uses `QuerySet.update()`.
- `context/archive/2026-09-30-admin-credential-bootstrap/plan.md` — `AUTH_PASSWORD_VALIDATORS` are form-level only; `set_password()` does not consult them, so S-02's form must be the enforcement point (stock `PasswordChangeForm` is).
- `context/foundation/infrastructure.md` — TLS terminates at the proxy; app sees HTTP; `CSRF_TRUSTED_ORIGINS` is load-bearing for POSTs (admin login already depends on it). Secure cookies are off in `DEBUG`, so local runs do not reproduce the production cookie flags.

## Related Research

None in `context/changes/**/research.md` or `context/archive/**/research.md` that covers sign-in (the only existing `research.md` is `context/archive/2026-10-07-auto-deploy-on-merge/research.md`, about deployment).

## Open Questions

Product/design choices for `/10x-plan` (not decided here):

1. **URL namespace and settings.** **Resolved 2026-10-09 (user): saver sign-in lives at `/accounts/login/`**, which equals Django's `LOGIN_URL` default (`global_settings.py:532`). `LOGIN_REDIRECT_URL` / `LOGOUT_REDIRECT_URL` are settled in item 2. Still for the plan: the paths for sign-out and password change.
2. **Post-sign-in landing.** **Resolved 2026-10-09 (user): option A — a minimal saver home at `/`** (placeholder page showing the signed-in username, the sign-out POST form and a change-password link), guarded by the shared saver-only check (anonymous → redirect to `/accounts/login/`, admin session → 403). `LOGIN_REDIRECT_URL = '/'`; `LOGOUT_REDIRECT_URL = '/accounts/login/'` (so no `logged_out` page is needed). The login template renders a hidden `next` field and the stock validated-`next` behaviour is accepted. S-03 later replaces the body of `/` with the goals list without changing routing or settings.
3. **Admin on the saver surface.** **Resolved 2026-10-09 (user): block; the admin signs in only via `/admin/`, and an admin session reaching a saver page gets a 403.** Implication for the plan: the saver login form must reject `is_protected_admin(user)` (same generic `invalid_login` error), and every saver view needs a shared saver-only guard that raises `PermissionDenied` for the admin, because the session cookie is shared with `/admin/`.
4. **Stock `registration/*` templates vs project templates.** **Resolved 2026-10-09 (user): option B — project templates under the `ledger` app with custom names, wired through explicit `template_name=` in the URLconf/views** (e.g. `ledger/templates/ledger/auth/login.html`), not shadowing the stock `registration/*` names. Implication for the plan: every auth view (login, password change, password change done, and logout if it renders a page) must set `template_name` explicitly, and a test should assert the rendered template is the project's, never an `admin/` one.
5. **Brute-force protection / session lifetime / idle timeout.** **Resolved 2026-10-09 (user): out of scope; Django defaults are left unchanged** (no throttle or lockout, two-week DB session, no idle timeout).
6. **Static assets in the first templates.** **Resolved 2026-10-09 (user): option A — no CSS in S-02.** Templates use browser defaults and no `{% static %}`, so no test `STORAGES` override or `collectstatic` dependency is introduced. All auth templates still extend one shared `base.html` (near-empty), so styling can be added later in one place; styling is deferred to a later change.
7. **Admin-site `/admin/` access for signed-in savers.** **Resolved 2026-10-09 (user): do nothing** — rely on Django's `has_permission` (`sites.py:202-206`), which redirects a signed-in non-staff saver to the admin login; no extra test or code in S-02. Known limitation: admin and saver share one session cookie, so both cannot be signed in simultaneously in one browser profile (use a private window or a second browser).
