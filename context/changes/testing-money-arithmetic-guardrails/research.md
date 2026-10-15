---
date: 2026-10-15T10:48:23+02:00
researcher: Maciej Wojtyś
git_commit: e59d94e793c4016e284137c6ec3e628a66163f0a
branch: add-test-plan
repository: 10xdevs
topic: "Money arithmetic guardrails: do interest and fee shares sum exactly to the entered amount?"
tags: [research, codebase, ledger, money, split-proportionally, interest, fee, test-plan, risk-2]
status: complete
last_updated: 2026-10-15
last_updated_by: Maciej Wojtyś
---

# Research: Money arithmetic guardrails (test-plan Phase 1, risk #2)

**Date**: 2026-10-15T10:48:23+02:00
**Researcher**: Maciej Wojtyś
**Git Commit**: e59d94e793c4016e284137c6ec3e628a66163f0a
**Branch**: add-test-plan
**Repository**: 10xdevs

## Research Question

Risk #2 from [test-plan.md](../../foundation/test-plan.md) (§2): *an interest or fee split does not
sum exactly to the entered amount, or a goal's share is off by a cent.* Phase 1 proves that interest
and fee shares always sum exactly to the entered amount, with shares rounded down and the leftover
assigned to the largest-balance goal. Research questions:

1. How is the split implemented today, and which rule does each line enforce?
2. What do the existing tests prove, and what do they not prove?
3. Does a fee split exist, and what does the PRD require of it?
4. What must Phase 1 unit tests establish, and which oracle avoids mirroring the implementation?

## Summary

- **Interest split is implemented and integer-only.** `split_proportionally` floors each share, then
  adds the whole leftover to the first largest balance ([money.py:28-38](../../../ledger/money.py)).
  The sum is exact by construction for any integer amount when the balance total is positive. The
  caller `apply_interest` rejects non-positive amounts and all-zero balances before the split
  ([goals.py:127-146](../../../ledger/goals.py)).
- **Fee split does not exist.** `Transaction.Kind` has only deposit, withdrawal and interest
  ([models.py:23-26](../../../ledger/models.py)). No fee function, route or form exists in the
  repository. The roadmap schedules it as S-06 `maintenance-fee-split`, status `proposed`. So the
  "fee" half of risk #2 cannot be proved by Phase 1 against current code.
- **Existing tests cover the rule's named cases, not the invariant in general.** Hand-computed cases
  cover the leftover to largest, the tie to earliest index, equal balances, a zero-balance goal and
  a value beyond float precision ([test_money.py:46-81](../../../ledger/tests/test_money.py)). The
  only general test checks the sum and non-negativity, not each share
  ([test_money.py:47-59](../../../ledger/tests/test_money.py)). The service-level sum test uses a
  single amount, 100 ([test_interest.py:33-37](../../../ledger/tests/test_interest.py)).
- **Undocumented edge: negative amounts are accepted by the function.** For a negative amount it
  returns shares that floor toward minus infinity (`-100` over `[1, 2, 3]` gives `[-17, -34, -49]`).
  The documented precondition `amount_minor > 0` is not enforced inside the function. Whether this is
  the intended fee semantics is not stated by the PRD (see Open Questions).

## Detailed Findings

### The split rule as implemented

- `split_proportionally(amount_minor, balances_minor)` computes `amount_minor * balance // total` for
  each balance ([money.py:36](../../../ledger/money.py)). This is integer floor division; there are
  no floats and no `Decimal` rounding on this path.
- The leftover is `amount_minor - sum(shares)` and is added to the index of the largest balance
  ([money.py:37-38](../../../ledger/money.py)). `max` returns the first maximal element, so ties go
  to the earliest index. Given the caller's ordering, that is the lowest `pk`.
- Preconditions are stated in the docstring: `amount_minor > 0`, every balance `>= 0`, and a positive
  total; the balance order must be stable ([money.py:29-33](../../../ledger/money.py)). The function
  does not check them. A zero total raises `ZeroDivisionError` from the division at
  [money.py:36](../../../ledger/money.py).
- **Caller** `apply_interest` ([goals.py:127](../../../ledger/goals.py)):
  - rejects `amount_minor <= 0` with `InterestRejected` ([goals.py:128-129](../../../ledger/goals.py));
  - locks goal rows ordered by `pk` before summing balances ([goals.py:132-134](../../../ledger/goals.py));
  - rejects a zero balance total ([goals.py:143-144](../../../ledger/goals.py));
  - calls the split with balances in `pk` order ([goals.py:146](../../../ledger/goals.py));
  - writes only positive shares ([goals.py:157](../../../ledger/goals.py)) inside `transaction.atomic`.

### Invariants the code guarantees by construction

These follow from the code at [money.py:36-38](../../../ledger/money.py) and hold for any integer amount
when the balance total is positive. The scope is this inspected function only; no other path was read.

- **Exact sum.** `shares[largest]` is set to `amount - sum(others' floors)`, so the returned shares sum
  to `amount_minor` exactly.
