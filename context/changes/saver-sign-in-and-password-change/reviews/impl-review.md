<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Saver Sign-In, Sign-Out and Password Change

- **Plan**: context/changes/saver-sign-in-and-password-change/plan.md
- **Scope**: Full plan
- **Reviewed phases**: 1, 2, 3
- **Date**: 2026-10-13
- **Verdict**: NEEDS ATTENTION
- **Findings**: 0 critical, 3 warnings, 6 observations

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| Plan Adherence | PASS |
| Scope Discipline | WARNING |
| Safety & Quality | WARNING |
| Architecture | PASS |
| Pattern Consistency | WARNING |
| Success Criteria | WARNING |

Automated criteria re-run: `scripts/verify.sh` passes lint, typecheck, check and test (62 tests). All manual rows 1.5, 2.5-2.6 and 3.6-3.9 are ticked and were confirmed by the user in-session.

## Findings

### F1 — No test protects the CSRF tokens on the forms

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Safety & Quality
- **Location**: ledger/tests/test_saver_auth.py (sign-out test around L202), ledger/templates/ledger/auth/*.html, ledger/templates/ledger/home.html
- **Detail**: The Django test client does not enforce CSRF, and the sign-out test only matches the form markup. Removing `{% csrf_token %}` from the login, logout or password-change template leaves every test green, which would break the forms in a browser and leave login CSRF open.
- **Fix**: Assert `csrfmiddlewaretoken` is present on login, home and password-change pages, or add one `Client(enforce_csrf_checks=True)` POST expecting 403.
- **Decision**: FIXED - token presence asserted on login, home and password change; strict-CSRF login POST returns 403

### F2 — The hidden `next` input on the login form is not tested

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Success Criteria
- **Location**: ledger/tests/test_saver_auth.py:152-164, ledger/templates/ledger/auth/login.html
- **Detail**: The `next` tests POST `next` directly. If the hidden input were dropped from `login.html`, the real round trip (anonymous visit, then login, then back to the page) would silently break and all tests would still pass.
- **Fix**: Add a GET of `/accounts/login/?next=/accounts/password-change/` that asserts the hidden input carries that value. Optionally add `//evil.example` as another external `next`.
- **Decision**: FIXED - GET asserts the hidden input; `//evil.example` added as an external `next` subtest

### F3 — Vacuous form-level `last_login` test

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Success Criteria
- **Location**: ledger/tests/test_saver_auth.py:56-60
- **Detail**: `test_form_rejecting_the_admin_leaves_last_login_unchanged` passes even with the protection removed, because only `login()` writes `last_login` and the form never calls it. The HTTP test at L143-145 is the real guard.
- **Fix**: Delete the form-level test and keep the HTTP one.
- **Decision**: FIXED - form-level test deleted

### F4 — Scope: tooling changes outside the plan

- **Severity**: 👁️ OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Scope Discipline
- **Location**: money_allocation/test_runner.py, scripts/verify.sh, AGENTS.md, context/foundation/lessons.md
- **Detail**: Added during Phase 2 to fix unreliable test checks (MD5 hasher in the test runner, `verify.sh`, docs). Accepted by the user and benign. `verify.sh` also omits `set -euo pipefail` unlike sibling scripts, and logs to the predictable fixed path `/tmp/10x-verify`.
- **Fix**: Add a one-line comment in `verify.sh` saying `set -e` is omitted on purpose, and optionally use `mktemp -d` for the log directory.
- **Decision**: FIXED - comment added; logs go to `mktemp -d` and are removed when all gates pass

### F5 — `SaverRequiredMixin` docstring states a false invariant

- **Severity**: 👁️ OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Pattern Consistency
- **Location**: ledger/access.py:10-11
- **Detail**: The docstring says the mixin must precede the stock view so the 403 fires before `login_required`. The admin is authenticated, so `login_required` passes either way. Order only affects whether `csrf_protect` or the 403 runs first.
- **Fix**: Reword the docstring so nobody relies on an invariant that does not exist.
- **Decision**: FIXED - docstring reworded

### F6 — Saver pages are cacheable after sign-out

- **Severity**: 👁️ OBSERVATION
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Safety & Quality
- **Location**: ledger/access.py:14
- **Detail**: Only `LoginView` carries `never_cache`. Once these pages show balances (S-03), the back button or bfcache could show the previous saver's page after logout.
- **Fix A ⭐ Recommended**: Apply `never_cache` in `SaverRequiredMixin.dispatch`.
  - Strength: One place covers every current and future saver view.
  - Tradeoff: Disables browser caching of these pages, which is the intent.
  - Confidence: HIGH — standard Django decorator, no other behaviour change.
  - Blind spot: None significant.
- **Fix B**: Defer to S-03, when balances first appear.
  - Strength: Keeps this change within the plan.
  - Tradeoff: Easy to forget; nothing sensitive is shown today beyond the username.
  - Confidence: MEDIUM — depends on S-03 remembering it.
  - Blind spot: No reminder exists in the roadmap.
- **Decision**: FIXED - Fix A; `add_never_cache_headers` in `SaverRequiredMixin.dispatch`, with a test

### F7 — Plan test gaps and duplicated test setup

- **Severity**: 👁️ OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Pattern Consistency
- **Location**: ledger/tests/test_saver_auth.py:15, L25-41, L90-98
- **Detail**: `assertTemplateUsed` is never called for `ledger/base.html`, and anonymous GET on password change and on the done page is untested. `SAVER_PASSWORD` and `SAVER_USERNAME` duplicate constants in `test_admin_http.py`, and `setUp` is repeated in three classes.
- **Fix**: Add the missing assertions, then share the constants and `setUp` between the test modules.
- **Decision**: FIXED - base.html and anonymous-GET assertions added; constants imported and `setUp` moved into a shared `SaverTestCase`

### F8 — Password rules only appear after a rejection

- **Severity**: 👁️ OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Pattern Consistency
- **Location**: ledger/templates/ledger/auth/password_change.html:12-16
- **Detail**: `field.help_text` is not rendered, so the validator rules are hidden until a submission fails.
- **Fix**: Render `{{ field.help_text|safe }}` for the new-password field (Django's own help text is trusted HTML).
- **Decision**: FIXED - help text rendered per field (wrapper changed from `<p>` to `<div>` so the rules list is valid HTML), with a test

### F9 — Hard-coded auth URLs

- **Severity**: 👁️ OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Pattern Consistency
- **Location**: money_allocation/settings.py:140-142, ledger/tests/test_saver_auth.py:60-66
- **Detail**: `LOGIN_URL` and the redirect settings are hard-coded paths. Django accepts the URL names `'login'` and `'home'`, which would avoid drift if the `accounts/` prefix changes. The plan specified the literal paths, so this is not drift.
- **Fix**: Optional. Switch the settings to the URL names, or leave as planned.
- **Decision**: SKIPPED - left as planned by the user
