# Maintenance fee split across goals Implementation Plan

## Overview

Roadmap S-06 (PRD FR-013). The saver records an account maintenance fee, and it is deducted
from their goals. The fee is recorded as negative `FEE` transactions, one per goal that gives
money. The fee is split by a rule that never overdraws a goal, unlike the interest rule. Entries
go through one "Add interest/fee" form on the home page, with a type choice and an amount.

The interest rule from S-05 stays exactly as shipped. Only the fee gets its own rule.

## Current State Analysis

The ledger already has the interest path from S-05. Interest is split by
`split_proportionally` in [money.py](/home/macwoj/playground/10xdevs/ledger/money.py) and
written by `apply_interest` in [goals.py](/home/macwoj/playground/10xdevs/ledger/goals.py).
That path locks the saver's goals, reads their balances, rejects an all-zero book, and writes
`INTEREST` rows that share one `entry_id`.

S-05's leftover rule (the remainder goes to the largest balance) cannot be reused for a fee. A fee
is a debit, so a share can be larger than the goal's balance. Example: `[1,1,1]` with fee 2 gives
`[2,0,0]`, which takes the first goal to -1. The PRD guardrail forbids that. The fee therefore
needs its own split rule.

Transactions are `Transaction.Kind` values `DEPOSIT`, `WITHDRAWAL` and `INTEREST`
([models.py](/home/macwoj/playground/10xdevs/ledger/models.py), lines 23–26). A check constraint
`amount_sign_matches_kind` (lines 42–48) enforces sign by kind, and interest must be positive.
A fee needs a new kind with negative `amount_minor`.

The home page form for interest is `InterestForm`
([forms.py](/home/macwoj/playground/10xdevs/ledger/forms.py), line 111). It POSTs to
`InterestView` ([views.py](/home/macwoj/playground/10xdevs/ledger/views.py), line 122) through
`path("interest/")` in [urls.py](/home/macwoj/playground/10xdevs/ledger/urls.py). The form lives
in [home.html](/home/macwoj/playground/10xdevs/ledger/templates/ledger/home.html), around lines
49–53.

### Key Discoveries:

- Goals sort by `created_at, id` through `Goal.Meta.ordering`
  ([models.py](/home/macwoj/playground/10xdevs/ledger/models.py), line 16). "Oldest" in this plan
  means the first goal in that order. The ordering is deterministic.
- The overdraw example above is a real defect. It is the reason for the separate fee rule.
- The existing tests `test_money.py` and `test_interest.py` describe the S-05 rule. They stay
  unchanged.

## Desired End State

When the saver submits an entry of type **Fee** on the home page, the amount is deducted from
their goals. The split follows the rule in Phase 1. Each goal receives a negative `FEE`
transaction. All rows of one fee share an `entry_id`. A goal never goes below zero. A fee equal to
the total is accepted, and goals can reach zero. A fee larger than the total, or entered when every
goal is at zero, is rejected with an error, and no rows are written.

Entering **Interest** through the same form works as before, with the S-05 rule.

