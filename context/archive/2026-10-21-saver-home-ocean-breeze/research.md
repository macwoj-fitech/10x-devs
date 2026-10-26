---
date: 2026-10-21T15:41:28+02:00
researcher: Maciej Wojtyś
git_commit: 43a0570c50fbb353b131f50597cddb04ae1cfe20
branch: main
repository: macwoj-fitech/10xdevs
topic: "Saver home page in Ocean Breeze theme"
tags: [research, codebase, home, css, design-tokens, static-files, ui]
status: complete
last_updated: 2026-10-21
last_updated_by: Maciej Wojtyś
last_updated_note: "User decisions applied: tokens = marked approximation; mobile screenshot dropped (PRD non-goal stands)."
---

# Research: Saver home page in Ocean Breeze theme

**Date**: 2026-10-21T15:41:28+02:00
**Researcher**: Maciej Wojtyś
**Git Commit**: 43a0570c50fbb353b131f50597cddb04ae1cfe20
**Branch**: main
**Repository**: macwoj-fitech/10xdevs

## Research Question

Restyle the saver home page (`/`, [home.html](../../../ledger/templates/ledger/home.html)) in an Ocean Breeze theme, introducing a minimal design-system contract: plain CSS variables plus a few classes, no Tailwind and no Node. Scope comes from [change.md](./change.md).

## Summary

- **No styling layer exists.** No CSS file, no stylesheet link, no `{% load static %}` in the project's own templates. [base.html](../../../ledger/templates/ledger/base.html) has no `<link>`. `ledger/static/` does not exist. The only CSS in the repo is third-party (`staticfiles/admin`). Introducing the contract is greenfield work.
- **Current styling is inline and minimal.** The home page carries 7 `style=` attributes across 3 lines (`home.html:18`, `:20`, `:36`). The change notes say "3 inline styles"; that undercounts. Forms, buttons and table cells have no classes.
- **Tests pin the markup.** Several assertions match exact bare tags (`<td>Holiday</td>`, `<button type="submit">Delete</button>`, the logout `<form>` string). Styling must come from CSS selectors and wrapper classes, not from new attributes on `<td>`, `<button>` or `<form>`, or those tests break.
- **Manifest static storage is a real risk.** Production storage is whitenoise's manifest storage with strict lookups. Adding `{% static 'ledger/theme.css' %}` without a manifest entry raises `ValueError` at render time. The manifest is gitignored and CI never runs `collectstatic`. The plan must resolve this before any template change lands.
- **The PRD non-goal stands.** Per your decision, the mobile screenshot clause is dropped. The PRD's "No mobile-optimized interface" (PRD line 278, roadmap line 427) remains in force, so no responsive work is in scope.
- **Ocean Breeze token values are approximated.** The tweakcn preset page renders client-side, so its values could not be read. Per your decision, the values are a marked approximation until you paste the real ones.

## Detailed Findings

### Current home page markup

- `home.html` extends `ledger/base.html`. The goals table is at [home.html:18](../../../ledger/templates/ledger/home.html), with `style="table-layout: fixed; width: 100%;"`.
- Header row at [home.html:20](../../../ledger/templates/ledger/home.html): five `<th style="text-align: left;">` cells (one with an extra `width: 10em` on Delete).
- Delete cell at [home.html:36](../../../ledger/templates/ledger/home.html): `<a>Delete</a>` for deletable goals, or `<span style="color: gray;">Goal not empty</span>`.
- Forms and buttons are bare: `Sign out` ([home.html:9](../../../ledger/templates/ledger/home.html)), `Apply` (`:42`, `:60`), `Create goal` (`:74`). Forms have no classes. Sections are an `<h1>Goals</h1>` (`:13`), a movements form (`:15`), an entries form (`:50`) and a create-goal form (`:64`).
- Two forms set `onsubmit` to disable the submit button. That behaviour must survive any restyle.
- Source for the bare-markup finding: grep of `<button|<form|<input|<label|<table|<td>` over `home.html`, plus `base.html` read in full.

