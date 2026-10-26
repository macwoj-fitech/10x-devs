# Saver home page in Ocean Breeze theme Implementation Plan

## Overview

Restyle the saver home page (`/`) in an Ocean Breeze theme by introducing a minimal design-system contract: plain CSS custom properties (tokens), a few component classes, and no new dependency (no Tailwind, no Node). Static-file handling is made safe under tests and CI first, so a stylesheet reference cannot break the test run. A DEBUG-only kitchen-sink page shows the view in all seven states, and a UI rule in AGENTS.md keeps later agents on the contract.

## Current State Analysis

- **No styling layer exists.** No CSS file, no `{% static %}` use in project templates. [base.html:3-9](../../../ledger/templates/ledger/base.html) has no stylesheet link and no `{% load static %}`. `ledger/static/` does not exist.
- **Inline styles only on the goals table.** [home.html:18](../../../ledger/templates/ledger/home.html) (`table-layout: fixed; width: 100%`), [home.html:20](../../../ledger/templates/ledger/home.html) (five `<th style="text-align: left;">`, one with `width: 10em`), and [home.html:36](../../../ledger/templates/ledger/home.html) (`<span style="color: gray;">`). Seven `style=` attributes on three lines. Forms and buttons are bare (Sign out `:9`, Apply `:42`, `:60`, Create goal `:74`).
- **Tests pin the markup.** Exact strings the restyle must keep: `<td>Holiday</td>` and related cells ([test_home_goals.py:47-50, 61-62, 72](../../../ledger/tests/test_home_goals.py), [test_home_movements.py:53-54](../../../ledger/tests/test_home_movements.py)); hidden `next` input ([test_saver_auth.py:155](../../../ledger/tests/test_saver_auth.py)); logout `<form method="post" action=...>` ([test_saver_auth.py:198](../../../ledger/tests/test_saver_auth.py)); a `NotContains` on the refusal-page `<button type="submit">Delete</button>` ([test_goal_deletion.py:155](../../../ledger/tests/test_goal_deletion.py)).
- **Static storage is manifest-strict in production and tests.** [settings.py:169-176](../../../money_allocation/settings.py) uses `CompressedManifestStaticFilesStorage`. Verified in this session: under `DEBUG=False`, `{% static 'ledger/theme.css' %}` for a name absent from the manifest raises `ValueError: Missing staticfiles manifest entry`. Under `DEBUG=True` the lookup falls back to the unhashed path (Django `ManifestFilesMixin.url`, [storage.py:171-173](../../../.venv/lib/python3.12/site-packages/django/contrib/staticfiles/storage.py)). The test runner forces `DEBUG=False`.
- **CI never builds the manifest.** [.github/workflows/tests.yml:88-91](../../../.github/workflows/tests.yml) runs `migrate`, then `test`, with no `collectstatic`. [scripts/vps_deploy.sh:73](../../../scripts/vps_deploy.sh) runs `collectstatic --noinput`, so production is covered; the test path is not.
- **Test-runner precedent.** [test_runner.py](../../../money_allocation/test_runner.py) already overrides settings in `SafeDiscoverRunner` (fast password hasher). A storage override would follow the same pattern.
- **Canonical test and verify entry points.** [scripts/test.sh](../../../scripts/test.sh) sources `.env` and runs `manage.py test`; [scripts/verify.sh](../../../scripts/verify.sh) runs lint, typecheck, check, test and hooks-test and ends with a VERDICT line.
- **AGENTS.md has no 10x-cli block.** The `BEGIN/END @przeprogramowani/10x-cli` markers are in the session instruction, not in [AGENTS.md](../../../AGENTS.md). The UI rule is therefore a new section; it does not need to sit inside a managed block.
- **Ocean Breeze values are approximated.** The tweakcn preset renders client-side and could not be read. Values are recorded as provisional until the user supplies the real ones.

### Key Discoveries:

- Tests assert exact tag strings. Styling must come from CSS selectors and wrapper classes, not new attributes on `<td>`, `<button>` or `<form>`.
- A `NotContains` assertion passes vacuously if its target string changes. Adding a class to the refusal-page Delete button would weaken [test_goal_deletion.py:155](../../../ledger/tests/test_goal_deletion.py), so that button is left alone.
- Local `runserver` runs with `DEBUG=True`, so a stylesheet typo is silent there. The test run with `DEBUG=False` plus a built manifest is the only automated place a typo can fail.
- `base.html` is shared. Login, password-change and goal-delete pages inherit the new stylesheet automatically.

