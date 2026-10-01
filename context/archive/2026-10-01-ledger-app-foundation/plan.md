# Ledger App Foundation Implementation Plan

## Overview

Turn the already-existing `ledger` app into the money foundation for every later slice: a single
typed conversion boundary between what a saver types (a two-decimal `Decimal`) and what the
database stores (whole integer minor units), plus ruff and mypy running in CI beside the existing
MariaDB test job.

This is roadmap item **F-01** (`context/foundation/roadmap.md`), which unlocks S-03 through S-08 —
every slice that writes money — and supplies the type/lint gate that S-10 gates the automated
deploy on.

The proportional interest/fee split is **not** in this change. It moves to **S-05**
(`interest-capitalization-split`), where the `Goal` and `Transaction` models it operates on
actually exist.

## Current State Analysis

**The app already exists; only half of F-01's outcome is outstanding.** `F-02`
(`admin-credential-bootstrap`, archived) created `ledger/` and added `'ledger'` to `INSTALLED_APPS`
(`money_allocation/settings.py:59`). The app ships `admin_identity.py` (~130 lines), `admin.py`,
`apps.py`, a `check_admin_sync` management command and two test modules. So "a first-party Django
app exists and is installed" is **done**. What is missing is the money representation and the
gates.

**`ledger/models.py` is still the three-line stub** (`from django.db import models` plus the
scaffold comment), and `ledger/migrations/` holds only `__init__.py`. There are zero first-party
migrations in the repo.

**Zero type hints exist in first-party code.** Nothing in `ledger/` or `money_allocation/` carries
an annotation — not `admin_identity.py`, not `settings.py`'s `_env()` helpers, not
`money_allocation/test_runner.py`. `context/foundation/tech-stack.md` records "type hints
everywhere + mypy in CI" as the convention that compensates for Django itself being unannotated,
but `pyproject.toml` has no `[tool.mypy]`, no `[tool.ruff]` and no dev dependency group at all —
five runtime dependencies and nothing else. The roadmap Baseline names this gap explicitly and
assigns it to F-01.

**The CI workflow has a fixed seven-step shape** (`.github/workflows/tests.yml`): apply grants →
install MariaDB client headers → `setup-uv` → `uv sync --frozen` → assert-not-SQLite → `migrate` →
`test` → `check --deploy`. New gates slot into that sequence rather than forming a second job.

**`scripts/check.sh` and `scripts/test.sh` establish the wrapper convention**: a `set -euo
pipefail` script that `cd`s to the repo root, sources `.env` with the `set -a` idiom, and forwards
`"$@"`. Their stated purpose is to keep each command a single stable string that an agent's
terminal allowlist can recognize. New gates follow the same shape.