### Base template and static setup

- [base.html](../../../ledger/templates/ledger/base.html) has `<head>`, a `<title>` block, and a `content` block in `<body>`. No stylesheet, no `{% load static %}`.
- [settings.py:169-176](../../../money_allocation/settings.py) sets `STORAGES['staticfiles']` to `whitenoise.storage.CompressedManifestStaticFilesStorage`. `STATIC_URL='static/'` and `STATIC_ROOT=BASE_DIR/'staticfiles'`. `WhiteNoiseMiddleware` is installed.
- Django 5.2.17 `ManifestStaticFilesMixin` ([storage.py:457, 511-519](../../../.venv/lib/python3.12/site-packages/django/contrib/staticfiles/storage.py)): `manifest_strict = True`, so `stored_name` raises `ValueError("Missing staticfiles manifest entry ...")` for a name absent from the manifest. Whitenoise may override `manifest_strict` via `WHITENOISE_MANIFEST_STRICT` (whitenoise `storage.py:72-74`); that setting is not defined in `settings.py`.
- The local manifest `staticfiles/staticfiles.json` lists 127 paths, none under `ledger/` (checked by JSON parse). It is gitignored ([.gitignore:6](../../../.gitignore)).
- [scripts/vps_deploy.sh:73](../../../scripts/vps_deploy.sh) runs `collectstatic --noinput`, so production is covered.
- [.github/workflows/tests.yml](../../../.github/workflows/tests.yml) runs ruff, mypy, `check --deploy` and tests. It has no `collectstatic` step (grep for `collectstatic` returned nothing there).
- Inference (not yet run): in a fresh CI checkout the manifest is absent. Any `{% static %}` call then fails under strict lookup, and the home-page tests would error. Locally the same failure appears for any new CSS path until `collectstatic` runs. Verifying this with a minimal `{% static %}` render is a plan-phase task.

### Test constraints on markup

Exact-match assertions a restyle must keep:

- `<td>Holiday</td>`, `<td>12.50</td>`, `<td>Car</td>`, `<td>3.00</td>` in [test_home_goals.py:47-50, 61-62, 72](../../../ledger/tests/test_home_goals.py). Also `<td>17.50</td>`, `<td>2.00</td>` in [test_home_movements.py:53-54](../../../ledger/tests/test_home_movements.py). Adding attributes to `<td>` breaks these.
- `assertNotContains '<b>x</b>'` in [test_home_goals.py:114](../../../ledger/tests/test_home_goals.py) (escaping test).
- Exact hidden input `<input type="hidden" name="next" value="{target}">` in [test_saver_auth.py:155](../../../ledger/tests/test_saver_auth.py).
- Exact logout form string `<form method="post" action="{% url 'logout' %}">` in [test_saver_auth.py:198](../../../ledger/tests/test_saver_auth.py).
- `assertNotContains '<button type="submit">Delete</button>'` on the zero-balance refusal page in [test_goal_deletion.py:155](../../../ledger/tests/test_goal_deletion.py). Keep the semantics if the button changes.
- Text assertions: `Total: 0.00`, `You have no goals yet.`, `Goal not empty`, `Add interest/fee`, `Only goals with a zero balance can be deleted`, `It cannot be undone`.

Source: grep of `assertContains|assertNotContains` across `ledger/tests/*.py`. Scope: this inspected test set, not an exhaustive audit of every test.

### Forms

- [forms.py](../../../ledger/forms.py) adds `aria-label` only to the Select and NumberInput widgets of `MovementsForm` (about lines 42–56). Other fields use Django default rendering with no classes.
- Consequence: field styling needs CSS selectors on form elements, or small template changes that add `class` attributes to inputs and labels. Adding a class to an `<input>` does not break the exact-string assertions above.

### Reference screenshot

