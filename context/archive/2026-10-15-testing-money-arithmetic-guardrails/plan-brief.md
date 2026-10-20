# Money Arithmetic Guardrails — Plan Brief

> Full plan: `context/changes/testing-money-arithmetic-guardrails/plan.md`
> Research: `context/changes/testing-money-arithmetic-guardrails/research.md`

## What & Why

Prove, with tests, that interest shares always sum exactly to the entered amount. Each share rounds down, and the leftover goes to the largest-balance goal (risk #2 in the test plan). The money code already does this. Nothing currently pins it across many inputs, and the test plan requires the first tests to cover this risk.

## Starting Point

`split_proportionally` in `ledger/money.py` already floors shares and gives the leftover to the largest balance. Existing tests check hand-picked cases only. No fee path exists, so there is nothing to test for fees yet.

## Desired End State

A seeded invariant test checks the split across many generated inputs, using an exact `Fraction` oracle rather than the implementation's own formula. Service tests confirm the same rule on the rows `apply_interest` writes. The test plan records that fee-path tests belong to S-06 and includes a recipe for adding unit tests.

## Key Decisions Made

| Decision | Choice | Why (1 sentence) | Source |
| --- | --- | --- | --- |
| Scope | Interest path and shared split only | Keeps a testing change separate from the fee feature build | Plan (your choice) |
| Fee build and interest/fee enum | Move to S-06 `maintenance-fee-split` | The enum and fee rules need the fee build, which is S-06 | Plan (your choice) |
| Negative amounts | Not tested; amounts are always positive | Your answer: amounts are always positive, sign comes from the kind | Plan (your answer) |
| Invariant oracle | `Fraction` floor, not integer `//` | Stops the test from copying the formula under test | Research |
| Property library | Seeded `random.Random`, no new dependency | Keeps the suite fast and reproducible, with no new package | Plan (your choice) |
| Tie rule | Earliest `pk` gets the leftover | Archived decision, already accepted | Archive |
| Precondition guard | Pinned at service layer; no production change | This is a testing change, and `apply_interest` already rejects non-positive amounts | Research |

## Scope

**In scope:** invariant test for `split_proportionally`; service tests for ties and zero-balance goals; test-plan Phase 1 row and §6.1.

**Out of scope:** fee build, fee kind, migration, fee refusal rules, interest/fee enum, negative amounts, `hypothesis`, changes to `ledger/money.py` or `ledger/goals.py`, balance-boundary and access-boundary work (test-plan Phases 2 and 3).

## Architecture / Approach

Tests only. Pure-function checks go in `SplitProportionallyTests` (`SimpleTestCase`). Service checks go in `ApplyInterestTests` (`TestCase`). The oracle is `Fraction`-based. No production code changes.

## Phases at a Glance

| Phase | What it delivers | Key risk |
| --- | --- | --- |
| 1. Split invariant tests | Seeded invariant test plus two hand-computed anchors | The oracle drifts into copying the formula; a mutation check guards this |
| 2. Interest service guardrails | Service tests for ties and zero-balance goals | Test database setup adds time to the suite |
| 3. Test plan reconciliation | Phase 1 row scoped to interest; §6.1 filled in | Scope in the test plan drifts from what was built |

**Prerequisites:** MariaDB 10.5 running (`docker compose up -d`) for Phase 2; `uv sync` done.
**Estimated effort:** about 1 session across 3 phases.

## Open Risks & Assumptions

- Fee guardrails (risk #2's fee half) stay uncovered until S-06 ships. Phase 3 records this.
- The interest/fee enum you asked for is deferred to S-06 with the fee build. I inferred this from your choice to split the work. Confirm this when you review the plan.
- The seeded generator is deterministic. If it gets slow, reduce the case count rather than dropping the test.

## Success Criteria (Summary)

- `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`.
- A scratch break of the leftover or rounding makes the new tests fail.
- The test plan's Phase 1 row and §6.1 match what was built.
