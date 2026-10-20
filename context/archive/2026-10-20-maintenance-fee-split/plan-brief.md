# Maintenance fee split across goals — Plan Brief

> Full plan: `context/changes/maintenance-fee-split/plan.md`

## What & Why

The saver records an account maintenance fee, and it is deducted from their goals (PRD FR-013,
roadmap S-06). The S-05 interest split cannot be reused as-is: its leftover rule can push a goal
below zero on a debit. The fee therefore gets its own split rule that never overdraws a goal.

## Starting Point

Interest entries work today. `split_proportionally` in `ledger/money.py` splits interest with the
leftover to the largest balance, and `apply_interest` in `ledger/goals.py` writes shared-`entry_id`
rows. The home page has an "Add interest" form, and transactions have kinds `deposit`,
`withdrawal` and `interest`. There is no fee kind yet.

## Desired End State

On the home page, one "Add interest/fee" form takes a type and an amount. A fee is deducted from
the goals as negative `FEE` rows that share one entry. No goal goes below zero. A fee equal to the
total is accepted, and goals can reach zero. A fee above the total, or entered when every goal is
at zero, is rejected with no rows written. Interest entered through the same form works as before.

## Key Decisions Made

| Decision                    | Choice                                              | Why (1 sentence)                                                                 | Source |
| --------------------------- | --------------------------------------------------- | -------------------------------------------------------------------------------- | ------ |
| Interest rule               | Unchanged (S-05, leftover to largest balance)       | Already shipped and tested; the user chose not to change it                      | Plan   |
| Fee rule                    | Floor shares, then remainder oldest first with spill | Each goal can absorb its share, so no goal goes negative                         | Plan   |
| Fee remainder destination   | Oldest goal first, spilling to the next-oldest      | Matches the S-05 approach but never overdraws                                    | Plan   |
| Fee storage                 | New `FEE` kind, negative amounts, shared `entry_id` | Keeps history readable and mirrors interest                                      | Plan   |
| Fee equal to total          | Accepted; goals can reach zero                      | The user accepted it; it is consistent with the rule                             | Plan   |
| Fee above total or all-zero | Rejected with an error; nothing written             | PRD guardrail: never clamp, never approximate                                    | Plan   |
| Entry placement             | One "Add interest/fee" form with a type choice      | Matches the PRD business logic; departs from FR-013 wording, so FR-013 is amended | Plan   |
| Sequencing                  | S-06 lands before S-07                              | S-07 removes the home-page POST handler, which S-06 only renames                 | Plan   |

## Scope

**In scope:**
- Pure fee split function with typed tests (`ledger/money.py`)
- `FEE` transaction kind, sign constraint and migration `0004`
- `apply_fee` service and the single entry form and view
- PRD FR-012/FR-013 and business-logic text, plus the AGENTS.md fee rule

**Out of scope:**
- Any change to the interest rule or its tests (S-05 stays as shipped)
- Recomputing past entries (transactions are append-only)
- Transaction history and the create-goal page (S-07)
- Goal-level fees; a fee always applies across all goals

## Architecture / Approach

Lock the saver's goals, read balances, reject if the book is empty or the fee exceeds the total,
then split and write. The split is a pure function on integer minor units: floor shares first,
then the remainder goes oldest first, each goal taking up to its room. The room always covers the
remainder, so no goal goes negative. Fee rows are negative and share an `entry_id`, the same
pattern as interest. The form and view dispatch on the entry type, and the endpoint is renamed to
`entries/`.

## Phases at a Glance

| Phase     | What it delivers                                      | Key risk                                              |
| --------- | ----------------------------------------------------- | ----------------------------------------------------- |
| 1. Fee split rule | Pure oldest-first fee split with tests           | Remainder logic must always fit; covered by a property check |
| 2. FEE kind and migration | `FEE` kind, sign constraint, migration `0004` | Migration must be reviewed, not hand-written          |
| 3. Fee service and single form | `apply_fee`, one entry form and view     | Renaming the URL and form; S-07 edits the same template |
| 4. Documentation | PRD FR-012/FR-013 and AGENTS.md match the code       | PRD now departs from FR-013 literal wording; must be amended |

**Prerequisites:** S-05 (interest split and `apply_interest`) is shipped.
**Estimated effort:** Four phases, each small and independently verifiable.
