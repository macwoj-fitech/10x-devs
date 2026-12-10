---
date: 2026-11-30T15:41:00+01:00
researcher: Maciej Wojtyś
git_commit: bea1c15
branch: add-place-and-time-where-money-is-deposited-2
repository: macwoj-fitech/10xdevs
topic: "What does adding a place and a saver-supplied time to deposits (S-07) touch in the current ledger, and what must be settled before planning?"
tags: [research, codebase, ledger, transaction, deposits, places, S-07]
status: complete
last_updated: 2026-11-30
last_updated_by: Maciej Wojtyś
---

# Research: Add place and time where money is deposited (S-07)

**Date**: 2026-11-30T15:41:00+01:00
**Branch**: add-place-and-time-where-money-is-deposited-2 @ `bea1c15`

## Research Question

Roadmap slice S-07 (`add-place-and-time-where-money-is-deposited`): deposits carry a place
(saver-managed list, retire only at zero money, reactivate later) and a saver-entered date and
time; every withdrawal names a place and is capped by the goal's balance in that place; the saver
can look up min and max deposited on a date at any current or past place. What does today's code
look like at each of those seams, and what is undecided?

## Summary

- The ledger has **no place concept and no per-place balance**. A balance is the sum of a goal's
  `Transaction.amount_minor` rows, computed in five spots in
  [goals.py](../../../ledger/goals.py) (`goals_with_balances` 23-27, `_balance_and_count` 46-51,
  the withdrawal cap 111-118, `apply_interest` 150-157, `apply_fee` 192-199). Every one of those
  reads is goal-wide.
- `Transaction.created_at` is `auto_now_add` ([models.py:42](../../../ledger/models.py)). A
  saver-entered deposit time cannot reuse it; a second timestamp column is needed (design
  inference, not a repo fact).
- **Main hazard — interest and fee rows have no place until S-14.** Interest and fee rows are split
  by goal-wide balance ([goals.py:141-221](../../../ledger/goals.py)). If withdrawals are capped by
  per-place balance while interest/fee rows carry no place, then on the inspected code path a fee
  lowers a goal's total without lowering any place balance, so a withdrawal capped by place balance
  can drive the goal total below zero. That breaks the AGENTS.md rule that withdrawals and fee
  splits never drive a goal negative. The roadmap orders S-07 before S-14 and does not address this
  gap (see Open Questions 1).
- The change is wide. Touch points found in the inspected code: `Transaction` model plus a new
  place model and migration; `create_goal`, `apply_movements`, the balance reads and (for S-14)
  the interest/fee functions in `goals.py`; `MovementsForm` and `GoalForm`; `MovementsView`,
  `GoalCreateView`, `HomeView`; `money.html` and `goal_create.html`; account deletion; and 12 test
  modules that call `create_goal`/`apply_movements`, plus PRD and AGENTS.md rule edits.
  The roadmap already says to split at plan time (`roadmap.md` S-07 Risk).
- Time-zone handling is trivially safe today: `TIME_ZONE = 'UTC'`, `USE_TZ = True`
  ([settings.py:156,160](../../../money_allocation/settings.py)), so a per-date lookup on the
  MariaDB connection needs no `CONVERT_TZ` (Django adds it only when the connection tz differs from
  the active tz: `django/db/backends/mysql/operations.py:93`). The saver-entered time will be read
  as UTC unless the plan introduces a per-saver zone, which no code or doc currently mentions.

## Detailed Findings

### Data model

- `Goal` (saver FK, name, `created_at`, nullable server-set `closed_at`) and `Transaction`
  (goal FK, `kind`, signed `amount_minor`, nullable `entry_id`, `created_at`) are the only two
  ledger models ([models.py:6-55](../../../ledger/models.py)).
- `Transaction.goal` and `Goal.saver` are `PROTECT` ([models.py:7-11,32-36](../../../ledger/models.py)),
  so any data-reset migration must delete transactions before goals, as
  [accounts.py:8-17](../../../ledger/accounts.py) already does for account deletion.
- The `amount_sign_matches_kind` check constraint ties deposit > 0, withdrawal < 0, interest > 0,
  fee < 0 ([models.py:45-54](../../../ledger/models.py)). It does not mention place or time.
- Latest migration is `0005_goal_closed_at` (`ledger/migrations/`); the next is `0006`. Migrations
  0002-0004 each remove and re-add `amount_sign_matches_kind` when a kind is added
  (`0002_withdrawal_kind.py`, `0003_interest_kind.py:13,27`, `0004_fee_kind.py:13,22`).
- Per-date min/max lookup: deposits are `kind='deposit'` rows with positive `amount_minor`. Interest
  is a separate kind, so excluding interest from "deposited" is natural in the schema (the roadmap
  leaves the "single deposit" reading unconfirmed, Open Question 5).

### Service layer ([goals.py](../../../ledger/goals.py))

- `create_goal` writes the starting amount as a `DEPOSIT` row with no other fields (lines 13-20).
  The roadmap decision requires it to take a place and a date/time too.
