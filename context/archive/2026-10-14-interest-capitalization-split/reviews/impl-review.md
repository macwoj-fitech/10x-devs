<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Interest capitalization split across goals

- **Plan**: context/changes/interest-capitalization-split/plan.md
- **Scope**: Full plan
- **Reviewed phases**: 1, 2, 3, 4
- **Date**: 2026-10-14
- **Verdict**: APPROVED
- **Findings**: [0 critical] [1 warning] [2 observations]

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

### F1 — Existing movements test assertion weakened

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Scope Discipline
- **Location**: ledger/tests/test_home_movements.py:234
- **Detail**: The Phase 4 change added a second Apply button to the home page, so the existing `assertContains(response, '>Apply</button>', count=1)` check started failing. The fix dropped the count check entirely instead of scoping it to the movements form. The plan does not mention changing this existing test. The `onsubmit` assertion was extended to include the movements `action`, which partly compensates, but the count guard that protected against duplicated buttons is gone.
- **Fix**: Re-add the count check scoped to the movements form, for example by asserting `count=1` on the full `<form method="post" action="{reverse("movements")}"` block including its Apply button, or by asserting the interest form's button separately.
- **Decision**: FIXED — Fixed via the scoped-count option: the movements test asserts exactly one Apply button inside the movements form, and `test_home_interest.py` asserts exactly one Apply button inside the interest form.

### F2 — Local DB port change is uncommitted and outside the plan

- **Severity**: 🔍 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Scope Discipline
- **Location**: docker-compose.yml (host port mapping)
- **Detail**: `docker-compose.yml` has an uncommitted change that moves the host port from 3306 to 3307. It is not in any plan commit, and `.env` still sets `DJANGO_DB_PORT='3306'`. `scripts/verify.sh` passed in this environment, so the mismatch did not block the gates here, but the working tree is not reproducible from the commits alone.
- **Fix**: Decide whether the port change belongs in the repo. If it is a local-only workaround, revert it before committing. If it is needed, commit it separately with a message explaining the reason.
- **Decision**: FIXED — Fixed by the user outside this skill. `docker-compose.yml` is no longer modified in the working tree.

### F3 — Unreachable defensive guard in apply_interest

- **Severity**: 🔍 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Safety & Quality
- **Location**: ledger/goals.py:85-119 (`apply_interest`, `amount_minor <= 0` check)
- **Detail**: `apply_interest` re-checks `amount_minor <= 0`. `InterestForm` already enforces `min_value=MIN_AMOUNT`, so the UI cannot reach this branch. The guard is harmless because it protects the service if it is called from elsewhere. It is not required by the plan.
- **Fix**: Leave as is. Optionally add a one-line comment saying the form enforces the same rule, or remove the guard if the service is only called through the form.
- **Decision**: SKIPPED — Not worth fixing now; leave the guard as is.

## Notes on evidence

- Automated gates: `scripts/verify.sh` → `VERDICT: ALL GATES PASSED` (lint, typecheck, check, test).
- Manual Progress items were accepted from the diff and commit log (`b10e743`, `3b6ef9e`, `f131029`, `2b19375`, `052fbbe`). They were not re-run during this review.
- Concurrency: `apply_interest` locks goal rows with `select_for_update` before summing balances, which is the ordering the plan requires. `ATOMIC_REQUESTS` is not set, so the view's earlier balance read cannot cause a stale-snapshot issue.
- Money logic: `split_proportionally` uses integer minor units, rounds shares down, and gives the leftover to the first largest balance (ties go to the first goal). Shares always sum to the entered amount.
