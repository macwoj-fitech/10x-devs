# Saver Sign-In, Sign-Out and Password Change Implementation Plan

## Overview

Add the first saver-facing surface, covering FR-002 (sign-in) and FR-003 (own-password change) plus sign-out.

- Sign-in is at `/accounts/login/`.
- Sign-out is a POST-only control.
- Password change is at `/accounts/password-change/`.
- A minimal saver home at `/` shows the username, the sign-out form and a change-password link.
- Django's stock auth views supply the logic. The project supplies templates, URLs, settings and a saver-only guard.
- The admin is kept off every saver surface.

## Current State Analysis

- The only routes are `admin/` and `healthz` (`money_allocation/urls.py:18-19`). `/` is a 404.
- `TEMPLATES['DIRS'] = []` and there are no `.html` files in the repo (`money_allocation/settings.py:76-80`).
- `LOGIN_URL`, `LOGIN_REDIRECT_URL` and `LOGOUT_REDIRECT_URL` are unset. Django's defaults point at `/accounts/login/` and `/accounts/profile/`, and the second does not exist.
- Without project templates, stock `LogoutView` and `PasswordChangeView` would silently render admin-chrome `registration/*.html`. `LoginView` would raise `TemplateDoesNotExist`.
- The admin is an ordinary `auth.User` (`ledger/admin_identity.py:13-15`). It shares the session cookie with `/admin/` and would be accepted by a stock login form.
- `ProtectedUserAdmin` denies every admin-side change to savers (`ledger/admin.py:27-30`). After this change, a saver's own password change is the only path to a new saver password.

## Desired End State

- An anonymous visitor reaches `/accounts/login/` and nothing else. Every other saver URL redirects there.
- A saver signs in, lands on `/`, changes their own password (old password required, `AUTH_PASSWORD_VALIDATORS` applied, session kept), and signs out back to `/accounts/login/`.
- The admin cannot sign in through the saver form. An admin session reaching `/` or a password-change URL gets a 403.
- Every rendered page uses `ledger/...` templates, never `admin/...`.
- Verified by the new test module plus `scripts/test.sh`, `scripts/lint.sh`, `scripts/typecheck.sh` and `scripts/check.sh`.

### Key Discoveries:

- `LogoutView` accepts only POST (`django/contrib/auth/views.py:126`), so sign-out must be a CSRF-protected form.
- `PasswordChangeView.success_url` is `reverse_lazy("password_change_done")`, so that URL name must exist.
- `AuthenticationForm.confirm_login_allowed` is the hook to reject the admin with the generic `invalid_login` error (`forms.py:335-339`).
- Login's `last_login` save and `PasswordChangeForm.save()` pass `guard_admin_integrity` for savers.
- `sync_admin_account` reverts the admin's password at the next migrate. This is a further reason the admin must not use the saver password form.
- The pattern from `context/foundation/lessons.md` ("Enumerate what a reused framework surface grants beyond the requirement") applies. The stock views grant admin templates, unrouted redirect targets and admin-account access. All three are narrowed here.

## What We're NOT Doing

- Throttling, lockout, idle timeout or a changed session lifetime. Django defaults stay.
- CSS or `{% static %}`. Templates use browser defaults and share one near-empty `base.html`.
- A `logged_out` page (logout redirects to login).
- Signup, password reset, email, or a "remember me" option.
- Special handling of `/admin/` for signed-in savers. Django's `has_permission` stays as is. Known limitation: admin and saver share one session cookie, so use a private window or second browser for both.
- Goals, balances or any ledger content on `/`. S-03 replaces its body without changing routing or settings.
- Models, migrations, signals, or `QuerySet.update()` on users.

## Implementation Approach

Reuse the stock views with explicit `template_name=`, narrow them with a small `ledger` module, and keep all routes in a `ledger` URLconf included from the project URLconf.

Resolved upstream in `research.md`:

- URL `/accounts/login/`.
- Home at `/`.
- Admin blocked with a 403.
- Custom template names under `ledger/`.
- No throttling.
- No CSS.
- `/admin/` left alone.

