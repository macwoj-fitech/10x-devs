# Saver creates a goal and sees balances and the total Implementation Plan

## Overview

Roadmap slice S-03: a signed-in saver creates named savings goals (with an optional starting amount) and sees each goal's balance and the total across all their goals on the home page. This is the first slice that stores money, so it sets the data model that later slices (deposits, withdrawals, fee splits) build on. Balances are computed from transactions on read; no balance column is stored.

## Current State Analysis

- `ledger/models.py` is empty and `ledger/migrations/` contains only `__init__.py`. This slice creates the first migration, `0001_initial`.
- `ledger/views.py` `HomeView` is a `TemplateView` under `SaverRequiredMixin`, rendering `ledger/home.html`. `ledger/urls.py` maps `""` to it as `name="home"`.
- `ledger/templates/ledger/home.html` shows the signed-in username, a POST sign-out form, and the password-change link. It has no goal content yet.
- `ledger/money.py` is the single money boundary: `from_decimal(Decimal) -> int` refuses floats, non-finite values, and more than two decimal places; `to_decimal(int) -> Decimal` quantizes to 0.01.
- `ledger/admin.py` registers only Django's `User` (through `ProtectedUserAdmin`). The built-in admin is the reused surface, so `Goal` and `Transaction` must not be registered there.
- `ledger/access.py` `SaverRequiredMixin` redirects anonymous users to login, raises `PermissionDenied` for the protected admin, and adds never-cache headers.
- Test conventions: `ledger/tests/test_saver_auth.py` `SaverTestCase` overrides the admin env-derived settings with test credentials, runs `sync_admin_account('default')` in `setUp`, and sets `self.admin_user` and `self.saver`. `money_allocation/test_runner.py` supplies a fast password hasher.
- Verification gates: `scripts/verify.sh` (lint, typecheck, check, test; ends in `VERDICT: ALL GATES PASSED` or `VERDICT: FAILED`). Lint is ruff with `E,F,I,B,UP` at line length 100. Typecheck is mypy with `ledger.money` held to `disallow_untyped_defs`.
- Database: MariaDB 10.5 only (see `AGENTS.md`). No SQLite fallback.

### Key Discoveries:

- `ledger/models.py` is empty; `0001_initial` is the first migration, so `makemigrations ledger` produces it. Do not hand-write it.
- MariaDB's default collation (`utf8mb4_general_ci`) is case-insensitive. A unique index on `(saver, name)` therefore rejects `Holiday` after `holiday`. The form's pre-check uses `name__iexact` to match. Phase 2 tests this.
- `ledger/admin.py` already re-registers `User` with guarded permissions. Any new model registered there would expose saver financial data to the admin, which the PRD forbids.
- `SaverRequiredMixin` already enforces saver-only access and never-cache. New saver views must reuse it rather than re-implement checks.
- The POST for goal creation goes to `/`, the existing `HomeView`. Routing does not change.

## What We're NOT Doing

- No goal rename, edit, or delete (later slices; `Goal` deletion is PROTECTed).
- No deposits, withdrawals, or fee/interest entries after creation (S-04 and later). The only transaction written here is the starting-amount deposit.
- No goal history or transaction list view.
- No stored balance column. The balance is always the sum of the goal's transactions.
- No admin registration of `Goal` or `Transaction`.
- No targets, progress bars, or charts.
- No new URL routes, settings, or environment variables.
- No change to `ledger/money.py`.

## Implementation Approach

Phase 1 defines the two models and their constraints, and generates the migration. Phase 2 adds the form and a single write service (`ledger/goals.py`) that creates a goal and its optional starting deposit atomically. Phase 3 turns `HomeView` into the goal list, total and create form, all computed in one query path. Phase 4 adds the cross-cutting isolation and admin-privacy tests that the earlier phases cannot cover alone.

All queries filter by `saver=request.user`. The saver is never read from POST data. Money crosses the boundary only through `from_decimal` on input and `to_decimal` on output; the template performs no money arithmetic.