## Desired End State

- `/` renders with `ledger/theme.css` (tokens) and `ledger/components.css` (classes), with no `style=` attributes in `home.html`.
- Test runs (locally via `scripts/test.sh`, and in CI) build the static manifest first. A misspelled stylesheet path fails the test run.
- `/ui/kitchen-sink/` renders the home view's components in all seven states when `DEBUG=True` and returns 404 otherwise. A desktop screenshot is saved in the change folder.
- AGENTS.md has a UI section that tells agents to use tokens and component classes and to use the kitchen sink for review.
- Verification: `scripts/test.sh` passes with no changes to existing test files, and `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`.

**How to verify the end state:** run `scripts/verify.sh`; open `/` and `/ui/kitchen-sink/` under `runserver`; compare the desktop screenshot against the reference in `ui-screenshoots/`.

## What We're NOT Doing

- Mobile or responsive layout. The PRD non-goal "No mobile-optimized interface" stands; the screenshot is desktop only.
- Dark mode. The app has none; the token layer leaves room for it but no dark tokens are defined.
- Restyling login, password-change or goal-delete pages individually. They inherit `base.html` and are not audited separately; their rendering is checked, not redesigned.
- Tailwind, shadcn, Node tooling, or any new dependency.
- A component catalogue beyond the components this view uses (button, card, field, table, header, plus error and muted text).
- Final Ocean Breeze values. Provisional values are used until the user supplies the real preset values.
- Changing any model, view logic, form behaviour, or the `onsubmit` submit-disabling on the two forms.
- Adding a `collectstatic` run to the deploy path. `vps_deploy.sh` already runs it.

## Implementation Approach

Five phases, ordered so the test gate is trustworthy before any stylesheet reference lands:

1. Make the test path build the manifest (CI and `scripts/test.sh`), so later template changes are checked automatically.
2. Add the token stylesheet and link it from `base.html`. Prove the gate: a deliberately misspelled path must fail the test run.
3. Add component classes and move the home page's seven inline styles into them, without touching tested element attributes.
4. Add the DEBUG-gated kitchen-sink page covering the seven states, with a test and a screenshot.
5. Add the AGENTS.md UI rule and run the full verify gate.

**Decision: static tests run `collectstatic` first (option B).** This is the only option that fails the test run on a stylesheet typo. Tests keep production storage behaviour; the cost is one extra CI step and one `collectstatic` run after each CSS edit.

**Decision: kitchen sink is a DEBUG-gated route at `/ui/kitchen-sink/`.** It renders the real templates and CSS with fixture data, so the review evidence matches the app. It returns 404 when `DEBUG` is off.

**Decision: system font stack.** No font file or external request, so no new static path to break.

**Seven states as applied to this view** (per the 10x-ui definition):

| State | Treatment |
| --- | --- |
| default | goals table, forms, card and header in their rest state |
| hover | buttons and table rows, token-driven |
| focus-visible | every control, using a `--ring` token, not the browser default |
| disabled | submit buttons with `:disabled`, still readable |
| error | Django form errors and the "Goal not empty" / refusal text, using the `destructive` token plus text |
| empty | "You have no goals yet." as a real empty state |
| loading | N/A: the page is server-rendered with no async data; the only pending state (submit disabled) is covered by *disabled* |

## Critical Implementation Details

- **Order matters in test runs.** `collectstatic --noinput` must run before the test step in both CI and `scripts/test.sh`. Without it, the first `{% static %}` render in a test fails.
- **Forced-state classes for the kitchen sink.** A static page cannot show `:hover` or `:focus-visible`. Components expose matching demo classes (`.is-hover`, `.is-focus`, `.is-disabled`) that apply the same rules as the pseudo-classes; the kitchen-sink page uses only these demo classes, never the real pseudo-classes.

## Phase 1: Static pipeline gate

### Overview

Make the test path build the static manifest in CI and locally, before any template references a stylesheet.

### Changes Required:

#### 1. CI test job

**File**: `.github/workflows/tests.yml`

**Intent**: Build the static manifest before the test step so the test run uses the same storage path as production.

**Contract**: New step `uv run python manage.py collectstatic --noinput`, placed after `Run migrations` and before `Run tests`, using the same environment as the test step.

#### 2. Local test script

**File**: `scripts/test.sh`

**Intent**: Local runs match CI by collecting static files before tests. Extra arguments still go only to the test command.