[Zrzut ekranu z 2026-10-21 15-30-13.png](../../../ui-screenshoots/Zrzut%20ekranu%20z%202026-10-21%2015-30-13.png) shows the unstyled page: "Signed in as test.", a Sign out button, a Change password link, a goals table with one goal and a Total line, the "Add interest/fee" form and the "Create a goal" form. Desktop only.

### Ocean Breeze token source

- Attempted tweakcn `https://tweakcn.com/themes/ocean-breeze` (several fetches). The page returns 200, but the preset is rendered client-side. The static HTML carries tweakcn's default theme bootstrap, not the Ocean Breeze values.
- Outcome: token values will be an approximation, marked as such in `ocean-breeze-tokens.md` (this change folder). Replace with the real values when available.

## Code References

- `ledger/templates/ledger/home.html:9` - Sign out bare form and button
- `ledger/templates/ledger/home.html:13` - `<h1>Goals</h1>`
- `ledger/templates/ledger/home.html:18` - goals table with inline `style` attribute
- `ledger/templates/ledger/home.html:20` - five `<th style="text-align: left;">` cells
- `ledger/templates/ledger/home.html:36` - Delete link or `<span style="color: gray;">`
- `ledger/templates/ledger/home.html:42, 60, 74` - bare Apply and Create goal buttons
- `ledger/templates/ledger/base.html:3-9` - head, title block, body content block; no stylesheet link
- `ledger/forms.py:42-56` - `MovementsForm` widgets with `aria-label`; no CSS classes
- `money_allocation/settings.py:169-176` - manifest static storage
- `scripts/vps_deploy.sh:73` - `collectstatic --noinput` on deploy
- `.github/workflows/tests.yml` - no `collectstatic` step
- `.gitignore:6` - `staticfiles/` ignored
- `ledger/tests/test_home_goals.py:47-50, 61-62, 72, 114` - `<td>` and escaping assertions
- `ledger/tests/test_home_movements.py:53-54` - `<td>` assertions
- `ledger/tests/test_saver_auth.py:155, 198` - hidden input and logout form exact strings
- `ledger/tests/test_goal_deletion.py:155` - delete button exact string

## Architecture Insights

- The app is server-rendered Django with no front-end build. Keeping plain CSS in `ledger/static/ledger/` matches the stack and the "no new dependency" constraint in change.md.
- Static assets go through whitenoise with hashed names. Any new CSS file must be reachable through the manifest in every environment that renders templates.
- Tests lock the HTML structure. The restyle works through CSS selectors and wrapper classes, not through structural rewrites of table cells.

## Historical Context (from prior changes)

- `context/changes/saver-home-ocean-breeze/change.md` - the change scope. Its "3 inline styles" count is contradicted: the source has 7 `style=` attributes on 3 lines. Its "desktop + one mobile screenshot" clause is superseded by your decision (the PRD non-goal stands, so no mobile screenshot).
- `context/archive/2026-10-09-saver-sign-in-and-password-change/research.md` - prior research on the same auth and home templates, a format reference for this document.
- `context/foundation/lessons.md` - no entry applies directly to CSS or static files. Relevant general priors: verify non-deterministic wiring before relying on it, and trust only the verify script's VERDICT line.

## Related Research

- `context/archive/2026-10-09-saver-sign-in-and-password-change/research.md` (format reference; not on the same topic)

## Open Questions

- **Ocean Breeze token values** are approximated by decision. Replace with the real preset values when available; the plan should flag which tokens are provisional.
- **Manifest storage under tests and CI** is an inference from source. It needs a minimal run (render a `{% static %}` in the test environment with a fresh manifest) before the plan commits to a fix. Candidate fixes: add `collectstatic` to the test path, or set `WHITENOISE_MANIFEST_STRICT` for tests only. The plan decides.
- **change.md** is corrected: the mobile screenshot is removed (PRD non-goal stands) and the inline-style count is 7 attributes on 3 lines.