## Critical Implementation Details

- **Name uniqueness is case-insensitive.** The unique constraint and the form's `name__iexact` check must agree, and both depend on the column collation. Phase 1's manual step records the actual collation; Phase 2's test confirms `holiday` collides with `Holiday`.
- **Deletion is PROTECTed.** `Goal.saver` and `Transaction.goal` use `on_delete=PROTECT`. Deleting a saver who has goals raises `ProtectedError`. S-09 (admin deletes saver account) must choose its cascade behavior explicitly. Phase 1 tests this.
- **Goal and starting deposit are one atomic write.** `create_goal` wraps both inserts in `transaction.atomic()`. The view catches `IntegrityError` for the race between the pre-check and the insert, outside the atomic block, and shows the duplicate-name error.

## Phase 1: Models and migration

### Overview

Define `Goal` and `Transaction`, enforce the database invariants, generate `0001_initial`, and confirm that the admin does not expose either model.

### Changes Required:

#### 1. Models

**File**: `ledger/models.py`

**Intent**: Add the two domain models with the constraints that protect money and ownership at the database level.

**Contract**:
- `Goal`: `saver` (FK to `settings.AUTH_USER_MODEL`, `PROTECT`, `related_name="goals"`), `name` (`CharField`, `max_length=100`), `created_at` (`auto_now_add`). `Meta.constraints` includes `UniqueConstraint(fields=["saver", "name"], name="unique_goal_name_per_saver")`. `Meta.ordering = ["created_at", "id"]`.
- `Transaction`: `goal` (FK to `Goal`, `PROTECT`, `related_name="transactions"`), `kind` (`CharField`, `max_length=20`, `TextChoices` with the single value `DEPOSIT = "deposit"`), `amount_minor` (`BigIntegerField`, signed integer minor units), `created_at` (`auto_now_add`). `Meta.constraints` includes `CheckConstraint(condition=~Q(kind="deposit") | Q(amount_minor__gt=0), name="deposit_amount_positive")`.
- The amount is signed so that later withdrawals can be negative. This slice writes only positive deposits.

#### 2. Migration

**File**: `ledger/migrations/0001_initial.py`

**Intent**: Generated by `makemigrations`, not written by hand. It creates both tables with the unique and check constraints.

**Contract**: Produced by `uv run python manage.py makemigrations ledger`. Depends on `migrations.swappable_dependency(settings.AUTH_USER_MODEL)`.

#### 3. Model tests

**File**: `ledger/tests/test_goal_models.py`

**Intent**: Pin the database invariants so later slices cannot silently weaken them.

**Contract**: Test cases:
- Same `(saver, name)` twice raises `IntegrityError`; the same name for two savers is allowed.
- A deposit with `amount_minor <= 0` raises `IntegrityError`; a zero or negative value is allowed only for non-deposit kinds (none exist yet, so this asserts the constraint shape).
- Deleting a saver who owns a goal raises `ProtectedError`.
- Deleting a goal that has transactions raises `ProtectedError`.

### Success Criteria:

#### Automated Verification:

- Migration is in sync with models: `uv run python manage.py makemigrations --check --dry-run` exits 0.
- Model tests pass: `scripts/test.sh ledger.tests.test_goal_models`.
- Lint, typecheck and check gates pass: `scripts/lint.sh`, `scripts/typecheck.sh`, `scripts/check.sh`.

#### Manual Verification:

- Apply the migration to the local MariaDB (`docker compose up -d`, then `uv run python manage.py migrate`) and run `SHOW CREATE TABLE ledger_goal;`. Confirm the unique key on `(saver_id, name)` and the collation of `name` (expected `utf8mb4_general_ci`). Record the result in the phase review.
- Run `SHOW CREATE TABLE ledger_transaction;` and confirm the `deposit_amount_positive` CHECK constraint is present.

