<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Add place and time where money is deposited

- **Plan**: context/changes/add-place-and-time-where-money-is-deposited/plan.md
- **Scope**: Phase 3 of 6
- **Reviewed phases**: 3
- **Date**: 2026-12-02
- **Verdict**: NEEDS ATTENTION
- **Findings**: [0 critical] [2 warnings] [1 observation]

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

### F1 — Phase 3 contract still describes the old `datetime-local` input

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: context/changes/add-place-and-time-where-money-is-deposited/plan.md:271
- **Detail**: The Phase 3 forms contract says "Time field is a `datetime-local` input interpreted as UTC". The code uses the five-part `dd-mm-yyyy, hh:mm` field (`DepositTimeField` in ledger/forms.py), agreed with you during implementation. The contract text was not updated when the field changed.
- **Fix**: Replace that sentence with "Time field is the five-part dd-mm-yyyy, hh:mm input (`DepositTimeField`), read as Polish local time."
- **Decision**: FIXED — the time is Polish local time (Europe/Warsaw); the plan's Phase 3 contract now says so. The form note is shown next to each form title.

### F2 — AGENTS.md still forbids saver-supplied timestamps, which the code now allows on withdrawals

- **Severity**: ⚠️ WARNING
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Plan Adherence
- **Location**: AGENTS.md:36
- **Detail**: AGENTS.md says transactions are append-only with "no saver-supplied or back-dated timestamps". `apply_movements` in ledger/goals.py now writes `occurred_at` from the saver's time on withdrawals too. The PRD (prd.md:265) has the same rule. Both are scheduled for Phase 6, so agents working on Phases 4 and 5 will follow a rule the code breaks.
- **Fix A ⭐ Recommended**: Update AGENTS.md line 36 now so the exemption covers deposits and withdrawals.
  - Strength: Agents stop getting a rule the code breaks; the change is one sentence.
  - Tradeoff: Touches AGENTS.md before Phase 6's full rewrite.
  - Confidence: HIGH — goals.py writes `occurred_at=entry_time` on withdrawals, and the decision is recorded in the roadmap.
  - Blind spot: None significant.
- **Fix B**: Leave AGENTS.md for Phase 6.
  - Strength: One docs pass covers the PRD and AGENTS.md together.
  - Tradeoff: AGENTS.md misstates behaviour through Phases 4 and 5.
  - Confidence: HIGH — the mismatch is visible by reading the two files.
- **Decision**: FIXED — the user chose saver timestamps for every entry kind. AGENTS.md now describes it; the PRD and roadmap follow in Phase 6 and the planning docs are updated.

### F3 — Withdrawal cap ignores the entered time

- **Severity**: 🔍 OBSERVATION
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Safety & Quality
- **Location**: ledger/goals.py (`apply_movements`, withdrawal loop)
- **Detail**: The cap compares the withdrawal with the current goal-place balance, not the balance as of the entered time. A withdrawal dated before a later-recorded deposit is accepted if the current balance covers it. The rule matches the plan ("the cap uses the pre-batch balance") and the order-independent split logic, so it looks intended. No test pins this case.
- **Fix**: Accept as designed and add one line to the plan's Phase 3 section saying the cap uses the current balance, not the balance at the entered time.
- **Decision**: FIXED by rule — the user made it a rule: an entry cannot be dated before the latest entry of its place. With that rule, the balance at the entered time equals the current balance, so the cap is correct as written. (Refined by the user on 2026-12-03 to a goal-and-place bound; see the plan's Time rule. The cap still reads a balance no later entry can change, so it stays correct.)