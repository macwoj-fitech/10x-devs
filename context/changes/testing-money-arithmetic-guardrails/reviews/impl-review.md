<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Testing Money Arithmetic Guardrails

- **Plan**: context/changes/testing-money-arithmetic-guardrails/plan.md
- **Scope**: Full plan
- **Reviewed phases**: 1, 2, 3
- **Date**: 2026-10-20
- **Verdict**: APPROVED
- **Findings**: [0 critical] [1 warning] [1 observation]

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| Plan Adherence | PASS |
| Scope Discipline | WARNING |
| Safety & Quality | PASS |
| Architecture | PASS |
| Pattern Consistency | PASS |
| Success Criteria | PASS |

## Findings

### F1 — Phase 1 commit bundles unrelated files

- **Severity**: ⚠️ WARNING
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Scope Discipline
- **Location**: commit 7dec2d0 (Phase 1; Progress SHA for Phase 1)
- **Detail**: Commit `7dec2d0` contains about 37 files beyond the plan's Phase 1 scope. These include CLI-synced skill files under `.github/skills/*`, `.github/.10x-cli-manifest.json`, edits to `.github/copilot-instructions.md`, and `.github/prompts/m3l2-ad-hoc-testing.md`. The plan's own changes (`ledger/tests/test_money.py`, plus the production and dependency files that must stay untouched) are correct. The unrelated files are not in the plan and do not change production behavior. The commit was local-only (not on `origin/add-test-plan`) at review time, so the Progress SHAs pointed at a mixed commit that had not been published.
- **Fix A ⭐ Recommended**: Accept the mixed commit and document it in the plan's Progress or an addendum note, listing which files belong to the change and which were swept in.
  - Strength: No history rewrite on a pushed branch. The change's content is correct and verified, and the Progress SHAs stay valid.
  - Tradeoff: `git log` for `7dec2d0` stays noisy, and the commit cannot be cleanly reverted by file set.
  - Confidence: HIGH — the production diff is clean, so the risk is limited to commit hygiene.
  - Blind spot: Have not checked whether anything else on `add-test-plan` depends on the bundled skill files.
- **Fix B**: Rewrite the branch to split `7dec2d0` into a Phase 1 commit and an unrelated commit, then force-push and update the Progress SHAs.
  - Strength: Clean per-change history that matches the plan.
  - Tradeoff: Force-push on a shared pushed branch can break collaborators. The Progress SHAs must be updated too.
  - Confidence: MEDIUM — depends on who else has the branch.
  - Blind spot: Have not verified whether other collaborators have pulled the branch.
- **Decision**: FIXED via Fix B (history split, local only; not pushed). `7dec2d0` is now `f446ff1` (Phase 1 tests) plus `5df4b36` (unrelated CLI sync). Progress SHAs in `plan.md` updated to `f446ff1`, `b245d62`, `b6953b8` in `34281dc`. Gate re-run: ALL GATES PASSED.

### F2 — test-plan.md Phase 1 status cell still reads "implementing"

- **Severity**: 🔵 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Success Criteria
- **Location**: context/foundation/test-plan.md:82
- **Detail**: The Phase 1 row status cell still says "implementing" while `change.md` is `implemented`. The plan explicitly says to keep the status cell, so this matches the plan and is not a deviation. It is recorded only so the row is updated at a later stage.
- **Fix**: Update the status cell to `implemented` when the change is archived or when the test plan is next synced.
- **Decision**: FIXED — status cell updated to `implemented` in `context/foundation/test-plan.md` (uncommitted at time of writing).

- `scripts/verify.sh`: lint, typecheck, check, and test all PASS, ending in `VERDICT: ALL GATES PASSED`.
- Grep checks: S-06 `maintenance-fee-split` present in the Phase 1 row. §6.1 TBD removed.
- `scripts/test.sh ledger.tests.test_money`: 17 tests OK, run twice.
- `scripts/test.sh ledger.tests.test_interest`: 12 tests OK.
- Manual 1.5 (mutation check): not traceable in the repo. Reproduced in a temporary worktree at HEAD, then removed.
  - Mutation A (leftover to last maximal index): 4 failures, all tie tests.
  - Mutation B (round to nearest): caught by the invariant test and others.
  - Production code unchanged.