**The business rule is already fully specified** in `context/foundation/prd.md` ("Amounts are
currency-agnostic whole minor units with two decimal places of presentation"). This change
implements only the representation half of that sentence.

## Desired End State

`ledger/money.py` exists as the one place in the codebase that converts between `Decimal` and
integer minor units, is fully annotated, and is the only module mypy holds to
`disallow_untyped_defs`. `ledger/tests/test_money.py` proves the conversion round-trips and that a
third decimal place is refused rather than silently rounded.

`uv run ruff check .` and `uv run mypy .` both pass on a clean tree, are reachable through
`scripts/lint.sh` and `scripts/typecheck.sh`, and run in CI on every push before the
database-dependent steps. A pull request that introduces an unsorted import block, an unused
import, a 101-character line, or an untyped function in `ledger/money.py` goes red.

**Verify with**: `scripts/lint.sh`, `scripts/typecheck.sh` and `scripts/test.sh` all passing
locally, and a green CI run showing the two new steps.

### Key Discoveries:

- **Django 5.2.17 ships no `py.typed`** (verified in `.venv/lib/python3.12/site-packages/django/`),
  so every `from django...` import is an unresolved-stub error unless mypy is told to ignore it.
  Same for `MySQLdb` and `whitenoise`.
- **The mypy baseline is already clean.** `uvx mypy --ignore-missing-imports --exclude
  'staticfiles|migrations' ledger money_allocation manage.py` → *"Success: no issues found in 19
  source files"*. A repo-wide gate at default strictness therefore costs zero cleanup — which is
  precisely why the strict override on `ledger.money` is what gives the gate teeth.
- **The ruff cleanup surface is exactly 5 findings**, measured with `select = E,F,I,B,UP` and
  `line-length = 100`: `F401` at `ledger/models.py:1`, `I001` at
  `ledger/tests/test_admin_identity.py:1`, `E501` at `ledger/tests/test_admin_identity.py:13` and
  `:69`, `E501` at `money_allocation/settings.py:31`. Two are `--fix`-able. That measurement is
  what makes the whole-repo scope affordable.
- **`line-length = 100`, not ruff's default 88** — the existing code sits comfortably under 100 and
  over 88; 88 would turn a 5-finding cleanup into a reformat of the whole repo.
- **uv 0.12.18 supports PEP 735 `[dependency-groups]`, and `uv sync --frozen` installs the `dev`
  group by default.** CI needs no new flag on the install step — but `uv.lock` must be regenerated
  in the same commit or `--frozen` fails.
- `scripts/check.sh:1-11` is the exact shape to copy for the new wrappers.
- `ledger/tests/test_admin_identity.py:10` imports `_get_func_parameters` from
  `django.utils.inspect` — a private Django API. It survives the lint rules selected here; do not
  "clean it up" as part of the `I001` fix, it is load-bearing for the weak-reference test that
  `context/foundation/lessons.md` is built on.

## What We're NOT Doing

- **Not implementing the proportional split.** Moved to **S-05** (`interest-capitalization-split`)
  by decision during planning: the round-down-plus-remainder-to-largest-balance rule operates on a
  set of goal balances, and `Goal` does not exist until S-03. Writing it here means writing it
  against an invented input shape and rewriting it in S-05. F-01's roadmap outcome only requires
  "a single shared conversion boundary", which Phase 3 delivers.
- **Not adding `django-stubs`.** It requires its own mypy plugin plus a `django_settings_module`
  reference, and pulls Django's entire annotated surface into the gate. Decided: plain mypy with
  `ignore_missing_imports` for the unannotated third parties.
- **Not back-annotating existing code.** `admin_identity.py`, `settings.py`, `apps.py` and the test
  modules stay untyped. The repo-wide gate runs at default strictness, where untyped functions are
  allowed; only `ledger.money` is held to `disallow_untyped_defs`. Annotating ~130 lines of signal
  wiring for no behavioural gain is the scope sink the roadmap Risk note warns about.
- **Not adding any model, migration, view, template or URL.** `Goal` and `Transaction` belong to
  S-03/S-04.
- **Not adding a formatter.** `ruff format` would rewrite every file in the repo and bury real
  review signal. `E501` catches the one thing that actually hurts review.
- **Not enforcing non-negativity in the converter.** A goal balance never going negative is a
  transaction-layer invariant (S-04, S-06); `from_decimal` is sign-agnostic so it can represent a
  negative adjustment.
- **Not touching the deploy.** The new gates are CI-only; S-10 owns automated deploy.
- **Not naming a currency.** PRD non-goal — minor units are currency-agnostic.

## Implementation Approach

Three phases, each independently green.

Phase 1 makes the gates exist and pass locally — tools installed, configured, the five existing
findings cleared, wrappers written. Phase 2 makes them enforced, which is a separate commit because
it is the one that can break the pipeline for everyone. Phase 3 adds the first code that is
actually *written to* the gate's strict standard.

The ordering matters in one direction only: CI must not start enforcing a gate before the tree is
clean, or the first push goes red for reasons unrelated to the change under review.

The single idea worth preserving past this change: **`ledger/money.py` is the only module allowed
to know that 1 unit is 100 minor units.** Every later slice converts at its edges and does integer
arithmetic in between. A second `* 100` anywhere in the codebase is a bug.

## Critical Implementation Details

**The quantization check is the non-obvious part of Phase 3.** Testing `amount.as_tuple().exponent
>= -2` wrongly rejects `Decimal('1.230')`, which is exactly representable in minor units. Scale
first and test integrality instead:

```python
scaled = amount * MINOR_UNITS_PER_UNIT
if scaled != scaled.to_integral_value():
    raise ValidationError(...)
return int(scaled)
```

**The two new wrapper scripts deliberately do *not* source `.env`.** `check.sh` and `test.sh` need
it because Django reads `os.environ` at import time and has no fallback; ruff and mypy never import
settings (there is no django-stubs plugin), so requiring a `.env` would make the gates unrunnable on
a fresh clone for no reason.

**`uv.lock` must be regenerated in the Phase 2 commit**, not later: CI's `uv sync --frozen` fails
hard when the lock does not match `pyproject.toml`'s new dependency group.

---

## Phase 1: Tooling baseline

### Overview

Install and configure ruff and mypy, clear the five pre-existing findings, and expose both gates
through wrapper scripts. Nothing is enforced yet.

### Changes Required:

#### 1. Dev dependency group

**File**: `pyproject.toml`

**Intent**: Add ruff and mypy as development-only dependencies so they never reach the production
wheel set on the VPS, and configure both tools in the same file the project already uses for
dependency declarations.

**Contract**: A new PEP 735 `[dependency-groups]` table with a `dev` group containing `ruff` and
`mypy` (both lower-bounded, neither upper-capped — unlike `django`, these have no platform
constraint). The existing `[project]` table is untouched.

#### 2. Ruff configuration

**File**: `pyproject.toml`

**Intent**: Select the rule set measured during planning, at the line length the existing code
already respects, excluding generated and vendored trees.

**Contract**:

```toml
[tool.ruff]
line-length = 100
extend-exclude = ["staticfiles", "*/migrations/*"]

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP"]
```

Migrations are excluded because Django generates them and `I001`/`E501` on generated files is
noise. `staticfiles/` is collected Django admin assets, not first-party source.

#### 3. Mypy configuration

**File**: `pyproject.toml`

**Intent**: Run repo-wide at default strictness with third-party stubs waived, then hold the one
module that does money arithmetic to a higher standard.

**Contract**: `[tool.mypy]` with `python_version = "3.12"`, `exclude` covering `staticfiles` and
`migrations`, plus two override blocks:

- `module = ["django.*", "MySQLdb.*", "whitenoise.*"]` → `ignore_missing_imports = true`
- `module = "ledger.money"` → `disallow_untyped_defs = true` and `disallow_untyped_calls = true`

The second override is the whole point of the gate; the first is what makes it runnable at all.

#### 4. Clear the pre-existing findings

**Files**: `ledger/models.py`, `ledger/tests/test_admin_identity.py`, `money_allocation/settings.py`

**Intent**: Bring the tree to zero findings so Phase 2 can enforce without a red first run.

**Contract**: `ledger/models.py` loses its unused `from django.db import models` and the scaffold
comment, becoming an empty module (it is re-populated in S-03). The two `--fix`-able findings
(`F401`, `I001`) are applied by `ruff check --fix`. The three `E501` lines are wrapped by hand —
`settings.py:31` is `_env_bool`'s membership test, and the two test lines are an import and an
assertion. No behaviour changes anywhere.

#### 5. Gate wrapper scripts

**Files**: `scripts/lint.sh`, `scripts/typecheck.sh`

**Intent**: Give each gate one stable invocation string, matching the convention `check.sh` and
`test.sh` established.

**Contract**: Both follow `scripts/check.sh:1-11` minus the `.env` block — `#!/usr/bin/env bash`,
`set -euo pipefail`, `cd "$(dirname "$0")/.."`, then `uv run ruff check "$@"` / `uv run mypy
"$@"`. Both must be committed with the executable bit set, as `check.sh` and `test.sh` are.

### Success Criteria:

#### Automated Verification:

- `scripts/lint.sh` exits 0 with no findings
- `scripts/typecheck.sh` exits 0
- `scripts/test.sh` still passes — the cleanup touched a test file
- `scripts/check.sh --deploy` still passes

#### Manual Verification:

- `ledger/tests/test_admin_identity.py` still reads sensibly after the import sort — the
  `_get_func_parameters` import survived
- Both new scripts are executable from a fresh shell that has never sourced `.env`

---

## Phase 2: CI enforcement

### Overview

Make the gates block merges, and correct the two documents that currently describe a repo without
them.

### Changes Required:

#### 1. Workflow steps

**File**: `.github/workflows/tests.yml`

**Intent**: Run both gates on every push, positioned to fail fast — a lint error should not wait on
a MariaDB container handshake and a migration run.

**Contract**: Two steps named `Lint` (`uv run ruff check .`) and `Type check` (`uv run mypy .`)
inserted after `Install dependencies` and before `Assert we are testing against MariaDB, not
SQLite`. The `uv sync --frozen` step is unchanged — uv installs the `dev` group by default. The
job-level `env:` block and the `services:` block are untouched.

#### 2. Lockfile

**File**: `uv.lock`

**Intent**: Keep `--frozen` satisfiable with the new dependency group.

**Contract**: Regenerated by `uv lock`; no manual edits. Must land in the same commit as the
`pyproject.toml` group.

#### 3. Documentation correction

**File**: `AGENTS.md`

**Intent**: The "Setup & commands" section currently asserts that "neither `mypy` nor `ruff` is
configured yet in `pyproject.toml` — set that up as part of (not after) the first feature app".
That instruction becomes actively misleading the moment Phase 1 lands.

**Contract**: Replace that sentence with the configured reality — which tools run, the `ledger.money`
strict override, and `scripts/lint.sh` / `scripts/typecheck.sh` added to the command list beside
`scripts/check.sh` and `scripts/test.sh`. Prose only; no new section.

#### 4. Roadmap status

**File**: `context/foundation/roadmap.md`

**Intent**: Record F-01's progress and resolve its stated Unknown.

**Contract**: F-01's `Status:` and its row in the "At a glance" table move `ready` → `done` at the
end of Phase 3 (not here). Its **Unknowns** entry — "Does the type/lint gate cover only the new app,
or the whole repo?" — is answered in place: whole repo at default strictness, strict only on
`ledger.money`. Forward-only edit; no other row changes.

### Success Criteria:

#### Automated Verification:

- `uv sync --frozen` succeeds against the regenerated lock
- The pushed CI run is green, with `Lint` and `Type check` visible as passing steps
- The DB-dependent steps still run and pass after the new gates

#### Manual Verification:

- Deliberately introducing an unsorted import locally makes `scripts/lint.sh` fail — the gate is
  real, not vacuous
- `AGENTS.md` no longer tells a future agent to set up tooling that now exists

---

## Phase 3: The money conversion boundary

### Overview

Add the one module that knows about minor units, written to the strict standard the gate now
enforces, with tests covering the refusal path the PRD requires.

### Changes Required:

#### 1. Conversion module

**File**: `ledger/money.py`

**Intent**: Provide the single shared boundary between saver-facing decimal amounts and the integer
minor units everything downstream stores and adds. This is the module the roadmap's F-01 outcome
names, and the one module under `disallow_untyped_defs`.

**Contract**: A module-level `MINOR_UNITS_PER_UNIT: Final[int] = 100` plus two functions:

- `from_decimal(amount: Decimal) -> int` — raises `django.core.exceptions.ValidationError` when
  `amount` is not a `Decimal`, or carries precision finer than one minor unit. `ValidationError`
  rather than `ValueError` so the S-04/S-05 forms surface the refusal to the saver without a
  translation layer, matching how `admin_identity.validate_not_admin_username` already signals.
  Sign-agnostic. Uses the scale-then-test-integrality check from Critical Implementation Details.
- `to_decimal(minor_units: int) -> Decimal` — returns a `Decimal` quantized to exactly two places,
  so `to_decimal(5)` is `Decimal('0.05')` and never `Decimal('0.0500')`.

No Django model import, no settings import — this module must stay importable and testable without
a database.

#### 2. Conversion tests

**File**: `ledger/tests/test_money.py`

**Intent**: Pin the refusal behaviour and the round-trip, since every later balance depends on them
and a silent rounding bug here is invisible until money is wrong.

**Contract**: A `SimpleTestCase` (no database needed) covering: round-trip through both functions
for zero, one minor unit, a large amount and a negative amount; `Decimal('1.230')` accepted as 123
minor units; `Decimal('1.234')` refused with `ValidationError`; a `float` argument refused;
`to_decimal` output carrying exactly two decimal places.

### Success Criteria:

#### Automated Verification:

- `scripts/test.sh` passes, including the new `test_money` cases
- `scripts/typecheck.sh` passes — proving the strict override actually applies to the new module
- `scripts/lint.sh` passes
- CI is green on the push

#### Manual Verification:

- Temporarily dropping a return annotation in `ledger/money.py` makes `scripts/typecheck.sh` fail —
  confirming the override is scoped to a module that exists and is spelled correctly
- F-01 marked `done` in `context/foundation/roadmap.md` (status line and "At a glance" row)

---

## Testing Strategy

### Unit Tests:

- `ledger/tests/test_money.py` — round-trip, the two-decimal boundary, the refusal paths. These are
  pure functions, so `SimpleTestCase` keeps them off the database and fast.
- Key edge cases: a trailing zero past two places (`1.230`) must be **accepted**; a third
  significant decimal (`1.234`) must be **refused**; zero must round-trip; a negative must
  round-trip.

### Integration Tests:

None. This change adds no model, view or URL — there is nothing to integrate until S-03.

### Manual Testing Steps:

1. `scripts/lint.sh && scripts/typecheck.sh && scripts/test.sh` from a clean tree — all green.
2. Add `import os` to `ledger/money.py` and re-run `scripts/lint.sh` — expect `F401`. Revert.
3. Drop the `-> int` from `from_decimal` and re-run `scripts/typecheck.sh` — expect
   `disallow_untyped_defs`. Revert.
4. Push and confirm the CI run shows `Lint` and `Type check` passing ahead of `Run migrations`.

## Performance Considerations

None meaningful. The two gates add roughly a tool install plus a sub-second run to a workflow that
already spends most of its time compiling `mysqlclient` from source and waiting on a MariaDB
health check.

## Migration Notes

No database migration. No production deploy is required — the gates are CI-only and
`ledger/money.py` is not yet imported by any running code path. The VPS is unaffected by this
change.

## References

- Roadmap item: `context/foundation/roadmap.md` § "F-01"
- Business rule: `context/foundation/prd.md` § "Business Logic"
- Convention gap this closes: `context/foundation/tech-stack.md` ("type hints everywhere + mypy in
  CI")
- Wrapper script convention: `scripts/check.sh:1-11`
- Prior change that created the app: `context/archive/2026-09-30-admin-credential-bootstrap/plan.md`

## Progress

> Convention: `- [ ]` pending, `- [x]` done. Append ` — <commit sha>` when a step lands. Do not rename step titles. See `references/progress-format.md`.

### Phase 1: Tooling baseline

#### Automated

- [x] 1.1 `scripts/lint.sh` exits 0 with no findings — 87a7b6c
- [x] 1.2 `scripts/typecheck.sh` exits 0 — 87a7b6c
- [x] 1.3 `scripts/test.sh` still passes — the cleanup touched a test file — 87a7b6c
- [x] 1.4 `scripts/check.sh --deploy` still passes — 87a7b6c

#### Manual

- [x] 1.5 `ledger/tests/test_admin_identity.py` still reads sensibly after the import sort — the `_get_func_parameters` import survived — 87a7b6c
- [x] 1.6 Both new scripts are executable from a fresh shell that has never sourced `.env` — 87a7b6c

### Phase 2: CI enforcement

#### Automated

- [x] 2.1 `uv sync --frozen` succeeds against the regenerated lock — eb0a8d8
- [x] 2.2 The pushed CI run is green, with `Lint` and `Type check` visible as passing steps — eb0a8d8
- [x] 2.3 The DB-dependent steps still run and pass after the new gates — eb0a8d8

#### Manual

- [x] 2.4 Deliberately introducing an unsorted import locally makes `scripts/lint.sh` fail — the gate is real, not vacuous — eb0a8d8
- [x] 2.5 `AGENTS.md` no longer tells a future agent to set up tooling that now exists — eb0a8d8

### Phase 3: The money conversion boundary

#### Automated

- [x] 3.1 `scripts/test.sh` passes, including the new `test_money` cases — 306e2a7
- [x] 3.2 `scripts/typecheck.sh` passes — proving the strict override actually applies to the new module — 306e2a7
- [x] 3.3 `scripts/lint.sh` passes — 306e2a7
- [x] 3.4 CI is green on the push — 306e2a7

#### Manual

- [x] 3.5 Temporarily dropping a return annotation in `ledger/money.py` makes `scripts/typecheck.sh` fail — 306e2a7
- [x] 3.6 F-01 marked `done` in `context/foundation/roadmap.md` (status line and "At a glance" row) — 306e2a7