Chosen in this plan:

- Sign-out is `/accounts/logout/`.
- Password change is `/accounts/password-change/`, with a done page at `/accounts/password-change/done/`.
- URL names are `login`, `logout`, `home`, `password_change` and `password_change_done`, with no namespace. The last one is required by the stock `success_url`.

## Phase 1: Saver-only access and settings

### Overview

Build the access rules first, so no view is ever written without them.

### Changes Required:

#### 1. Settings

**File**: `money_allocation/settings.py`

**Intent**: Point Django's auth redirects at the real saver routes instead of unrouted defaults.

**Contract**: `LOGIN_URL = '/accounts/login/'`, `LOGIN_REDIRECT_URL = '/'`, `LOGOUT_REDIRECT_URL = '/accounts/login/'`. Place them with the other auth settings, below `AUTH_PASSWORD_VALIDATORS`.

#### 2. Saver-only guard

**File**: `ledger/access.py` (new)

**Intent**: One shared check used by every saver view, because the admin session cookie is valid on saver URLs.

**Contract**: A `SaverRequiredMixin` for class-based views.

- Anonymous → `redirect_to_login`.
- `is_protected_admin(request.user)` → `PermissionDenied`.
- Otherwise the view proceeds.

#### 3. Admin-rejecting login form

**File**: `ledger/forms.py` (new)

**Intent**: Stop the admin signing in through the saver form without revealing that the account exists.

**Contract**: `SaverAuthenticationForm(AuthenticationForm)` overrides `confirm_login_allowed`. For `is_protected_admin(user)` it raises the same `ValidationError` (`invalid_login` code and message) as a wrong password. It must not log the admin in, so no `last_login` update.

### Success Criteria:

#### Automated Verification:

- Guard and form unit tests pass: `scripts/test.sh ledger.tests.test_saver_auth`
- Lint passes: `scripts/lint.sh`
- Type check passes: `scripts/typecheck.sh`
- Django system check passes: `scripts/check.sh`

#### Manual Verification:

- Reading the settings diff shows no other auth knob changed (no session, throttle or backend settings)

**Implementation Note**: After completing this phase and all automated verification passes, pause here for manual confirmation from the human that the manual testing was successful before proceeding to the next phase. Phase blocks use plain bullets — the corresponding `- [ ]` checkboxes for these items live in the `## Progress` section at the bottom of the plan.

---

## Phase 2: Views, URLs and templates

### Overview

Wire the saver surface and its first HTML layout.

### Changes Required:

#### 1. Views

**File**: `ledger/views.py` (new)

**Intent**: Stock auth views with explicit project templates, the guard applied, and a placeholder home.

**Contract**:

- `SaverLoginView(LoginView)` uses `SaverAuthenticationForm` and `template_name='ledger/auth/login.html'`.
- `SaverPasswordChangeView(SaverRequiredMixin, PasswordChangeView)` uses `template_name='ledger/auth/password_change.html'`.
- `SaverPasswordChangeDoneView(SaverRequiredMixin, PasswordChangeDoneView)` uses `template_name='ledger/auth/password_change_done.html'`.
- `HomeView(SaverRequiredMixin, TemplateView)` uses `template_name='ledger/home.html'`.
- Stock `LogoutView` is used as is. It is POST-only, redirects via `LOGOUT_REDIRECT_URL`, and renders no page. Any session may sign out, including the admin's.
- Order matters. The mixin must come before `PasswordChangeView` in the MRO, so the admin 403 fires before Django's `login_required`/form handling.

#### 2. URLs

**Files**: `ledger/urls.py` (new), `money_allocation/urls.py`

**Intent**: Keep saver routes in the app and include them at the project root.

**Contract**: Routes and names are as in the table below. The project URLconf adds `path('', include('ledger.urls'))` after `admin/` and `healthz`.

| Route | View | Name |
| --- | --- | --- |
| `/` | `HomeView` | `home` |
| `/accounts/login/` | `SaverLoginView` | `login` |
| `/accounts/logout/` | `LogoutView` | `logout` |
| `/accounts/password-change/` | `SaverPasswordChangeView` | `password_change` |
| `/accounts/password-change/done/` | `SaverPasswordChangeDoneView` | `password_change_done` |