- **Leftover bound.** Each floor satisfies `x_i - 1 < floor(x_i) <= x_i`, where `x_i` is the exact
  proportional value. So the leftover `amount - sum(floors)` is in `[0, n)`, with `n` the number of
  balances.
- **Non-leftover shares are floors.** Every balance except the largest receives exactly
  `floor(amount * balance / total)`.

### Existing test coverage

Unit tests in [test_money.py:46-81](../../../ledger/tests/test_money.py) (`SplitProportionallyTests`,
`SimpleTestCase`, no database):

| Test | Asserts | Strength |
|---|---|---|
| `test_shares_sum_exactly_to_the_amount` (:47) | sum equals amount and every share `>= 0`, for 5 hand-picked cases | Sum only; per-share values not checked |
| `test_single_goal_receives_the_whole_amount` (:61) | `[1000]` for one balance | Trivial case |
| `test_uneven_division_leftover_goes_to_the_largest_balance` (:64) | `[16, 33, 51]` for `100` over `[1, 2, 3]` | Hand-computed exact values |
| `test_tie_for_largest_gives_the_leftover_to_the_earlier_index` (:68) | `[4, 1, 2]` for `7` over `[5, 3, 5]` | Hand-computed; tie rule |
| `test_equal_balances_give_the_leftover_to_the_first` (:72) | `[2, 1]` for `3` over `[1, 1]` | Hand-computed; tie rule |
| `test_zero_balance_goal_receives_a_zero_share` (:75) | `[0, 30, 70]` | Hand-computed |
| `test_stays_exact_beyond_float_precision` (:78) | `[2**52+1, 2**52]` for `2**53+1` over `[1, 1]` | Hand-computed; integer exactness |

Hand-computed expected values are not produced by re-running the formula, so they do not mirror the
implementation. Nothing tests the negative-amount path, a zero total at function level, or a
per-share check across many inputs.

Service-level coverage in [test_interest.py:14-124](../../../ledger/tests/test_interest.py)
(`ApplyInterestTests`, `TestCase`, real database):

- `test_shares_sum_exactly_to_the_entered_amount` (:33): one amount (100) and one set of balances.
- `test_each_goal_receives_its_proportional_share_with_leftover_to_largest` (:39): `1000:2000:3000`
  with 100 gives `+16`, `+33`, `+51`.
- `test_split_uses_balances_at_entry_time_including_earlier_deposits` (:55): balances read at entry.
- `test_all_zero_balances_are_rejected_with_no_rows` (:69) and
  `test_zero_or_negative_amount_is_rejected_with_no_rows` (:84): rejection with no rows written.
- `test_failed_write_leaves_no_partial_rows_or_changed_balances` (:99): atomicity.
- `test_goal_row_is_locked_before_balance_is_summed` (:111): query order.

### Fee split: not implemented

- `Transaction.Kind` contains deposit, withdrawal and interest only ([models.py:23-26](../../../ledger/models.py)).
  The `amount_sign_matches_kind` check has three branches and no fee branch
  ([models.py:42-49](../../../ledger/models.py)).
- A search of `ledger/` and `money_allocation/` for `fee` (case-insensitive, Python and HTML) returns no
  matches.
- Roadmap S-06 `maintenance-fee-split` is `proposed` and depends on S-05
  ([roadmap.md:74](../../foundation/roadmap.md)). Its outcome is to deduct a fee across goals in proportion
  to each goal's balance ([roadmap.md:264-266](../../foundation/roadmap.md)).
- The PRD requires that a fee split produce negative per-goal adjustments, and that a fee is refused
  when it is zero-balance or exceeds the total across goals ([prd.md:186-203](../../foundation/prd.md)).

### PRD rule and the archived decisions

- PRD: each share rounds down to the smallest unit; the leftover goes to the goal with the largest
  balance; shares sum exactly to the amount entered ([prd.md:197-201](../../foundation/prd.md)). The PRD
  names no tie rule for the largest balance.
- Archived plan decision: equal largest balances go to the earliest goal in `pk` order, with no extra
  sort key. Recorded as a deliberate choice, not derived from the PRD
  ([archive plan.md:50](../../archive/2026-10-14-interest-capitalization-split/plan.md),
  [plan-brief.md:31](../../archive/2026-10-14-interest-capitalization-split/plan-brief.md)). This
  settles the tie rule that risk #2's guidance asked research to confirm.
- Archived plan contract states the preconditions `amount_minor > 0`, balances `>= 0`, total `> 0`, and
  that the caller enforces the zero-total rejection
  ([archive plan.md:68](../../archive/2026-10-14-interest-capitalization-split/plan.md)). The code matches
  this: the function does not enforce them, and the caller does ([goals.py:128](../../../ledger/goals.py),
  [goals.py:143](../../../ledger/goals.py)).

## Code References

