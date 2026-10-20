# Money Arithmetic Guardrails Implementation Plan

## Overview

Rollout Phase 1 of [test-plan.md](/home/macwoj/playground/10xdevs/context/foundation/test-plan.md): prove that interest shares always sum exactly to the entered amount, with each share rounded down and the leftover assigned to the largest-balance goal (risk #2). This change adds tests only. It changes no production code. Fee guardrails are deferred to roadmap S-06 `maintenance-fee-split`, which owns the fee build and its tests.

## Current State Analysis

- `split_proportionally` in [money.py](/home/macwoj/playground/10xdevs/ledger/money.py:28) floors each share with integer arithmetic, then gives the leftover to `max(range(n), key=balances)`. `max` returns the earliest maximal index, so ties go to the lowest index.
- `apply_interest` in [goals.py](/home/macwoj/playground/10xdevs/ledger/goals.py:127) rejects a non-positive amount (lines 128-129) and a zero total (lines 143-144), locks goal rows before summing balances, and writes positive shares only (line 157).
- [test_money.py](/home/macwoj/playground/10xdevs/ledger/tests/test_money.py:46) has hand-computed cases and a sum check over five inputs. It has no per-share invariant across many inputs.
- [test_interest.py](/home/macwoj/playground/10xdevs/ledger/tests/test_interest.py:33) has service tests for the sum over one amount, the 1000:2000:3000 split, zero-share goals, entry-time balances, rejection, and rollback. It has no tie-at-service-level or zero-balance-between-funded-goals case.
- `Transaction.Kind` in [models.py](/home/macwoj/playground/10xdevs/ledger/models.py:23) has only deposit, withdrawal, and interest. No fee kind exists, so no fee split exists to test.
- Deposit and withdraw already use a per-goal Deposit/Withdraw choice with positive amounts in [forms.py](/home/macwoj/playground/10xdevs/ledger/forms.py:21). No change is needed there.
- Hypothesis is not a dependency (absent from `pyproject.toml` and `uv.lock`).
- The tie-break rule (earliest `pk`) was a deliberate choice in the archived plan at [archive plan.md](/home/macwoj/playground/10xdevs/context/archive/2026-10-14-interest-capitalization-split/plan.md:50).
- The test-plan Phase 1 row at [test-plan.md](/home/macwoj/playground/10xdevs/context/foundation/test-plan.md:82) says "change opened"; §6.1 at line 153 reads "TBD — see §3 Phase 1".

### Key Discoveries:

- Floor arithmetic is exact, so `Fraction` gives an oracle independent of the `//` implementation. Use it so the invariant test does not copy the formula under test.
- The positive-amount precondition is enforced at the service layer (`apply_interest`), not in `split_proportionally`. The tests pin that behaviour and leave production code alone.
- Negative amounts are out of scope. Amounts are always positive, and the sign comes from the transaction kind.

## Desired End State

- `split_proportionally` is pinned by a deterministic invariant test over many generated inputs. Each share equals the exact floor of its `Fraction`, except the leftover goal, which gets the floor plus a leftover in `[0, n)`. The leftover goes to the earliest maximal balance, and the sum is exact.
- `apply_interest` is pinned at service level for ties, zero-balance goals between funded goals, and per-entry sums.
- The test plan reflects that Phase 1 covers interest only and that fee-path tests belong to S-06. §6.1 gives a usable recipe for adding a unit test.
- Verification: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`.

## What We're NOT Doing

- No fee build: no `fee` transaction kind, no migration, no fee service, no fee form, no per-goal negative adjustments, and no fee refusal rules. These belong to S-06.
- No interest/fee enum in the UI. The user asked for it, but it depends on the fee build, so it moves to S-06 with it.
- No negative-amount tests and no rule for negative rounding. Amounts are always positive.
- No change to `ledger/money.py` or `ledger/goals.py`. No positive-amount guard is added inside `split_proportionally`.
- No `hypothesis` dependency. The invariant test uses a seeded `random.Random`.
- No change to the tie-break rule.
- No change to deposit or withdraw handling.
- No integration or access-boundary tests. Those are test-plan Phases 2 and 3.
- No CI, hook, or MCP configuration changes.

## Implementation Approach

Write tests first, then confirm they fail for the right reasons by briefly breaking the production function in a scratch edit, then restore it. Keep the hand-computed anchors as readable examples beside the generated invariant. Use the service test file for the DB-backed cases. Update the test plan last, so it describes what was actually built.

## Phase 1: Split invariant tests

### Overview

Add a deterministic invariant test for `split_proportionally` to the existing unit test module.

### Changes Required:

#### 1. Split invariant test

**File**: `ledger/tests/test_money.py`

**Intent**: Pin the split rule across many inputs so a rounding or tie regression is caught, not just the hand-picked cases already present.

**Contract**: Add a test method to `SplitProportionallyTests`. It uses a `random.Random` with a fixed seed and a fixed case count. Generated inputs: amount in `1..10**9`, from 1 to 6 balances in `0..10**6`, with total greater than zero. For each case, the expected shares come from `Fraction(amount * balance, total)` floored with `math.floor`, not from integer `//`. Assert that the sum equals the amount. Assert that every non-leftover share equals its floor. Assert that the leftover is in `[0, n)`. Assert that the goal receiving the leftover is the earliest index with the maximal balance. Keep the existing hand-computed cases unchanged.

#### 2. Tie at largest balance, not in position zero

**File**: `ledger/tests/test_money.py`

**Intent**: The existing tie case has the tied maximum at index 0 and 2. Add a case where the tied maximum sits after a smaller goal, so a regression that always favours index 0 is caught.

**Contract**: One new assertion in the existing tie test or a sibling method. Use an input where the earliest maximal index is greater than zero. Work out the expected shares by hand in a comment.

#### 3. Zero-balance goal between funded goals

**File**: `ledger/tests/test_money.py`

**Intent**: Confirm a zero-balance goal in the middle of the list gets a zero share and does not take the leftover.

**Contract**: One assertion, with the expected shares worked out by hand in a comment.

### Success Criteria:

#### Automated Verification:

- Split tests pass: `scripts/test.sh ledger.tests.test_money`
- Lint passes: `scripts/lint.sh`
- Typecheck passes: `scripts/typecheck.sh`
- Two consecutive runs of the split tests give the same result (the generator is deterministic)

#### Manual Verification:

- Scratch mutation check: temporarily change the leftover to the last maximal index, or change the rounding to nearest; the new tests fail; then revert and confirm `git diff ledger/money.py` is empty

**Implementation Note**: After automated verification passes, pause for manual confirmation before Phase 2.

---

## Phase 2: Interest service guardrails

### Overview

Add service-level tests for the same invariant, through `apply_interest` and the database rows it writes.

### Changes Required:

#### 1. Tie and zero-balance cases at service level

**File**: `ledger/tests/test_interest.py`

**Intent**: Confirm that rows written by `apply_interest` sum exactly to the entered amount per entry, and that the leftover goes to the lowest-`pk` goal on a tie.

**Contract**: Add to `ApplyInterestTests`. Case 1: two goals with equal balances, the leftover goes to the goal created first. Case 2: a zero-balance goal created between two funded goals gets no row and the sum is exact. Use the existing `entry_total` helper to check each entry sums to the amount. Keep the existing tests unchanged.

### Success Criteria:

#### Automated Verification:

- Interest tests pass: `scripts/test.sh ledger.tests.test_interest`
- Per-entry sums equal the entered amount in the new cases
- Full gate passes: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

---

## Phase 3: Test plan reconciliation

### Overview

Update the test plan so the Phase 1 row and §6.1 match what was built.

### Changes Required:

#### 1. Phase 1 row

**File**: `context/foundation/test-plan.md`

**Intent**: Record that Phase 1 covers interest and the shared split, and that fee-path tests belong to S-06.

**Contract**: Change the Phase 1 Goal cell (line 82) so it says interest only and names S-06 `maintenance-fee-split` as the owner of fee-path tests. Keep the status and the change folder cells as they are.

#### 2. §6.1 Adding a unit test

**File**: `context/foundation/test-plan.md`

**Intent**: Replace the TBD with a short recipe the next agent can follow.

**Contract**: Replace the TBD line at line 153 with: test location (`ledger/tests/test_money.py` for pure functions, `SimpleTestCase`; the service test file for DB-backed rules, `TestCase`), naming (`*Tests` classes with `test_` methods, one behaviour per method), the reference test (`SplitProportionallyTests.test_shares_sum_exactly_to_the_amount`), and the run command (`scripts/test.sh <dotted.path>`).

### Success Criteria:

#### Automated Verification:

- The Phase 1 row no longer mentions fee as in scope and names S-06: `grep -n "S-06" context/foundation/test-plan.md`
- §6.1 no longer contains "TBD": `grep -n "6.1" -A3 context/foundation/test-plan.md`
- Gate still passes: `scripts/verify.sh`

#### Manual Verification:

- The Phase 1 row and §6.1 match the scope in this plan

---

## Testing Strategy

### Unit Tests:

- Invariant test over a seeded set of generated inputs
- Hand-computed anchors: uneven split, tie at index 0, tie not at index 0, equal balances, zero-balance goal in the middle, single goal, 2**53+1 exactness

### Integration Tests:

- Service tests in `test_interest.py` for the tie, zero-balance, and per-entry-sum cases. These use the test database; they do not replace the unit tests.

### Manual Testing Steps:

1. Run `scripts/verify.sh` and confirm the final `VERDICT` line.
2. Run the mutation check in Phase 1 and confirm the new tests fail.

## Performance Considerations

The generated invariant runs a fixed number of cases with small inputs and should stay well under a second. If it slows the sub-second suite noticeably, reduce the case count rather than dropping the test.

## Migration Notes

None. No schema or data changes.

## References

- Related research: [research.md](/home/macwoj/playground/10xdevs/context/changes/testing-money-arithmetic-guardrails/research.md)
- Archived tie-break decision: [archive plan.md](/home/macwoj/playground/10xdevs/context/archive/2026-10-14-interest-capitalization-split/plan.md:50)
- Test plan risk #2 and Phase 1 row: [test-plan.md](/home/macwoj/playground/10xdevs/context/foundation/test-plan.md:44)
- Roadmap S-06: [roadmap.md](/home/macwoj/playground/10xdevs/context/foundation/roadmap.md:264)

## Progress

> Convention: `- [ ]` pending, `- [x]` done. Append ` — <commit sha>` when a step lands. Do not rename step titles. See `references/progress-format.md`.

### Phase 1: Split invariant tests

#### Automated

- [x] 1.1 Split tests pass: `scripts/test.sh ledger.tests.test_money` — f446ff1
- [x] 1.2 Lint passes: `scripts/lint.sh` — f446ff1
- [x] 1.3 Typecheck passes: `scripts/typecheck.sh` — f446ff1
- [x] 1.4 Two consecutive runs of the split tests give the same result — f446ff1

#### Manual

- [x] 1.5 Scratch mutation check fails the new tests, then production code is restored with `git diff ledger/money.py` empty — f446ff1

### Phase 2: Interest service guardrails

#### Automated

- [x] 2.1 Interest tests pass: `scripts/test.sh ledger.tests.test_interest` — b245d62
- [x] 2.2 Per-entry sums equal the entered amount in the new cases — b245d62
- [x] 2.3 Full gate passes: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED` — b245d62

### Phase 3: Test plan reconciliation

#### Automated

- [x] 3.1 The Phase 1 row no longer mentions fee as in scope and names S-06: `grep -n "S-06" context/foundation/test-plan.md` — b6953b8
- [x] 3.2 §6.1 no longer contains "TBD": `grep -n "6.1" -A3 context/foundation/test-plan.md` — b6953b8
- [x] 3.3 Gate still passes: `scripts/verify.sh` — b6953b8

#### Manual

- [x] 3.4 The Phase 1 row and §6.1 match the scope in this plan — b6953b8