#### 3. Templates

**Files**: `ledger/templates/ledger/base.html`, `ledger/templates/ledger/home.html`, `ledger/templates/ledger/auth/login.html`, `ledger/templates/ledger/auth/password_change.html`, `ledger/templates/ledger/auth/password_change_done.html` (all new)

**Intent**: A near-empty shared base with browser-default styling, so styling can be added later in one place. No `{% static %}`.

**Contract**:

- All pages extend `ledger/base.html`.
- The login form carries `{% csrf_token %}`, field errors, and a hidden `next` input.
- `home.html` shows the signed-in username, a sign-out `<form method="post" action="{% url 'logout' %}">` with a CSRF token, and a link to `{% url 'password_change' %}`.
- The password-change form shows the old/new/confirm fields with their errors.
- The done page links back to `{% url 'home' %}`.

### Success Criteria:

#### Automated Verification:

- Existing and new tests pass: `scripts/test.sh`
- Lint passes: `scripts/lint.sh`
- Type check passes: `scripts/typecheck.sh`
- System check passes: `scripts/check.sh`

#### Manual Verification:

- `/accounts/login/` renders a readable unstyled form in a browser
- Sign-in, the home page, sign-out and password change work end to end locally (private window if `/admin/` is also open)

**Implementation Note**: After completing this phase and all automated verification passes, pause here for manual confirmation from the human that the manual testing was successful before proceeding to the next phase. Phase blocks use plain bullets — the corresponding `- [ ]` checkboxes for these items live in the `## Progress` section at the bottom of the plan.

---

## Phase 3: Tests and verification

### Overview

Lock the behaviour with HTTP tests that follow the S-01 conventions.

### Changes Required:

#### 1. Saver auth HTTP tests

**File**: `ledger/tests/test_saver_auth.py` (new)

**Intent**: Cover every acceptance path from FR-002 and FR-003, plus the admin-block and template decisions.

**Contract**: Follow `ledger/tests/test_admin_http.py:21-35`:

- `TestCase` with `@override_settings(ADMIN_USERNAME, ADMIN_PASSWORD, SECURE_SSL_REDIRECT=False)`.
- `setUp` clears `User` and calls `sync_admin_account('default')`, then creates a saver.
- No `STORAGES` override is needed, since the templates use no static files.

Cases to cover:

- **Sign-in**
  - Valid credentials → 302 to `/` and an authenticated session.
  - Wrong password → 200 with no session, and the same error for an unknown username.
  - The admin's correct credentials → rejected with the same error, no session, and `last_login` unchanged.
- **`next` handling** — a valid local `next` is honoured and an external `next` is ignored.
- **Home guard** — anonymous → 302 to login. A saver → 200 showing the username. An admin session → 403.
- **Sign-out** — GET → 405. POST → 302 to `/accounts/login/` and the session ends. A sign-out form is present on `/`.
- **Password change**
  - Success: the old password is rejected afterwards, the new one authenticates, the current session survives and `/` still returns 200, and the response redirects to the done page.
  - Wrong old password, a weak new password (too short, common or numeric) and mismatched confirmation are each rejected, and the password is unchanged.
  - Anonymous → redirect to login.
  - An admin session → 403 and the admin password is unchanged.
- **Templates** — `assertTemplateUsed` for each `ledger/...` template, and `assertTemplateNotUsed('admin/base_site.html')` on login, home, password change and done.

### Success Criteria:

#### Automated Verification:

- Full suite passes on MariaDB 10.5: `scripts/test.sh`
- Lint passes: `scripts/lint.sh`
- Type check passes: `scripts/typecheck.sh`
- System check passes: `scripts/check.sh`
- The break-check (comment out the admin rejection in `SaverAuthenticationForm`) makes the admin-login test fail, and restoring it goes green again after deleting the stale `.pyc`

#### Manual Verification:

- Create a saver via `/admin/` and sign in as that saver at `/accounts/login/`
- Change the password, sign out, and sign in with the new password; the old one fails
- Admin credentials are rejected at `/accounts/login/`, and an admin session at `/` shows a 403
- Hand-check that nothing renders with admin chrome on any saver page

---

## Testing Strategy

### Unit Tests:

- `SaverAuthenticationForm` rejects the protected admin with the generic error.
- `SaverRequiredMixin` outcomes for anonymous, saver and admin users.

### Integration Tests:

- The full HTTP flow in Phase 3: sign-in, home, sign-out, password change, and the admin-block cases.

### Manual Testing Steps:

1. Run the app locally (`docker compose up -d`, source `.env`, `runserver`), create a saver at `/admin/`, and sign in at `/accounts/login/`.
2. Change the password and confirm the session stays signed in.
3. Sign out and confirm you land on the login page. Sign in with the new password.
4. Open `/` and `/accounts/password-change/` as the admin and confirm 403.

## Performance Considerations

None. Each request is a single session lookup plus one user fetch.

## Migration Notes

No schema change. Deploy via the normal push to `main`.

On production `CSRF_TRUSTED_ORIGINS` is already load-bearing for the admin login and covers these new POSTs. Secure cookies are off under `DEBUG`, so local runs do not reproduce the production cookie flags.

## References

- Related research: `context/changes/saver-sign-in-and-password-change/research.md`
- PRD: `context/foundation/prd.md` (FR-002, FR-003)
- Roadmap: `context/foundation/roadmap.md` (S-02)
- Pattern to follow: `ledger/tests/test_admin_http.py:21-35`

## Progress

> Convention: `- [ ]` pending, `- [x]` done. Append ` — <commit sha>` when a step lands. Do not rename step titles. See `references/progress-format.md`.

### Phase 1: Saver-only access and settings

#### Automated

- [x] 1.1 Guard and form unit tests pass: `scripts/test.sh ledger.tests.test_saver_auth` — c90333a
- [x] 1.2 Lint passes: `scripts/lint.sh` — c90333a
- [x] 1.3 Type check passes: `scripts/typecheck.sh` — c90333a
- [x] 1.4 Django system check passes: `scripts/check.sh` — c90333a

#### Manual

- [x] 1.5 Reading the settings diff shows no other auth knob changed (no session, throttle or backend settings) — c90333a

### Phase 2: Views, URLs and templates

#### Automated

- [x] 2.1 Existing and new tests pass: `scripts/test.sh` — 79dbff1
- [x] 2.2 Lint passes: `scripts/lint.sh` — 79dbff1
- [x] 2.3 Type check passes: `scripts/typecheck.sh` — 79dbff1
- [x] 2.4 System check passes: `scripts/check.sh` — 79dbff1

#### Manual

- [x] 2.5 `/accounts/login/` renders a readable unstyled form in a browser — 79dbff1
- [x] 2.6 Sign-in, the home page, sign-out and password change work end to end locally (private window if `/admin/` is also open) — 79dbff1

### Phase 3: Tests and verification

#### Automated

- [x] 3.1 Full suite passes on MariaDB 10.5: `scripts/test.sh` — bd5af3c
- [x] 3.2 Lint passes: `scripts/lint.sh` — bd5af3c
- [x] 3.3 Type check passes: `scripts/typecheck.sh` — bd5af3c
- [x] 3.4 System check passes: `scripts/check.sh` — bd5af3c
- [x] 3.5 The break-check (comment out the admin rejection in `SaverAuthenticationForm`) makes the admin-login test fail, and restoring it goes green again after deleting the stale `.pyc` — bd5af3c

#### Manual

- [x] 3.6 Create a saver via `/admin/` and sign in as that saver at `/accounts/login/` — bd5af3c
- [x] 3.7 Change the password, sign out, and sign in with the new password; the old one fails — bd5af3c
- [x] 3.8 Admin credentials are rejected at `/accounts/login/`, and an admin session at `/` shows a 403 — bd5af3c
- [x] 3.9 Hand-check that nothing renders with admin chrome on any saver page — bd5af3c