**Implementation Note**: After completing this phase and all automated verification passes, pause for manual confirmation before proceeding.

---

## Phase 2: Create a goal with an optional starting deposit

### Overview

Add the form and the single write path. No view changes in this phase.

### Changes Required:

#### 1. Goal form

**File**: `ledger/forms.py`

**Intent**: Validate a goal name and an optional starting amount, and convert the amount to minor units at the boundary.

**Contract**: `GoalForm(forms.Form)`, constructed with `saver` as a keyword argument.
- `name`: `CharField(max_length=100, required=True)`; Django strips whitespace by default, so whitespace-only input becomes blank and is rejected.
- `starting_amount`: `DecimalField(required=False, min_value=Decimal("0"), max_digits=14, decimal_places=2)`.
- `clean_name`: rejects a name where `Goal.objects.filter(saver=saver, name__iexact=name).exists()` is true, with the message "You already have a goal with this name."
- `clean_starting_amount`: returns `0` for `None`, otherwise `from_decimal(value)` (`int` minor units). `from_decimal` is the only conversion.

#### 2. Write service

**File**: `ledger/goals.py` (new)

**Intent**: One function owns creating a goal and its optional starting deposit, so the two rows are written together or not at all.

**Contract**:
- `create_goal(saver: User, name: str, starting_minor: int) -> Goal` wraps the work in `transaction.atomic()`. It creates the `Goal`; if `starting_minor > 0`, it also creates one `Transaction(kind=DEPOSIT, amount_minor=starting_minor)`. It returns the goal. It does not catch `IntegrityError`; the caller does.
- `goals_with_balances(saver: User) -> list[Goal]` returns the saver's goals in `Meta.ordering`, annotated with `balance_minor = Coalesce(Sum("transactions__amount_minor"), Value(0))`. Filter by `saver` in this query; no other path reads goals.

#### 3. Tests

**File**: `ledger/tests/test_goal_creation.py`

**Intent**: Cover the form rules and the atomic write.

**Contract**: Test cases:
- Blank and whitespace-only names are rejected; a 101-character name is rejected; a trimmed 100-character name is accepted.
- `holiday` is rejected when `Holiday` already exists for the same saver; the same name is accepted for a different saver.
- Blank or `0` starting amount: goal created, zero transactions. `12.50`: one deposit of `1250`. `12.505`, `-1`, and `abc` are rejected.
- If the deposit insert raises (patch `Transaction.objects.create`), no `Goal` row remains.

### Success Criteria:

#### Automated Verification:

- Form and service tests pass: `scripts/test.sh ledger.tests.test_goal_creation`.
- Case-insensitive duplicate rejection holds on MariaDB: covered by the `holiday`/`Holiday` case above in the same run.
- Lint, typecheck and check gates pass: `scripts/lint.sh`, `scripts/typecheck.sh`, `scripts/check.sh`.
- Full suite still passes: `scripts/test.sh`.

## Phase 3: Goals list, total and create form on the home page

### Overview

Turn `HomeView` into the saver's goal page. The same URL serves the list (GET) and the create action (POST).

### Changes Required:

#### 1. Home view

**File**: `ledger/views.py`

**Intent**: `HomeView` keeps `SaverRequiredMixin` and gains GET context and POST handling.