**Contract**: The `.env` sourcing is unchanged. `uv run python manage.py collectstatic --noinput` runs before `uv run python manage.py test "$@"`.

### Success Criteria:

#### Automated Verification:

- `scripts/test.sh` passes with `staticfiles/` absent beforehand
- `.github/workflows/tests.yml` runs `collectstatic` before the test step

#### Manual Verification:

- A pushed branch's CI run shows the `collectstatic` step green before `Run tests`

**Implementation Note**: pause for manual confirmation before Phase 2.

---

## Phase 2: Token block and base stylesheet

### Overview

Introduce the token set and link it from the shared base template. Prove the gate catches a bad path.

### Changes Required:

#### 1. Token stylesheet

**File**: `ledger/static/ledger/theme.css` (new)

**Intent**: Define the design tokens as CSS custom properties, using approximated Ocean Breeze values marked provisional, and the system font stack.

**Contract**: Only a `:root` block of custom properties plus a minimal `body` rule that uses them. Token names: `--primary`, `--surface`, `--border`, `--muted`, `--destructive`, `--ring`, `--radius`, `--space-1` to `--space-4`, `--font-sans`. No selectors for components (those belong in Phase 3).

#### 2. Token record

**File**: `context/changes/saver-home-ocean-breeze/ocean-breeze-tokens.md` (new)

**Intent**: Record the raw approximated values, their source, and which are provisional, so the user can replace them when real values are available.

**Contract**: One table: token → value → source → status (`provisional`). It lists every custom property defined in `theme.css`.

#### 3. Base template

**File**: `ledger/templates/ledger/base.html`

**Intent**: Load the static helper and link the token stylesheet in `<head>`, so every page inherits it.

**Contract**: `{% load static %}` at the top; `<link rel="stylesheet" href="{% static 'ledger/theme.css' %}">` in `<head>` after the title.

### Success Criteria:

#### Automated Verification:

- `scripts/test.sh` passes with the `theme.css` link present
- Gate proof: with the link temporarily misspelled (`theme.cs`), `scripts/test.sh` fails with `Missing staticfiles manifest entry`; after reverting, it passes
- `ocean-breeze-tokens.md` lists every custom property in `theme.css` and marks each `provisional`

#### Manual Verification:

- Under `runserver`, `theme.css` loads (200 in the browser network panel) and the page background and font come from the tokens

**Implementation Note**: pause for manual confirmation before Phase 3.

---

## Phase 3: Components and home restyle

### Overview

Add component classes and remove the home page's seven inline styles, without changing any element the tests assert on.

### Changes Required:

#### 1. Component stylesheet

**File**: `ledger/static/ledger/components.css` (new)

**Intent**: Style the components this view uses, built only from tokens, with rest, hover, focus-visible and disabled states for each control.