- `ledger/money.py:28-38` - `split_proportionally`: floor shares, leftover to first largest balance.
- `ledger/money.py:29-33` - docstring: rounding, tie rule, stable-order requirement, preconditions.
- `ledger/goals.py:127-160` - `apply_interest`: positive-amount guard, row locks, zero-total guard, split call,
  positive-share write.
- `ledger/models.py:23-26` - `Transaction.Kind` (no fee kind).
- `ledger/models.py:42-49` - `amount_sign_matches_kind` check constraint.
- `ledger/tests/test_money.py:46-81` - split unit tests (hand-computed cases).
- `ledger/tests/test_interest.py:33-37` - single-amount sum test at the service level.
- `ledger/tests/test_interest.py:39-46` - per-goal exact shares for `1000:2000:3000`.
- `scripts/test.sh` - canonical `manage.py test` wrapper; CI runs `uv run python manage.py test --verbosity 2`
  ([tests.yml:91](../../../.github/workflows/tests.yml)).
- `.github/workflows/tests.yml:72` - `uv run mypy .`; `ledger.money` is held to `disallow_untyped_defs`
  (per [AGENTS.md](../../../AGENTS.md) and [pyproject.toml](../../../pyproject.toml)).

## Architecture Insights

- The split is a pure, DB-free function, so unit tests can exercise the rounding and tie rules directly.
  The service layer only adds balance reads, locks and writes ([goals.py:127-160](../../../ledger/goals.py)).
- Integer minor units are used throughout the split path ([money.py:36](../../../ledger/money.py)). Decimal
  conversion happens only at the edges (`from_decimal`, `to_decimal`, [money.py:15-25](../../../ledger/money.py)).
- The fee split is designed to reuse this function; its sign handling is the unresolved part (see Open
  Questions).

## Historical Context (from prior changes)

- `context/archive/2026-10-14-interest-capitalization-split/reviews/impl-review.md:59` - reviewer note
  "Shares always sum to the entered amount." **Partially supported**: confirmed by the code path at
  [money.py:38](../../../ledger/money.py) for any integer amount with a positive total. The review text does not
  bound "always" to positive amounts.
- `context/archive/2026-10-14-interest-capitalization-split/reviews/impl-review.md:59` - "gives the leftover to
  the first largest balance (ties go to the first goal)". **Supported** for the inspected path; both tie
  tests exist at [test_money.py:68-73](../../../ledger/tests/test_money.py).
- `context/archive/2026-10-14-interest-capitalization-split/plan.md:68` - preconditions. **Supported as a
  documented precondition; not enforced inside the function** (see Detailed Findings).
- `context/archive/2026-10-14-interest-capitalization-split/reviews/impl-review.md` (F3) - notes the caller's
  `amount_minor <= 0` guard is defensive. Consistent with this research: the guard is the only enforcement of
  the positive-amount precondition.
- `context/foundation/test-plan.md` §6.1 - "TBD — see §3 Phase 1". Phase 1 must fill this cookbook entry.

## Related Research

None. No other research artifacts exist under `context/changes/**/research.md` or
`context/archive/**/research.md` for the split.

## Lessons applied

Checked [context/foundation/lessons.md](../../foundation/lessons.md). None of its five entries (signal and
closure wiring, terminal reuse, service health checks, stale bytecode, reused framework surfaces) concerns
money arithmetic, so none changes this research.

## Open Questions

1. **Scope of Phase 1 fee guardrails: decided.** The user chose to cover only the interest path and the
   shared split function now. Fee guardrails wait for S-06 (`maintenance-fee-split`), and the
   test-plan Phase 1 row should be reconciled to say so.

2. **Rounding direction for negative (fee) amounts.** The PRD says "rounded down to the smallest unit" but
   does not say whether that means toward zero or toward minus infinity for a negative share. The current
   function floors toward minus infinity: `split_proportionally(-100, [1, 2, 3])` returns
   `[-17, -34, -49]` (exact values `-16.67`, `-33.33`, `-50`). This is a sign-convention question for S-06 and
   should be settled before Phase 1 pins a negative-amount test.
3. **Where the positive-amount precondition is enforced.** Today only `apply_interest` enforces it
   ([goals.py:128](../../../ledger/goals.py)). Whether Phase 1 adds a guard inside `split_proportionally`
   (a change to production code) or only tests the existing behaviour is a planning choice.
4. **Oracle for the invariant test.** To avoid mirroring the formula (risk #2 anti-pattern), the plan can
   check the invariants above instead of re-deriving `//`: exact sum; each non-leftover share equals the
   floor of the exact `Fraction`; leftover in `[0, n)`; and the leftover recipient is the first maximal
   balance. Hand-computed cases stay as regression anchors. Note that a probe run during this research used
   the same `//` formula as the implementation, so it demonstrates consistency only, not independent proof.
5. **Test layer.** Phase 1 is planned as unit tests. The sum-and-largest rules need no database, so
   `SimpleTestCase` in [test_money.py](../../../ledger/tests/test_money.py) is the natural home. The
   service-level tests in `test_interest.py` already cover the interest path end to end.