**Contract**:
- `get_context_data` provides `goal_rows` (a list of goal name plus `to_decimal(goal.balance_minor)`), `total` (`to_decimal` of the sum of `balance_minor` across the saver's goals), and `form` (a `GoalForm` unless one is passed back after an invalid POST).
- `post`: builds `GoalForm(request.POST, saver=request.user)`. On valid input it calls `create_goal`, catches `IntegrityError` (race with a concurrent duplicate) and re-renders with a form error, and on success redirects to `home` (POST-redirect-GET). On invalid input it re-renders with status 200 and the form errors.
- The saver is `request.user`. No POST field selects an owner.

#### 2. Home template

**File**: `ledger/templates/ledger/home.html`

**Intent**: Show the goals, the total, the empty state and the create form. Keep the existing greeting, sign-out form and password link unchanged.

**Contract**: Renders `goal_rows` as a list with name and balance; shows `total` labelled "Total"; shows "You have no goals yet." when `goal_rows` is empty; renders `form` with `{% csrf_token %}` and POSTs to `{% url 'home' %}`, with field and non-field errors. Names are output with autoescaping (the default). No arithmetic in the template.

#### 3. Home tests

**File**: `ledger/tests/test_home_goals.py`

**Intent**: Cover the rendered list, total, empty state, redirect and invalid-input behavior.

**Contract**: Use the `SaverTestCase` setup pattern from `ledger/tests/test_saver_auth.py` (copy the pattern rather than importing the class, to avoid double collection). Test cases:
- A new saver with no goals sees "You have no goals yet." and a total of `0.00`.
- Two goals with starting amounts `12.50` and `3.00` show balances `12.50` and `3.00` and total `15.50`.
- A valid POST creates the goal, redirects to `/`, and the goal appears on the following GET.
- An invalid POST returns 200, shows the error, creates nothing, and still lists existing goals.
- A goal name containing `<b>x</b>` renders escaped, not as markup.

### Success Criteria:

#### Automated Verification:

- Home tests pass: `scripts/test.sh ledger.tests.test_home_goals`.
- Lint, typecheck and check gates pass: `scripts/lint.sh`, `scripts/typecheck.sh`, `scripts/check.sh`.
- Full suite still passes: `scripts/test.sh`.

#### Manual Verification:

- Run the app locally (`scripts/launch_locally.sh`), sign in as a saver, create two goals with starting amounts, and confirm each balance and the total are correct.
- Reload the page and confirm the goals and total persist.
- A brand-new saver account shows the empty state and a total of `0.00`.

**Implementation Note**: After completing this phase and all automated verification passes, pause for manual confirmation before proceeding.

---

## Phase 4: Isolation and admin-privacy tests

### Overview

Prove the cross-cutting guarantees: savers see only their own data, the admin is blocked from the new view, anonymous users are sent to login, and the built-in admin does not expose the new models.

### Changes Required:

#### 1. Isolation and access tests

**File**: `ledger/tests/test_goal_isolation.py`

**Intent**: Lock in the ownership and access rules that the PRD and `AGENTS.md` require.

**Contract**: Test cases:
- Saver B's home page does not contain saver A's goal name, balance, or total, and B's total is `0.00` when B has no goals.
- The protected admin gets 403 on GET `/` and on POST `/` with valid goal data; no goal is created.
- Anonymous GET and POST `/` redirect to the login URL; no goal is created.
- `admin.site.is_registered(Goal)` and `admin.site.is_registered(Transaction)` are both false.
- GET `/admin/ledger/goal/` and `/admin/ledger/transaction/` return 404.

#### 2. Admin `Group` unregister (addendum, added during implementation)

**File**: `ledger/admin.py`

**Intent**: Django auto-registers `Group`; unregister it so the admin lists only `User`, as manual check 4.3 requires.

**Contract**: `admin.site.unregister(Group)` after the `User` registration.

### Success Criteria:

#### Automated Verification:

- Isolation tests pass: `scripts/test.sh ledger.tests.test_goal_isolation`.
- Full verification passes: `scripts/verify.sh` prints `VERDICT: ALL GATES PASSED` and exits 0.

#### Manual Verification:

- Sign in to the Django admin as the protected admin and confirm only the `User` model is listed; no Goal or Transaction entry appears.

**Implementation Note**: After completing this phase and all automated verification passes, pause for manual confirmation before closing the change.

---

## Testing Strategy

### Unit Tests:

- Model constraints: duplicate names, deposit positivity, PROTECT on saver and goal deletion (`test_goal_models`).
- Form rules and atomic write, including the case-insensitive duplicate and the rollback path (`test_goal_creation`).

### Integration Tests:

- Home page GET and POST, redirect, invalid input and escaping (`test_home_goals`).
- Ownership, admin blocking, anonymous redirect and admin registration (`test_goal_isolation`).

### Manual Testing Steps:

1. Sign in as a new saver; confirm the empty state and `0.00` total.
2. Create a goal with `12.50`; confirm balance `12.50` and total `12.50`.
3. Create a second goal with no starting amount; confirm balance `0.00` and total unchanged.
4. Try a duplicate name in a different letter case; confirm the error.
5. Sign in as the admin; confirm only `User` appears in the admin.

## Performance Considerations

The home page runs one annotated query for goals and sums totals in Python. This is adequate for a per-saver goal count in the tens. No caching is added.

## Migration Notes

`0001_initial` is the first migration for the `ledger` app. There is no existing data to migrate. Applying it on production requires the normal deploy path (see `AGENTS.md`, Deploy).

## References

- Roadmap slice: `context/foundation/roadmap.md` (S-03, `goals-with-balances`)
- PRD requirements: FR-006, FR-008, NFR privacy (`context/foundation/prd.md`)
- Access pattern: `ledger/access.py` `SaverRequiredMixin`
- Prior plan style: `context/archive/2026-10-09-saver-sign-in-and-password-change/plan.md`
- Admin-registration constraint: `context/archive/2026-10-02-admin-creates-saver-account/plan.md`

## Progress

> Convention: `- [ ]` pending, `- [x]` done. Append ` — <commit sha>` when a step lands. Do not rename step titles. See `references/progress-format.md`.

### Phase 1: Models and migration

#### Automated

- [x] 1.1 Migration is in sync with models: `makemigrations --check --dry-run` exits 0 — 98ad6ab
- [x] 1.2 Model tests pass: `scripts/test.sh ledger.tests.test_goal_models` — 98ad6ab
- [x] 1.3 Lint, typecheck and check gates pass — 98ad6ab

#### Manual

- [x] 1.4 `SHOW CREATE TABLE ledger_goal` shows the unique key on `(saver_id, name)` and the `name` collation; recorded — 98ad6ab
- [x] 1.5 `SHOW CREATE TABLE ledger_transaction` shows the `deposit_amount_positive` CHECK constraint — 98ad6ab

### Phase 2: Create a goal with an optional starting deposit

#### Automated

- [x] 2.1 Form and service tests pass: `scripts/test.sh ledger.tests.test_goal_creation` — de94e6d
- [x] 2.2 Case-insensitive duplicate rejection holds on MariaDB (`holiday` rejected after `Holiday`) — de94e6d
- [x] 2.3 Lint, typecheck and check gates pass — de94e6d
- [x] 2.4 Full suite passes: `scripts/test.sh` — de94e6d

### Phase 3: Goals list, total and create form on the home page

#### Automated

- [x] 3.1 Home tests pass: `scripts/test.sh ledger.tests.test_home_goals` — f6e04c2
- [x] 3.2 Lint, typecheck and check gates pass — f6e04c2
- [x] 3.3 Full suite passes: `scripts/test.sh` — f6e04c2

#### Manual

- [x] 3.4 Two goals with starting amounts show correct balances and total in the local app — f6e04c2
- [x] 3.5 Goals and total persist after reload — f6e04c2
- [x] 3.6 A new saver account shows the empty state and `0.00` — f6e04c2

### Phase 4: Isolation and admin-privacy tests

#### Automated

- [x] 4.1 Isolation tests pass: `scripts/test.sh ledger.tests.test_goal_isolation` — c39740d
- [x] 4.2 Full verification passes: `scripts/verify.sh` prints `VERDICT: ALL GATES PASSED` — c39740d

#### Manual

- [x] 4.3 Django admin lists only `User`; no Goal or Transaction entry — d853de6