Verification: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`. The manual checks in
Phase 3 pass.

## What We're NOT Doing

- **No change to the interest rule.** `split_proportionally` and its tests stay as shipped. The
  interest remainder still goes to the largest balance.
- **No recomputing of past entries.** Transactions are append-only. The new rule applies only to
  fee entries recorded after this change.
- **No clamping.** A fee larger than the total is rejected, not reduced.
- **No separate fee page or second form.** There is one form on the home page with an entry-type
  choice. This departs from the literal FR-013 wording "two distinct user-facing actions". The
  PRD business-logic section already describes a single entry with a type choice, and Phase 4
  amends FR-013 to match.
- **No goal-level fee.** A fee always applies across all goals.
- **No transaction history or create-goal page.** Those are S-07. This change removes nothing from
  the home-page POST handler, so S-07 keeps its own removal.

## Implementation Approach

Build the rule as a pure function first and test it in isolation. Then add the `FEE` kind and its
migration. Then add the service and the single form, which reuse the lock-then-read pattern from
`apply_interest`. Documentation comes last, once the code behaviour is final.

Fee shares are computed from integer minor units with no floats:

1. Compute the floor share for each goal, `floor(F · b_i / T)`, where `F` is the fee in minor units,
   `b_i` the goal's balance and `T` the total balance.
2. The remainder is `r = F − Σ floors`. Walk the goals oldest first. Each goal absorbs as many
   remainder units as it can, up to its room `b_i − floor_i`. The rest spills to the next goal.

Why the remainder always fits: the total room is `T − F + r`, which is at least `r` whenever
`F ≤ T`. A goal with a zero balance has no room, so it never receives. When `F = T`, every floor
equals its balance and `r = 0`.

## Critical Implementation Details

- **Read balances after locking.** `apply_fee` must lock the saver's goals (in `Goal` ordering)
  before it reads balances and computes shares, as `apply_interest` does. Otherwise a concurrent
  entry can change the split under the computation.
- **Fee rows are negative.** The split returns non-negative magnitudes. The service writes
  `-share` into `amount_minor`. The constraint requires it.

## Phase 1: Fee split rule

### Overview

Add the fee's split function as a pure, strictly typed function in `ledger/money.py`, with tests.
`split_proportionally` is not touched.

### Changes Required:

#### 1. Fee split function

**File**: `ledger/money.py`

**Intent**: Add `split_fee_oldest_first`, which divides a fee across goals using the rule above.
The module is held to `disallow_untyped_defs`, so the signature is fully typed.

**Contract**: Takes `amount_minor: int` and `balances_minor: list[int]`, with the balances listed
oldest first. Assumes `0 < amount_minor ≤ sum(balances_minor)`. Callers validate. Returns a list of
the same length with non-negative ints. The result sums to `amount_minor`. Each entry is at most its
balance, and a zero balance yields zero. The comment, if any, should explain why the remainder
always fits. Nothing else in the module changes.

#### 2. Fee split tests

**File**: `ledger/tests/test_money.py`

**Intent**: Pin the rule with fixed examples and a property check. Keep every existing
`split_proportionally` expectation unchanged.

**Contract**: Fixed cases include `[1,1,1]` with fee 2 giving `[1,1,0]`, `[5,5,5]` with fee 14 giving
`[5,5,4]`, and `F = T` returning the balances. Also a zero-balance goal in the middle, which never
receives. A seeded property check asserts that shares are non-negative, sum to `F`, never exceed
their balance, and match a reference oracle written as the plain loop.

### Success Criteria:

#### Automated Verification:

- Fee split tests pass: `scripts/test.sh ledger.tests.test_money`
- Lint and type checks pass: `scripts/lint.sh` and `scripts/typecheck.sh`

## Phase 2: FEE kind and migration

### Overview

Add the `FEE` transaction kind, allow negative `fee` amounts in the sign constraint, and generate
migration `0004`.

### Changes Required:

#### 1. Add the FEE kind

**File**: `ledger/models.py`

**Intent**: Add the fee to `Transaction.Kind` so that fee rows have their own kind.

**Contract**: `FEE = 'fee', 'Fee'` alongside the existing kinds at lines 23–26. Stored `amount_minor`
for a fee row is negative.

#### 2. Extend the sign constraint

**File**: `ledger/models.py`

**Intent**: Make the database refuse a fee row with a non-negative amount, as it does for the other
kinds.

**Contract**: Add `Q(kind='fee', amount_minor__lt=0)` to the OR chain in
`amount_sign_matches_kind` (lines 42–48). The name of the constraint does not change.

#### 3. Migration 0004

**File**: `ledger/migrations/0004_fee_kind.py`

**Intent**: Generate the migration with `makemigrations`, then review it. It covers the choices
change and the constraint replacement. Do not hand-write it.

**Contract**: Additive. It changes no existing rows, and existing data needs no backfill.

#### 4. Constraint tests

**File**: `ledger/tests/test_fee_kind.py`

**Intent**: Prove the constraint and the kind.

**Contract**: A fee row with a positive amount raises `IntegrityError`. A fee row with a negative
amount is accepted. Existing kinds keep their constraints.

### Success Criteria:

#### Automated Verification:

- No pending model changes: `set -a; . ./.env; set +a; uv run python manage.py makemigrations --check --dry-run`
- Constraint tests pass: `scripts/test.sh ledger.tests.test_fee_kind`

## Phase 3: Fee service and the single entry form

### Overview

Add `apply_fee`, replace the interest form with a single entry form that has a type choice, and
dispatch on that choice in the view.

### Changes Required:

#### 1. Fee service

**File**: `ledger/goals.py`

**Intent**: Add `apply_fee` next to `apply_interest`. It must lock, read, reject, split and write,
in that order.

**Contract**: `apply_fee(saver, amount_minor) -> UUID`. It locks the saver's goals in `Goal`
ordering, then reads the balances. It raises `FeeRejected` in two cases. If the total is zero, the
message is "There is no balance to take a fee from." If the amount exceeds the total, the message
is "The fee is more than the total across all goals." Shares come from
`split_fee_oldest_first`. It writes `FEE` rows with negative amounts and a shared `entry_id`. It
follows `apply_interest` for which goals get a row. It never clamps.

#### 2. Entry form

**File**: `ledger/forms.py`

**Intent**: Replace `InterestForm` with `EntryForm`. It has the entry-type choice and the amount,
and a single method returns minor units.

**Contract**: `entry_type` is a choice field with `interest` and `fee`. The default is `interest`.
`amount` is a `DecimalField` with `MIN_AMOUNT` as before. The conversion to minor units uses the
same path as today.

#### 3. Entry view

**File**: `ledger/views.py`

**Intent**: Rename `InterestView` to `EntryView`. It dispatches to `apply_interest` or `apply_fee`
on the chosen type. Both rejection types render the form with an error and write nothing.

**Contract**: `home_context` takes `entry_form` in place of `interest_form`. Keep the existing
rendering and redirect conventions.

#### 4. URL

**File**: `ledger/urls.py`

**Intent**: Move the endpoint to a name that fits both types.

**Contract**: `path("entries/", EntryView.as_view(), name="entries")` replaces the `interest/` path.
The `interest` URL name is retired. Any template reference is updated.

#### 5. Home-page form

**File**: `ledger/templates/ledger/home.html`

**Intent**: Replace the "Add interest" block with one "Add interest/fee" block. It needs the type
choice, the amount, and Apply. The double-submit guard stays.

**Contract**: Posts to `{% url 'entries' %}`. Renders the entry form's fields and errors.

#### 6. Tests

**File**: `ledger/tests/test_fee.py` and `ledger/tests/test_home_fee.py`

**Intent**: Cover the service and the form end to end. Update the existing interest tests to the new
URL and form name.

**Contract**: The service tests cover oldest-first spill, zero-total rejection, over-total
rejection, a fee equal to the total (goals reach zero), shared `entry_id`, and that no goal goes
negative across a random sequence of entries. The form tests cover a fee POST, a bad type, an
over-total error, and an interest POST through the same form. `test_interest.py` and
`test_home_interest.py` are updated to the renamed URL and form only. Their expected values do not
change.

### Success Criteria:

#### Automated Verification:

- Fee and entry tests pass: `scripts/test.sh ledger.tests.test_fee ledger.tests.test_home_fee ledger.tests.test_interest ledger.tests.test_home_interest`
- Full gate passes: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- The single form on the home page deducts a fee across goals, and the goal cards show the new
  balances
- An over-total fee shows the error, and no goal balance changes
- An interest entry through the same form still works as before

## Phase 4: Documentation

### Overview

Amend the PRD and AGENTS.md so they describe the implemented fee rule and the single entry form.
The interest rule stays as is.

### Changes Required:

#### 1. PRD FR-012, FR-013 and business logic

**File**: `context/foundation/prd.md`

**Intent**: Bring the requirement and the rounding rule into line with the code.

**Contract**: FR-013 describes one "Add interest/fee" entry with a type choice, replacing "two
distinct user-facing actions". The business-logic section splits the rounding rule into two parts.
Interest is unchanged, with the leftover to the largest balance. The fee is floor shares, with the
remainder oldest first and spill. Keep the reject rules for an all-zero book and for a fee above the
total.

#### 2. AGENTS.md domain rules

**File**: `AGENTS.md`

**Intent**: Keep agent guidance accurate for the fee rule.

**Contract**: The "Interest/fee split" bullet is split into an interest bullet, unchanged, and a fee
bullet with the oldest-first rule. The no-clamp and reject rules stay.

### Success Criteria:

#### Automated Verification:

- Full gate still passes: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`

