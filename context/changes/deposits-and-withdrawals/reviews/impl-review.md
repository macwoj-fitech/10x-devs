<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Deposits and withdrawals against a goal

- **Plan**: context/changes/deposits-and-withdrawals/plan.md
- **Scope**: Full plan
- **Reviewed phases**: 1, 2, 3, 4
- **Date**: 2026-10-14
- **Verdict**: APPROVED
- **Findings**: [0 critical] [1 warning] [1 observation]

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| Plan Adherence | WARNING |
| Scope Discipline | PASS |
| Safety & Quality | PASS |
| Architecture | PASS |
| Pattern Consistency | PASS |
| Success Criteria | PASS |

## Findings

### F1 — Migration operations ordered differently from the plan contract

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: ledger/migrations/0002_withdrawal_kind.py:12-22
- **Detail**: The plan's Phase 1 contract (plan.md line 78) says the migration contains `AlterField`, `RemoveConstraint`, and `AddConstraint` "in that order". The file runs `RemoveConstraint` → `AlterField` → `AddConstraint`. The actual order is functionally safe: the old `deposit_amount_positive` constraint is dropped before `kind` changes, and the new constraint is added last. `makemigrations --check` is clean.
- **Fix**: Keep the migration as written and amend the plan contract line to match the actual order.
- **Decision**: FIXED — plan contract (plan.md, Phase 1) amended to match the migration order; migration unchanged.

### F2 — Balances shown after a rejected submission can be stale

- **Severity**: 🔵 OBSERVATION
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Safety & Quality
- **Location**: ledger/views.py:82 and ledger/views.py:97-101
- **Detail**: `MovementsView.post` loads `goals` before `apply_movements` runs. On `MovementRejected`, it re-renders with those pre-attempt balances. The rejection itself is safe, because `apply_movements` checks balances under `select_for_update` inside its transaction. Only the displayed balance can be stale if another write landed between the load and the submit. A saver could then read an old balance and think a withdrawal is possible.
- **Fix A ⭐ Recommended**: On rejection, reload `goals_with_balances(request.user)` and rebuild the form against the fresh goal list so the matrix shows current balances.
  - Strength: The matrix reflects the state that the rejection was decided against.
  - Tradeoff: The form's field set has to be rebuilt, which adds a query and a little branching in the view.
  - Confidence: MED — the rebuild path is untested and needs a stale-state test.
  - Blind spot: Not verified under real concurrency; the existing stale-balance test covers only the service layer.
- **Fix B**: Accept the pre-attempt balances and leave the view unchanged.
  - Strength: No code change, and the rejection behavior is correct.
  - Tradeoff: A rejected submission can show a balance that no longer matches the database.
  - Confidence: HIGH — the code path is clear.
  - Blind spot: None significant.
- **Decision**: ACCEPTED — Fix B chosen; view unchanged, pre-attempt balances accepted on rejection.
