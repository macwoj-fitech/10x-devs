# Saver creates a goal and sees balances and the total — Plan Brief

> Full plan: `context/changes/goals-with-balances/plan.md`

## What & Why

Signed-in savers can create named savings goals, optionally with a starting amount, and see each goal's balance and the total across all their goals. This is roadmap slice S-03 and the first slice that stores money, so its data model is the base that deposits, withdrawals and fee splits will build on.

## Starting Point

The project has auth and saver access control (F-01, S-02), but no domain models. `ledger/models.py` is empty and `HomeView` only greets the saver. Money conversion (`ledger/money.py`) exists but nothing uses it for stored data yet.

## Desired End State

After signing in, a saver lands on the home page and sees their goals with balances, the total, and a form to add a goal. A new saver sees an empty state with a total of `0.00`. Other savers' goals never appear, and the built-in Django admin does not show goals or transactions.

## Key Decisions Made

| Decision | Choice | Why (1 sentence) | Source |
| --- | --- | --- | --- |
| Balance storage | Recomputed by summing the goal's transactions on read | No stored balance can drift from the transaction history | Plan |
| Duplicate goal names | Rejected per saver, case-insensitively, with a DB unique constraint plus a form check | Prevents confusing near-identical goals; the DB is the backstop | Plan |
| Name rules | Required, trimmed, max 100 characters | Keeps the display predictable and fits the column | Plan |
| `Transaction.kind` | Added now with the single value `deposit`; amount is signed | Later withdrawals need a kind and a negative sign without a schema change | Plan |
| Create route | POST to the existing `/` home view; no new URL | Keeps routing stable; the roadmap says S-03 replaces the home body | Plan |
| Admin exposure | `Goal` and `Transaction` never registered in admin | The built-in admin would otherwise expose saver finances to the admin | Plan |
| Deletion | `PROTECT` on saver and goal foreign keys | Append-only history; S-09 must choose cascade explicitly | Plan |

## Scope

**In scope:**
- `Goal` and `Transaction` models with DB constraints, and migration `0001_initial`
- Goal form with optional starting amount, and an atomic create service
- Home page with goal list, balances, total, empty state and create form
- Tests for models, creation, home behavior, ownership and admin privacy

**Out of scope:**
- Renaming, editing or deleting goals
- Deposits, withdrawals and fee/interest entries after creation
- Transaction history view
- Targets, progress bars, charts
- New URLs, settings or environment variables

## Architecture / Approach

`HomeView` (saver-only via `SaverRequiredMixin`) handles GET for the list and total and POST for creation. `ledger/goals.py` owns the write (goal plus optional starting deposit in one atomic block) and the balance query (`goals_with_balances`, annotated with a `Coalesce(Sum(...))`). `ledger/forms.py` converts input through `from_decimal`, and the view converts output through `to_decimal`. Every query filters by `request.user`.

## Phases at a Glance

| Phase | What it delivers | Key risk |
| --- | --- | --- |
| 1. Models and migration | `Goal`, `Transaction`, constraints, `0001_initial` | Collation is case-insensitive; must be verified on MariaDB |
| 2. Create a goal | Form, atomic create service, duplicate and amount rules | Partial write if the deposit fails; covered by a rollback test |
| 3. Home page | Goal list, total, empty state, create form | Template must do no money arithmetic |
| 4. Isolation and admin privacy | Cross-saver, admin-403, anonymous, admin-registration tests | Easy to miss an unscoped query; tested explicitly |

**Prerequisites:** F-01 and S-02 complete (done); MariaDB 10.5 running via `docker compose up -d`.
**Estimated effort:** About 2–3 sessions across 4 phases.

## Open Risks & Assumptions

- Duplicate-name matching depends on the MariaDB column collation. Phase 1 records it; Phase 2 tests it.
- `PROTECT` blocks saver deletion once a saver has goals, until S-09 defines the cascade. Admin deletion of such a saver will be refused.
- Balances are summed on every page load. Acceptable at this scale; revisit only if goal counts grow.

## Success Criteria (Summary)

- A saver can create goals, with or without a starting amount, and see correct balances and total.
- Savers see only their own goals; the admin gets 403 on the goal page and cannot see goal or transaction models.
- `scripts/verify.sh` prints `VERDICT: ALL GATES PASSED`.