#### Manual Verification:

- The PRD FR-013 and business-logic text match the implemented fee and the single form
- The AGENTS.md domain rules match the implemented interest and fee rules

## Testing Strategy

### Unit Tests:

- Fee split: fixed examples, the zero-balance goal, `F = T`, and the seeded oracle
- Constraint: `FEE` with a positive amount is rejected, and with a negative amount it is accepted

### Integration Tests:

- `apply_fee`: spill across goals, rejection cases, shared `entry_id`, never negative
- Home page: the fee POST and interest POST through the one form

### Manual Testing Steps:

1. Create three goals with balances 1, 1 and 1, then enter a fee of 0.02. Check the balances become
   1, 1 and 0 in the goal cards (the fee is 2 minor units).
2. Enter a fee greater than the total. Check the error appears and no balances change.
3. Enter interest through the same form. Check it is recorded and split as before.

## Performance Considerations

The split is linear in the number of goals. Each entry locks the saver's goals, as interest does.
No change to load is expected.

## Migration Notes

Migration `0004_fee_kind` is additive and touches no existing rows. The check constraint is
replaced, so run the migration with the database in a clean state. Past interest entries keep the
S-05 split.

## References

- Roadmap item: `context/foundation/roadmap.md` (S-06, lines 264–282)
- PRD: `context/foundation/prd.md` (FR-012, FR-013, business logic)
- Overdraw example: `ledger/money.py` `split_proportionally` (line 28)
- Interest service pattern: `ledger/goals.py` `apply_interest` (line 127)

