# Saver home page in Ocean Breeze theme — Plan Brief

> Full plan: `context/changes/saver-home-ocean-breeze/plan.md`
> Research: `context/changes/saver-home-ocean-breeze/research.md`

## What & Why

Give the saver home page (`/`) a consistent Ocean Breeze look by introducing a small design-system contract: CSS custom properties for tokens and a few component classes. No new dependency, no Node, no Tailwind. The change also makes stylesheet mistakes fail the test run, so a typo in a stylesheet path cannot reach production unnoticed.

## Starting Point

The app has no styling layer. `base.html` has no stylesheet link, and the home page carries seven inline `style=` attributes on three lines (table layout, column widths, and a gray "Goal not empty" span). Its tests assert exact tag strings, so markup changes are constrained.

## Desired End State

- `/` is styled from `ledger/theme.css` and `ledger/components.css`, with no `style=` attributes in `home.html`.
- `scripts/test.sh` and CI build the static manifest before tests, so a misspelled stylesheet path fails the test run.
- `/ui/kitchen-sink/` shows the home view's components in all seven states (DEBUG only) and serves as review evidence, with a desktop screenshot.
- AGENTS.md has a UI section telling future agents to use tokens and component classes.

## Key Decisions Made

| Decision | Choice | Why (1 sentence) | Source |
| --- | --- | --- | --- |
| Styling approach | Plain CSS variables and classes | No Tailwind, Node or new dependency for a single view | Research |
| Static files in tests | `collectstatic` before tests (CI and `scripts/test.sh`) | Only option that fails the test run on a stylesheet typo | Plan |
| Token values | Approximated Ocean Breeze values, marked provisional | The tweakcn preset renders client-side and could not be read | Research |
| Fonts | System font stack | No font file or external request, so no new static path to break | Plan |
| Kitchen sink | DEBUG-gated route at `/ui/kitchen-sink/`, 404 otherwise | Renders the real CSS and templates without shipping a demo page | Plan |
| Screenshot scope | Desktop only | PRD non-goal: no mobile-optimized interface | Research / PRD |
| Tested markup | Restyle via selectors and wrapper classes only | Existing tests assert exact `<td>`, `<button>` and `<form>` strings | Research |
| Agent rule | New `## UI` section in AGENTS.md | Keeps the next agent on the contract without a second rules file | Plan |

## Scope

**In scope:** token stylesheet, component stylesheet, `base.html` link, home template restyle (seven inline styles removed), kitchen-sink route, template and test, CI and `scripts/test.sh` `collectstatic` step, AGENTS.md UI section, token record.

**Out of scope:** mobile or responsive layout, dark mode, restyling login/password/delete pages individually (they inherit the base stylesheet), Tailwind/shadcn/Node, final Ocean Breeze values (until the user supplies them), model, view logic or form behaviour changes, a deploy-path change (`vps_deploy.sh` already runs `collectstatic`).

## Architecture / Approach

`base.html` loads `theme.css` (tokens on `:root`) and then `components.css` (classes built only from tokens). `home.html` swaps inline styles for classes on wrappers and on `table`, `th`, `span`, `h1`, `input` and `label`; it never adds attributes to `td`, `button` or `form`. Tests run `collectstatic` first, so `{% static %}` resolves through the manifest exactly as in production. The kitchen-sink page reuses the same templates and stylesheets with fixture data; hover, focus and disabled states are shown with demo classes because a static page cannot trigger pseudo-classes.

## Phases at a Glance

| Phase | What it delivers | Key risk |
| --- | --- | --- |
| 1. Static pipeline gate | `collectstatic` before tests in CI and `scripts/test.sh` | CI env differs from local, so the step may need the same variables |
| 2. Token block and base stylesheet | `theme.css`, token record, link in `base.html` | Gate proof must show a misspelled path fails the run |
| 3. Components and home restyle | `components.css`, seven inline styles removed | Breaking an exact-string assertion on tested elements |
| 4. Kitchen-sink page | DEBUG-gated route, seven-state page, test, screenshot | Route location must match the existing URL module |
| 5. Rule and verification | AGENTS.md UI section, full `verify.sh` gate | Provisional tokens may need replacing after review |

**Prerequisites:** Phase 1 must land before any stylesheet reference. Real Ocean Breeze values from the user are welcome but not blocking.
**Estimated effort:** ~2–3 sessions across 5 phases, each ending in a manual check.

## Open Risks & Assumptions

- Ocean Breeze token values are approximations until the user pastes the real preset; visual fidelity is provisional.
- `collectstatic` in CI assumes the step can run with the same environment as the test step; Phase 1 verifies this on a pushed branch.
- The kitchen-sink URL and the URL module location are working choices, confirmed when Phase 4 starts.
- Desktop-only scope means mobile users will see the existing responsive behaviour, unchanged.

## Success Criteria (Summary)

- A misspelled stylesheet path fails `scripts/test.sh` and CI before deploy.
- The home page shows the Ocean Breeze tokens with no inline styles, and every existing test still passes unchanged.
- `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`, and the kitchen sink covers all seven states.