**Contract**: Classes: `.page-header`, `.card`, `.data-table` (replaces the table's inline `table-layout`/`width`), `.col-action` (replaces the Delete `th` width), `.muted` (replaces `color: gray`), `.error`, `.btn`, `.field`. Element selectors style `th`, `td`, `button`, `input`, `select`, `label` inside those wrappers. Demo classes `.is-hover`, `.is-focus`, `.is-disabled` mirror the pseudo-class rules (see Critical Implementation Details).

#### 2. Base template

**File**: `ledger/templates/ledger/base.html`

**Intent**: Link the component stylesheet after the token stylesheet.

**Contract**: One added `<link>` after `theme.css`; no other change.

#### 3. Home template

**File**: `ledger/templates/ledger/home.html`

**Intent**: Move the seven inline styles at lines 18, 20 and 36 into classes; wrap the sections in cards and the heading in the header class; add classes to inputs and labels where needed.

**Contract**: Remove every `style=` attribute. Add classes only to `<table>`, `<th>`, `<span>`, `<div>`, `<h1>`, `<input>`, `<select>`, `<label>`. Do not add attributes to `<td>`, `<button>` or `<form>`, and do not change the Delete element on the refusal page. Do not change the `onsubmit` handlers.

### Success Criteria:

#### Automated Verification:

- `scripts/test.sh` passes; the test changes are the header assertion in `ledger/tests/test_home_movements.py`, which now checks header labels and order only (amended: the `<th>` styles were removed, see Phase 3 contract), and the matching error-copy string in `ledger/tests/test_home_movements.py` and `ledger/tests/test_goal_isolation.py` (amended: see the copy addendum below)
- `grep -c 'style=' ledger/templates/ledger/home.html` returns 0

#### Manual Verification:

- The home page at desktop width shows the token colours, card and table styling, matching the structure of the reference screenshot
- The Apply and Create goal buttons still disable on submit
- Login, password-change and goal-delete pages still render correctly with the new base stylesheet

**Implementation Note**: pause for manual confirmation before Phase 4.

#### Addendum (implementation review, 2026-10-26)

Changes made during implementation and reviewed in [reviews/impl-review.md](reviews/impl-review.md). These extend the Phase 3 contract; they do not change the Overview or NOT Doing list.

- **Error copy (F1, kept)**: the form error in [views.py](../../../ledger/views.py) for an entry with no Deposit/Withdraw option changed from "Enter a deposit or withdrawal amount." to "First pick Deposit/Withdraw option and enter a positive amount." (commit 3cd7215). The matching string is updated in `test_home_movements.py` and `test_goal_isolation.py`. The kitchen-sink Error state shows the same copy. This is copy only; the validation logic is unchanged.
- **Muted token (F2)**: `--muted` changed from `#64748b` to `#5f6b7d` so muted text on `--surface` reaches 5.07:1 (WCAG AA for normal text). The token record is updated to match.
- **Links and Sign out (F3)**: `a` now takes `--primary`. The `.btn` class from the contract is now defined and applied to the Sign out button, which sits outside `.card` and so would otherwise get no button styling. `.btn` shares the base and hover rules with `.card button`.

---

## Phase 4: Kitchen-sink page

### Overview

A DEBUG-only page showing the home view's components in all seven states, used as review evidence.

### Changes Required:

#### 1. Kitchen-sink view

**File**: `ledger/views.py`

**Intent**: Render the kitchen-sink template with fixture data; refuse to serve it unless `DEBUG` is on.

**Contract**: A function view that raises `Http404` when `settings.DEBUG` is false. No database access, no login required (fixtures only, nothing user-specific).

#### 2. Route

**File**: the project URL configuration (`money_allocation/urls.py` or the ledger URL module, whichever already includes the ledger routes)

**Intent**: Expose the view at `/ui/kitchen-sink/`.

**Contract**: One path named `kitchen-sink`.

#### 3. Kitchen-sink template

**File**: `ledger/templates/ledger/kitchen_sink.html` (new)

**Intent**: One section per state from the seven-state table, each showing the relevant components. Loading is shown as N/A with its reason.

**Contract**: Extends `ledger/base.html`. Each state is a heading. Components use the demo classes for hover, focus and disabled. The loading section contains the text "N/A: server-rendered page, no async loading."

#### 4. Test

**File**: `ledger/tests/test_kitchen_sink.py` (new)

**Intent**: Lock the DEBUG gate and the state coverage.

**Contract**: With DEBUG forced off, the route returns 404. With `override_settings(DEBUG=True)`, it returns 200 and contains all seven state headings.

### Success Criteria:

#### Automated Verification:

- `ledger/tests/test_kitchen_sink.py` passes (404 with DEBUG off, 200 with DEBUG on, seven state headings present)
- `scripts/test.sh` passes

#### Manual Verification:

- At desktop width, every cell of the seven-state matrix is either shown or marked N/A with a reason
- Tabbing through the kitchen-sink page shows a visible focus ring on every control
- A desktop screenshot is saved to `context/changes/saver-home-ocean-breeze/screenshots/kitchen-sink-desktop.png`

**Implementation Note**: pause for manual confirmation before Phase 5.

---

## Phase 5: Rule and verification

### Overview

Leave a rule for the next agent and run the full gate.

### Changes Required:

#### 1. Agent rules

**File**: `AGENTS.md`

**Intent**: Tell future agents where the tokens and components live, to avoid inline styles and per-page overrides, and where to review the UI.

**Contract**: One new `## UI` section placed before `## Where to look next`. It names `theme.css`, `components.css`, the no-`style=` rule, the kitchen-sink route, and the desktop-only screenshot policy. No other lines change.

### Success Criteria:

#### Automated Verification:

- `AGENTS.md` gains exactly one new `## UI` section and no other changed lines (checked via `git diff`)
- `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- The user confirms the provisional tokens, or supplies the real Ocean Breeze values for replacement

**Implementation Note**: after this phase and manual confirmation, the change is ready for `/10x-impl-review`.

---

## Testing Strategy

### Unit Tests:

- Kitchen-sink gate: 404 with DEBUG off, 200 with DEBUG on, seven state headings present.
- Existing suite passes unchanged, including the exact-string assertions listed under Current State Analysis.

### Integration Tests:

- The static gate: a misspelled stylesheet path fails the test run (proven in Phase 2).

### Manual Testing Steps:

1. Run `scripts/verify.sh` and check for the VERDICT line.
2. Start `runserver`, open `/`, check DevTools for `theme.css` and `components.css` loading with 200.
3. Submit the Apply and Create goal forms and confirm the submit button disables.
4. Open `/ui/kitchen-sink/` at desktop width and check each state cell and the focus ring.
5. Open the login and goal-delete pages and confirm they still render.

## Performance Considerations

None expected. Two small static CSS files, served by whitenoise with compression.

## Migration Notes

No database migration. Production already runs `collectstatic` on deploy ([vps_deploy.sh:73](../../../scripts/vps_deploy.sh)), so the new CSS is published on the next deploy. The CI `collectstatic` step added in Phase 1 also gates deploys, because the deploy workflow waits for CI.

## References

- Related research: `context/changes/saver-home-ocean-breeze/research.md`
- Change scope: `context/changes/saver-home-ocean-breeze/change.md`
- Seven-state definition: `.github/skills/10x-ui/SKILL.md` (Definition of done)
- Test-runner precedent: [test_runner.py](../../../money_allocation/test_runner.py)
- Similar test pattern: `ledger/tests/test_home_goals.py`

## Progress

> Convention: `- [ ]` pending, `- [x]` done. Append ` — <commit sha>` when a step lands. Do not rename step titles. See `references/progress-format.md`.

### Phase 1: Static pipeline gate

#### Automated

- [x] 1.1 `scripts/test.sh` passes with `staticfiles/` absent beforehand — 07205ff
- [x] 1.2 `.github/workflows/tests.yml` runs `collectstatic` before the test step — 07205ff

#### Manual

- [x] 1.3 A pushed branch's CI run shows the `collectstatic` step green before `Run tests`

### Phase 2: Token block and base stylesheet

#### Automated

- [x] 2.1 `scripts/test.sh` passes with the `theme.css` link present — ba019d1
- [x] 2.2 Gate proof: misspelled link fails with `Missing staticfiles manifest entry`; reverted passes — ba019d1
- [x] 2.3 `ocean-breeze-tokens.md` lists every custom property in `theme.css`, each marked `provisional` — ba019d1

#### Manual

- [x] 2.4 `theme.css` loads (200) under `runserver` and the page background and font come from the tokens — ba019d1

### Phase 3: Components and home restyle

#### Automated

- [x] 3.1 `scripts/test.sh` passes; the test changes are the header assertion in `ledger/tests/test_home_movements.py`, which checks header labels and order only, and the error-copy string in `ledger/tests/test_home_movements.py` and `ledger/tests/test_goal_isolation.py` (copy addendum below) — 3cd7215
- [x] 3.2 `grep -c 'style=' ledger/templates/ledger/home.html` returns 0 — 3cd7215

#### Manual

- [x] 3.3 Home page at desktop width shows token colours, card and table styling, matching the reference structure — 3cd7215
- [x] 3.4 Apply and Create goal buttons still disable on submit (double-click is blocked; the grey state is not visible because the response replaces the page at once) — 3cd7215
- [x] 3.5 Login, password-change and goal-delete pages still render with the new base stylesheet — 3cd7215

### Phase 4: Kitchen-sink page

#### Automated

- [x] 4.1 `ledger/tests/test_kitchen_sink.py` passes (404 with DEBUG off, 200 with DEBUG on, seven headings) — f891bd4
- [x] 4.2 `scripts/test.sh` passes — f891bd4

#### Manual

- [x] 4.3 Every cell of the seven-state matrix at desktop width is shown or marked N/A with a reason — f891bd4
- [x] 4.4 Tabbing through the kitchen-sink page shows a visible focus ring on every control — f891bd4
- [x] 4.5 Desktop screenshot saved to `context/changes/saver-home-ocean-breeze/screenshots/kitchen-sink-desktop.png` — f891bd4

### Phase 5: Rule and verification

#### Automated

- [x] 5.1 `AGENTS.md` gains exactly one new `## UI` section and no other changed lines — 2eb144a
- [x] 5.2 `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED` — 2eb144a

#### Manual

- [x] 5.3 User confirms the provisional tokens or supplies the real Ocean Breeze values — 2eb144a