## Progress

> Convention: `- [ ]` pending, `- [x]` done. Append ` — <commit sha>` when a step lands. Do not rename step titles. See `references/progress-format.md`.

### Phase 1: Fee split rule

#### Automated

- [x] 1.1 Fee split tests pass — 5fb42f7
- [x] 1.2 Lint and type checks pass — 5fb42f7

### Phase 2: FEE kind and migration

#### Automated

- [x] 2.1 No pending model changes after the FEE kind and constraint — ca392a2
- [x] 2.2 Constraint tests pass — ca392a2

### Phase 3: Fee service and the single entry form

#### Automated

- [x] 3.1 Fee and entry tests pass — a60eb7c
- [x] 3.2 Full gate passes — a60eb7c

#### Manual

- [x] 3.3 Single form deducts a fee across goals and shows the new balances — a60eb7c
- [x] 3.4 An over-total fee shows the error and changes no balance — a60eb7c
- [x] 3.5 Interest entry through the same form still works — a60eb7c

### Phase 4: Documentation

#### Automated

- [x] 4.1 Full gate still passes — 16195f8

#### Manual

- [x] 4.2 PRD FR-013 and business-logic text match the implemented fee and single form — 16195f8
- [x] 4.3 AGENTS.md domain rules match the implemented interest and fee rules — 16195f8
