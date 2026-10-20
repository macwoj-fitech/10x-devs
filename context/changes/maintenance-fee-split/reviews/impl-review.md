<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Maintenance fee deducted proportionally across goals

- **Plan**: context/changes/maintenance-fee-split/plan.md
- **Scope**: Full plan
- **Reviewed phases**: 1, 2, 3, 4
- **Date**: 2026-10-20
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

## Evidence

- `scripts/verify.sh`: PASS lint, PASS typecheck, PASS check, PASS test. `VERDICT: ALL GATES PASSED`, exit 0.
- `makemigrations --check --dry-run`: "No changes detected" (exit 0). Migration `0004_fee_kind` matches the models.
- Git scope (`8170214..HEAD`): 17 files, all mapped to plan items. No unplanned files. Working tree clean.
- Manual items 3.3–3.5 and 4.2–4.3 are checked. Tests in `ledger/tests/test_home_fee.py` cover the displayed totals (`Total: 7.00`, `5.00`, `10.50`) after fee and interest posts, so the manual UI checks have observable backing.

## Findings

### F1 — Fee lock ordering uses pk, not the Goal ordering the plan specifies

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: ledger/goals.py:173
- **Detail**: The plan's Critical Implementation Details say `apply_fee` must lock the saver's goals "in `Goal` ordering" (plan.md:93), and that "oldest" means the first goal in `Goal.Meta.ordering` (`created_at, id`, plan.md:39–41). The code uses `.order_by('pk')`. `apply_interest` (goals.py:133) uses the same `pk` ordering and predates this change, so the fee code follows the existing pattern. In practice `pk` and `created_at` agree because `created_at` is `auto_now_add` and monotone with `pk`, so this is not a live bug. It is still a literal mismatch with the plan's stated contract, and the oldest-first tie-break is not covered by a test that would catch a difference.
- **Decision**: FIXED — dropped the explicit `order_by('pk')` in `apply_fee`; the `Goal` Meta ordering (`created_at, id`) now applies. Verified: the emitted SQL is `ORDER BY created_at ASC, id ASC`.

## Observations

### O1 — Roadmap S-06 still shows `planning`

- **Severity**: 🔍 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: context/foundation/roadmap.md:74
- **Detail**: The S-06 row reads `planning`, while S-01 through S-05 and S-08 read `done`. The plan does not list the roadmap as a deliverable, so this may be left to the archive or roadmap flow.
- **Decision**: FIXED — S-06 set to `done` in the roadmap.