- `apply_movements` takes `deposits: dict[goal_id, amount]` and `withdrawals: dict[goal_id, amount]`
  (lines 90-134). A single dict key per goal means one deposit and one withdrawal per goal per
  call and no room for a place or time; the signature and its callers must change shape.
- Its withdrawal cap sums **all** the goal's transactions (lines 111-118). The new cap is "balance
  in that place", so this is the line that changes semantics.
- Locking: goals are `select_for_update` ordered by pk before any balance read (lines 96-99, and the
  same idiom in `close_goal`, `apply_interest`, `apply_fee`). A per-place balance must be read
  after the same goal lock, and retiring a place needs its own lock or the goal locks to avoid a
  race between "retire at zero" and a concurrent deposit (design inference).
- `apply_interest` / `apply_fee` operate on all active goals' goal-wide totals and create rows with
  no place (lines 141-221). `split_proportionally` / `split_fee_oldest_first`
  ([money.py:28-57](../../../ledger/money.py)) are pure over a list of balances and need no change
  for S-07; S-14 re-feeds them per-place balances.
- `close_goal` requires goal balance 0 ([goals.py:71-87](../../../ledger/goals.py)). If withdrawal
  is capped per place, every per-place balance of a goal is >= 0, so total 0 implies every place is 0
  for this path (inference from the cap; it does not hold once unplaced interest/fee rows exist, see below).
- `goals_with_balances` annotates a goal-wide `Sum` for active goals only (lines 23-27).

### Interaction with interest and fees (unplaced rows)

- Under the current code every interest/fee row is stored without a place
  ([goals.py:162-171,206-217](../../../ledger/goals.py)). The roadmap defers placing them to S-14
  (`roadmap.md` S-14 Outcome) and says pre-S-07 interest/fee rows are discarded in the reset.
- Consequences if S-07 ships alone with place-capped withdrawals (inference, this code path):
  1. interest earned is in no place, so it can never be withdrawn;
  2. a fee reduces the goal total only, so sum of place balances can exceed the goal total, and
     withdrawing the full place balance makes the goal total negative.
- Both are consistent with the roadmap's own note that S-14 "re-aims the delivered split", but
  the roadmap does not say whether S-07 is deployable by itself.

### Forms and views ([forms.py](../../../ledger/forms.py), [views.py](../../../ledger/views.py))

- `MovementsForm` builds `action_<goal>` + `amount_<goal>` fields per active goal, one row per
  goal ([forms.py:31-85](../../../ledger/forms.py)). Adding a place and a time to each row means
  two more fields per goal row, or a different page shape; the template is a table with one row per
  goal ([money.html:13-33](../../../ledger/templates/ledger/money.html)) with a JS `onchange` that
  disables the amount input ([forms.py:25-28](../../../ledger/forms.py)).
- `GoalForm` has name + optional starting amount ([forms.py:88-108](../../../ledger/forms.py)); the
  starting amount needs a place and time fields, required only when the amount is non-zero (design
  inference).
- `EntryForm` (interest/fee) has no place ([forms.py:114-123](../../../ledger/forms.py)); unchanged
  by S-07, reshaped by S-14.
- Views: `HomeView` shows per-goal balances only ([views.py:83-102](../../../ledger/views.py)),
  `MovementsView` posts the form ([views.py:142-165](../../../ledger/views.py)),
  `GoalCreateView` ([views.py:105-129](../../../ledger/views.py)). No view or URL exists for a places
  list or a per-date lookup; routes are in [urls.py:17-37](../../../ledger/urls.py). New pages
  required by the slice: place list/create/retire/reactivate, and the date lookup.
- Existing UI rules to follow: plain CSS tokens/components, no `style=`, UI reviewed on
  `/ui/kitchen-sink/` (AGENTS.md "UI"); tests assert text and order, not tag markup.

### Time and time zones

- Saver-supplied datetimes arrive naive from a form; with `USE_TZ = True` Django interprets them in
  the active zone, which is `UTC` ([settings.py:156,160](../../../money_allocation/settings.py)). No per-user zone exists.
  A date-only lookup ("any day") therefore means a UTC day unless the plan says otherwise.
- `__date` lookups on MySQL/MariaDB add `CONVERT_TZ` only when the connection tz name differs from the
  tz being queried (`.venv/.../mysql/operations.py:93`); with both UTC, no tz tables are needed.
- Future-dated deposits: nothing in the roadmap or PRD says whether a future date/time is allowed.

### Existing tests and blast radius

- Test modules that call `create_goal` / `apply_movements` (12): `test_accounts`, `test_admin_http`,
  `test_fee`, `test_goal_closing`, `test_goal_creation`, `test_goal_isolation`, `test_home_fee`,
  `test_home_goals`, `test_home_interest`, `test_home_movements`, `test_interest`, `test_movements`
  (grep over `ledger/tests`). Three modules also construct `Transaction` rows directly (via `Transaction(` or
  `Transaction.objects.create`): `test_goal_models`, `test_fee_kind`, `test_movements:124`. A required place on `Transaction` or a changed
  `apply_movements`/`create_goal` signature breaks all of these at once.
