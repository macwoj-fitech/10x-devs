<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Saver home page in Ocean Breeze theme

- **Plan**: [plan.md](../plan.md)
- **Scope**: Full plan
- **Reviewed phases**: 1, 2, 3, 4, 5
- **Date**: 2026-10-26
- **Verdict**: APPROVED
- **Findings**: [0 critical] [2 warnings] [2 observations]

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| Plan Adherence | PASS |
| Scope Discipline | WARNING |
| Safety & Quality | WARNING |
| Architecture | PASS |
| Pattern Consistency | PASS |
| Success Criteria | PASS |

Automated gate: `scripts/verify.sh` returned `VERDICT: ALL GATES PASSED` (exit 0) before triage. The gate was run again after the triage fixes; see Triage outcome below.

## Findings

### F1 — Error copy changed outside the plan's scope

- **Severity**: ⚠️ WARNING
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Scope Discipline
- **Location**: [views.py:116](../../../../ledger/views.py), [test_home_movements.py:135](../../../../ledger/tests/test_home_movements.py), [test_home_movements.py:166](../../../../ledger/tests/test_home_movements.py), [test_goal_isolation.py:76](../../../../ledger/tests/test_goal_isolation.py)
- **Detail**: The plan's NOT Doing list excludes changes to view logic and form behaviour. Progress 3.1 says the only test change is the header assertion. Commit 3cd7215 changed the error text from "Enter a deposit or withdrawal amount." to "First pick Deposit/Withdraw option and enter a positive amount." in `views.py` and in three test assertions. The kitchen-sink Error state hard-codes the new copy, so it drifts if the copy changes again.
- **Fix A ⭐ Recommended**: Keep the new copy and document it as a plan addendum.
  - Strength: The copy is clearer than the original, and the change is already tested and live.
  - Tradeoff: The plan becomes a little less strict about what Phase 3 covers.
  - Confidence: HIGH — the change is copy only; the validation logic is untouched.
  - Blind spot: The kitchen-sink copy is still duplicated in the template.
- **Fix B**: Revert the copy and move it to a follow-up.
  - Strength: Keeps scope discipline strict.
  - Tradeoff: Reverts working, tested code and needs another change later.
  - Confidence: MEDIUM — depends on whether the copy was intentional, which the commit does not say.
  - Blind spot: Not checked whether the author wanted the wording.
- **Decision**: ACCEPTED — Fix A (keep and document). The author confirmed the change stays. Plan addendum added under Phase 3 (see the Addendum in the plan).

### F2 — Muted text fails WCAG AA contrast on the live home page

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Safety & Quality
- **Location**: [theme.css](../../../../ledger/static/ledger/theme.css) `--muted`
- **Detail**: `--muted` `#64748b` on `--surface` `#f0f9ff` is 4.46:1, below the 4.5:1 AA threshold for normal text. It is used by the "Goal not empty" text on the real home page (`.muted`) and by the table headers (`.data-table th`).
- **Fix**: Darken `--muted` to `#5f6b7d`, which is 5.07:1 on `--surface`, and update the token record.
- **Decision**: FIXED via Fix (author-directed). `--muted` is now `#5f6b7d`, and [ocean-breeze-tokens.md](../ocean-breeze-tokens.md) is updated.

### F3 — Links and Sign out sit outside the token system

- **Severity**: 🔍 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: [home.html:9](../../../../ledger/templates/ledger/home.html), [home.html:11](../../../../ledger/templates/ledger/home.html)
- **Detail**: The plan's Phase 3 contract lists `.btn`, but no `.btn` rule exists. The `a` element has no colour rule, so links use the browser's default blue, which is not a token. The Sign out button sits outside `.card`, so the `.card button` rules do not apply to it.
- **Fix**: Give `a` the `--primary` colour. Define `.btn` with the same base and hover rules as `.card button`, and apply it to the Sign out button.
- **Decision**: FIXED via Fix (author-directed). `a` takes `--primary`, `.btn` is defined and applied to Sign out. The plan addendum records this.

### F4 — Reference screenshot is untracked

- **Severity**: 🔍 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Success Criteria
- **Location**: `ui-screenshoots/` (repo root)
- **Detail**: The reference screenshot that the plan cites is untracked (`?? ui-screenshoots/`). Manual items 1.3 and 5.3 cannot be checked from the repository.
- **Fix**: Commit the reference screenshot, or cite it from a tracked location.
- **Decision**: SKIPPED — the author said to skip this one.

## Triage outcome

- F1: ACCEPTED, Fix A (kept; documented in the plan addendum)
- F2: FIXED (`--muted` darkened to `#5f6b7d`)
- F3: FIXED (`a` colour rule; `.btn` defined and applied)
- F4: SKIPPED

The fixes changed `theme.css`, `components.css`, `home.html` and the token record. The kitchen-sink screenshot in `screenshots/` was taken before F2 and F3, so it no longer matches the page. Re-take it before relying on it as evidence.
