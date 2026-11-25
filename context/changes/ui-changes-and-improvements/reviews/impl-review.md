<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Refine saver UI and separate financial actions

- **Plan**: context/changes/ui-changes-and-improvements/plan.md
- **Scope**: Full plan
- **Reviewed phases**: 1, 2, 3, 4
- **Date**: 2026-11-25
- **Verdict**: NEEDS ATTENTION
- **Findings**: [0 critical] [3 warnings] [1 observation]

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| Plan Adherence | FAIL |
| Scope Discipline | WARNING |
| Safety & Quality | PASS |
| Architecture | PASS |
| Pattern Consistency | WARNING |
| Success Criteria | PASS |

## Findings

### F1 — Kitchen sink omits the create-goal form and the money-page cards

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: ledger/templates/ledger/kitchen_sink.html:70-93
- **Detail**: Phase 4 asks the kitchen sink to show "the create form" and "the money-page cards". The file has no goal-creation `<form>` and no `starting_amount` field. The two money forms appear as `<h3>` subsections inside the Error card (lines 73 and 86), not as two `.card` samples. The kitchen sink test checks text only, so it passes.
- **Fix**: Add a create-goal form sample, and move the deposit/withdraw and interest/fee samples into their own `.card` blocks outside the Error card.
- **Decision**: FIXED — added Create a goal, Deposit or withdraw and Add interest or fee cards after the Default card; Error card keeps only the error samples.

### F2 — Tests pin exact tag markup, which AGENTS.md forbids

- **Severity**: ⚠️ WARNING
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Pattern Consistency
- **Location**: ledger/tests/test_home_goals.py:152,155; ledger/tests/test_kitchen_sink.py:41-42; ledger/tests/test_saver_auth.py:198,277,287-290; ledger/tests/test_goal_deletion.py:123
- **Detail**: The UI section of AGENTS.md says "Don't pin exact tag markup in tests; assert on text and order so restyling doesn't break them." The new tests assert `<a class="btn"…>`, `<button … disabled>`, `class="page-header"`, `class="card"`, `class="field"`, `class="notice"` and `class="btn"`. Some of these checks protect real behaviour: a funded goal's Delete must be disabled and must not have an href or form.
- **Fix A ⭐ Recommended**: Replace class and tag regexes with text and order assertions (e.g. the position of the "Delete" label relative to the row name). Keep one narrow check that a funded goal's Delete has `disabled` and no form.
  - Strength: Matches the written AGENTS.md rule. A restyle will not break these tests.
  - Tradeoff: The disabled and no-form guarantee needs a slightly more careful assertion.
  - Confidence: HIGH — the rule is explicit in AGENTS.md.
  - Blind spot: Haven't checked whether pre-change tests already pin markup the same way.
- **Fix B**: Keep the markup assertions and amend the AGENTS.md rule to allow component-class checks.
  - Strength: Keeps the design-system guarantees exactly as they are.
  - Tradeoff: Loosens a rule written to stop this coupling. Tests stay tied to restyling.
  - Confidence: MEDIUM — depends on whether the team wants class-level contracts in tests.
  - Blind spot: Haven't checked how many existing tests rely on classes.
- **Decision**: FIXED via Fix A — class/tag regexes replaced with text and href assertions; the class-only sign-in/password component test was removed; the funded-goal disabled Delete check is kept in test_home_goals.py.

### F3 — Unplanned changes to the delete confirmation and password-done pages

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Scope Discipline
- **Location**: ledger/templates/ledger/goal_delete.html:16-19; ledger/templates/ledger/auth/password_change_done.html:8
- **Detail**: `goal_delete.html` drops the existing "Cancel" link. The plan only asked to add "Back to goals". `password_change_done.html` adds the copy "Your password has been changed.", which the plan does not mention. Both look benign, but the plan no longer matches the code.
- **Fix**: Note both in the plan as intentional. If the Cancel link should stay, restore it beside "Back to goals".
- **Decision**: ACCEPTED — both noted as intentional in the plan's "Implementation Addenda" section.

### F4 — Interest/fee rejection test checks only the status and the heading

- **Severity**: 🔍 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: ledger/tests/test_home_interest.py:77-82
- **Detail**: `test_a_post_rejected_because_all_balances_are_zero_rerenders_with_error` asserts a 200 status, the text "Add interest", and that no row was written. The plan's Testing Strategy asks that interest and fee errors re-render the money page with bound values. The test does not check the rejection message or the bound amount.
- **Fix**: Also assert the rejection message text and that the submitted amount `5.00` is rendered back in the form.
- **Decision**: SKIPPED