- Tests run only against MariaDB 10.5 via `scripts/verify.sh` (AGENTS.md); the migration must be
  exercised there, not on SQLite.

### Account deletion and admin

- `delete_saver_account` deletes transactions then goals then the user
  ([accounts.py:8-17](../../../ledger/accounts.py)); a new `Place` model owned by a saver needs a
  step here (and in the admin deletion preview, [admin.py:49-65](../../../ledger/admin.py)) or user
  deletion fails/leaves rows, depending on the FK `on_delete` (design inference).
- The admin must still not read a saver's data (AGENTS.md "Access control model"); places are saver
  data, so no admin registration for the new model.

## Code References

- `ledger/models.py:25-55` - `Transaction` fields, `auto_now_add` `created_at`, sign constraint
- `ledger/goals.py:13-20` - starting amount recorded as a deposit with no place/time
- `ledger/goals.py:90-134` - `apply_movements`, withdrawal cap at 111-118
- `ledger/goals.py:141-221` - `apply_interest` / `apply_fee`, unplaced rows, goal-wide balances
- `ledger/money.py:28-57` - pure split functions (unchanged by S-07)
- `ledger/forms.py:31-85`, `88-108` - `MovementsForm`, `GoalForm`
- `ledger/views.py:55-70,142-165` - `money_context`, `MovementsView`
- `ledger/templates/ledger/money.html:13-33` - per-goal row table
- `ledger/accounts.py:8-17`, `ledger/admin.py:49-65` - deletion order and preview
- `money_allocation/settings.py:156,160` - `TIME_ZONE='UTC'`, `USE_TZ=True`

## Architecture Insights

- Money logic lives in `ledger/goals.py` as functions taking `saver`, locking goals first, then
  reading balances, then writing; views translate service exceptions into form errors. A place
  service should follow the same shape.
- Balances are always derived (`Sum`) and never stored, so per-place balances are another
  aggregation by `(goal, place)`; no denormalized column is needed (consistent with `goals.py`).
- Append-only is enforced by convention (no update/delete service), not by DB triggers; place
  retirement is a state change on the place, not on transactions, so it stays inside the rule.

## Historical Context (from prior changes)

- `context/archive/2026-11-30-close-goal-instead-of-delete/plan.md` - S-13 (done) already made closing keep transactions; supports "deposits stay on record". Its structure
  (3 phases: service, UI, docs+verification) is a template for splitting S-07.
- `context/archive/2026-10-13-deposits-and-withdrawals/` - original deposit/withdrawal slice; the
  per-goal-only, server-timestamp rules it implemented are what S-07 amends.
- `context/foundation/roadmap.md` S-07 (decisions 2026-11-26), MS-02, Open Question 5 - source of
  the place/time/data-reset decisions. Each decision there is **supported** by this research as
  implementable; the risk statement "Back-dating is the hazard" is **partial**: back-dating cannot
  change past splits because splits read current balances at record time and balances are
  order-independent sums ([goals.py:150-157,192-199](../../../ledger/goals.py)), but a back-dated
  deposit does appear earlier in any future date-ordered history (S-11).
- `context/foundation/prd.md:153-157,217-218,265-266` and `AGENTS.md` "Domain rules" still say
  "no saver-supplied or back-dated timestamps" and per-goal-only deposits: **contradicted** by the
  S-07 decision for deposits; **still correct** for withdrawals, interest and fees (roadmap S-07).

## Related Research

None applicable to places (no prior `research.md` mentions places).

## Open Questions

1. **Interim consistency before S-14.** Should S-07 ship together with S-14, or what happens to
   interest/fee rows and withdrawals of interest in between? Options: ship S-07 + S-14 as one
   release; cap withdrawals by place balance but let unplaced interest/fee rows form an "unplaced"
   remainder the saver may withdraw from any place; or temporarily keep goal-wide caps and add
   per-place caps in S-14. Needs a user decision before planning. Impact: determines the
   withdrawal rule and migration shape.
2. **Does the data reset also remove saver accounts?** Roadmap assumes accounts stay (S-07 Unknowns).
3. **Time zone of the saver-entered time**: UTC (current settings) or the saver's local zone? And
   may a deposit be dated in the future?
4. **Where does "date and time" live in the model** - a new `occurred_at` on `Transaction` (for
   deposits only, NULL otherwise) vs. on all kinds. Affects S-11 ordering ("in order" - by entry
   or by saver time?).
5. **"Min and max" meaning**: smallest/largest single deposit on that date per place (roadmap's
   assumption), across all goals or per goal? Include closed goals? Include starting amounts?
6. **Place identity rules**: unique name per saver (case-insensitive like goals?), max length, can a
   retired place's deposits still be looked up (yes per MS-02), can a place be deleted (not
   stated; assume no).
7. **Form shape**: one place and time for a whole batch of goal rows, or per row? Per row triples the
   fields on [money.html](../../../ledger/templates/ledger/money.html).
8. **Split at plan time**: roadmap suggests places + per-place balances first, lookup second.
