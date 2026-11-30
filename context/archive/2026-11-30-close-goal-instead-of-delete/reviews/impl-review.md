<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Saver closes a zero-balance goal instead of deleting it

- **Plan**: context/changes/close-goal-instead-of-delete/plan.md
- **Scope**: Full plan
- **Reviewed phases**: 1, 2, 3
- **Date**: 2026-11-30
- **Verdict**: NEEDS ATTENTION
- **Findings**: [0 critical] [3 warnings] [2 observations]

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| Plan Adherence | WARNING |
| Scope Discipline | WARNING |
| Safety & Quality | PASS |
| Architecture | PASS |
| Pattern Consistency | PASS |
| Success Criteria | PASS |

## Findings

### F1 — Mangled line in the PRD "Dropped after Socrates" note

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: context/foundation/prd.md:148
- **Detail**: Phase 3 §1 limits the PRD edit to FR-007 and the non-goal and says to leave other text alone. The edit to the Socrates note merged two lines and left a literal `> ` inside the prose: "closing a goal can  > return a saver to it". It renders as a stray quote marker mid-sentence.
- **Fix**: Restore the two-line blockquote structure of the original note and change "goal deletion can" to "closing a goal can".
- **Decision**: FIXED — restored the two-line blockquote at context/foundation/prd.md:148 with "closing a goal can".

### F2 — Out-of-plan commit inside the change's range (movements table spacing)

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Scope Discipline
- **Location**: ledger/static/ledger/components.css:45-47, ledger/templates/ledger/money.html:13 (commit 85c4f50)
- **Detail**: Commit 85c4f50 "fix(money): space the movements table above its Apply button" sits between Phase 2 (c598a79) and Phase 3 (a6660f5). It adds a `.form-table` margin and its class on the money table. Neither is in the plan's Changes Required, and neither relates to closing. The change is benign and lives in its own commit.
- **Fix**: Keep the code and note 85c4f50 in plan.md as an out-of-plan addendum, so the plan stays an accurate record of what shipped.
- **Decision**: FIXED — added an out-of-plan addendum for 85c4f50 to plan.md References; code unchanged.

### F3 — New home-row test pins exact button markup

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: ledger/tests/test_home_goals.py:151
- **Detail**: Phase 2 §2 says tests assert text and order, not exact markup (AGENTS.md UI rule: "Don't pin exact tag markup in tests"). The assertion `<button[^>]*\sdisabled[^>]*>Close</button>` pins the tag. The regex predates this change (it was the Delete version), so the change carried it forward rather than introducing it.
- **Fix**: Drop the regex and keep the href assertions on lines 148-149, which already check behaviour (Close link only for the zero-balance goal).
- **Decision**: FIXED — removed the markup regex in ledger/tests/test_home_goals.py and renamed the test to drop "disabled button".

### F4 — Concurrent closes of same-named goals can return a 500 instead of a message

- **Severity**: 📝 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Safety & Quality
- **Location**: ledger/goals.py:62-69 (`_free_closed_name`), ledger/goals.py:71-86 (`close_goal`)
- **Detail**: `_free_closed_name` checks for a free name without a lock, then the save relies on the unique `(saver, name)` constraint. Two same-named goals closed at the same moment can pick the same suffix; the loser raises IntegrityError, which `GoalCloseView` does not catch, so the saver gets a 500. The plan names the constraint as the backstop, and `create_goal` has the same check-then-write gap (ledger/goals.py:13-19), so this is consistent with existing behaviour rather than new.
- **Fix**: Accept it. It needs a double-submit of two same-named goals. Catch IntegrityError in `GoalCloseView` only if it is ever reported.
- **Decision**: ACCEPTED — user chose skip and accept.

### F5 — Manual checks ticked without evidence available to this review

- **Severity**: 📝 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Success Criteria
- **Location**: plan.md Progress 1.5, 2.5, 2.6
- **Detail**: 1.5 (lock before balance read; rename and `closed_at` in one atomic block) is supported by the diff at ledger/goals.py:71-86. 2.5 (runserver close flow) and 2.6 (fund, withdraw, close) have no artifact in the diff or repo. Closest automated coverage is in ledger/tests/test_home_goals.py and ledger/tests/test_goal_closing.py. This review did not run `runserver`, so these rely on the author's manual check.
- **Fix**: Keep the ticks only if the author ran them; otherwise reopen 2.5 and 2.6 for a manual pass.
- **Decision**: ACCEPTED — user chose skip and accept.
