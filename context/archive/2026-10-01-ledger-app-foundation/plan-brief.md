# Ledger App Foundation — Plan Brief

> Full plan: `context/changes/ledger-app-foundation/plan.md`

## What & Why

Give the project one typed place that converts between the two-decimal amounts a saver types and
the integer minor units the database stores, and put ruff plus mypy in CI beside the existing
MariaDB test job. Every slice from S-03 onward writes money, so retrofitting the representation
after the first model exists means rewriting the arithmetic the proportional split depends on.

## Starting Point

The `ledger` app already exists and is installed — `admin-credential-bootstrap` (F-02) created it,
along with `admin_identity.py`, a management command and two test modules. But `ledger/models.py`
is still the three-line scaffold stub, there are zero first-party migrations, zero type hints
anywhere in first-party code, and `pyproject.toml` configures no linter, no type checker and no dev
dependency group at all.

## Desired End State

`ledger/money.py` is the only module in the codebase that knows 1 unit is 100 minor units, is fully
annotated, and refuses a third decimal place rather than silently rounding it. A pull request
introducing an unused import, an unsorted import block, a 101-character line, or an untyped
function in `ledger/money.py` goes red in CI before the database container is even consulted.

## Key Decisions Made

| Decision | Choice | Why (1 sentence) | Source |
| --- | --- | --- | --- |
| Gate scope | Whole repo, not just the new app | Measured cleanup is exactly 5 ruff findings and a clean mypy baseline, so the roadmap's "scope sink" risk does not materialize. | Plan |
| Type strictness | Default repo-wide, `disallow_untyped_defs` only on `ledger.money` | Keeps the gate real where money arithmetic lives without back-annotating ~130 lines of signal wiring. | Plan |
| `django-stubs` | Not used | Needs its own mypy plugin and a settings reference; plain `ignore_missing_imports` for `django.*`, `MySQLdb`, `whitenoise` is enough. | Plan |
| Line length | 100, not ruff's default 88 | The existing code sits under 100 and over 88; 88 would turn a 5-finding cleanup into a repo-wide reformat. | Plan |
| Formatter | None | `ruff format` would rewrite every file and bury review signal; `E501` catches the one thing that hurts review. | Plan |
| Proportional split | Deferred to S-05 | The rule operates on a set of goal balances, and `Goal` does not exist until S-03 — writing it now means writing it against an invented input shape. | Plan |
| Error type on refusal | `django.core.exceptions.ValidationError` | Lets the S-04/S-05 forms surface the refusal to the saver with no translation layer, matching `validate_not_admin_username`. | Plan |
| Gate invocation | `scripts/lint.sh` + `scripts/typecheck.sh`, no `.env` sourcing | Matches the stable-command-string convention of `check.sh`/`test.sh`; neither tool imports Django settings. | Plan |

## Scope

**In scope:**

- `dev` dependency group (ruff, mypy) and both tools' configuration in `pyproject.toml`
- Clearing the 5 pre-existing ruff findings
- `scripts/lint.sh`, `scripts/typecheck.sh`
- `Lint` and `Type check` steps in `.github/workflows/tests.yml`, regenerated `uv.lock`
- `ledger/money.py` (`from_decimal`, `to_decimal`, `MINOR_UNITS_PER_UNIT`) and its tests
- Correcting the now-false tooling claim in `AGENTS.md`; marking F-01 done in the roadmap

**Out of scope:**

- The proportional interest/fee split → **S-05**
- Any model, migration, view, template or URL → S-03/S-04
- Back-annotating existing untyped code; `django-stubs`; a formatter
- Non-negativity enforcement (a transaction-layer invariant, S-04/S-06)
- Automated deploy → S-10

## Architecture / Approach

Two independent workstreams land in sequence. The toolchain half configures ruff and mypy in
`pyproject.toml`, cleans the tree, wraps both in scripts, then wires them into CI ahead of the
database-dependent steps so failures are fast. The money half adds a single dependency-free module
— no Django model, no settings import — holding a `Final` constant and two pure functions, tested
with `SimpleTestCase` off the database. The invariant worth carrying forward: a second `* 100`
anywhere else in the codebase is a bug.

## Phases at a Glance

| Phase | What it delivers | Key risk |
| --- | --- | --- |
| 1. Tooling baseline | ruff + mypy installed, configured, tree clean, wrapper scripts | The `I001` auto-fix reorders a test module that depends on a private Django import |
| 2. CI enforcement | Gates block merges; `uv.lock` regenerated; docs corrected | `uv sync --frozen` fails if the lock is not regenerated in the same commit |
| 3. Money boundary | `ledger/money.py` + tests, written to the strict standard | A mistyped module path in the mypy override makes the strict gate silently vacuous |

**Prerequisites:** None. F-01 has no roadmap prerequisites and can run in parallel with Stream A.
**Estimated effort:** ~1–2 sessions across 3 phases.

## Open Risks & Assumptions

- The strict override is scoped by module path string — if `ledger.money` is misspelled, mypy
  silently applies nothing. Phase 3's manual check (drop an annotation, expect a failure) exists
  specifically to catch this.
- `E501` is cosmetic enough that a future contributor may be tempted to widen `line-length` rather
  than wrap a line; the 100 figure is a measured fit to existing code, not a preference.
- Assumes Django stays unannotated. If a future Django ships `py.typed`, the `ignore_missing_imports`
  override becomes dead weight and the repo-wide baseline may stop being clean.
- `ledger/models.py` becomes empty in Phase 1 and is re-populated in S-03; an agent reading it in
  between may conclude the app is unused.

## Success Criteria (Summary)

- A money amount survives a `Decimal` → minor units → `Decimal` round trip exactly, and an amount
  with a third decimal place is refused rather than rounded.
- `scripts/lint.sh`, `scripts/typecheck.sh` and `scripts/test.sh` all pass locally, and CI shows
  both new gates green ahead of the migration step.
- A later slice has exactly one obvious place to convert money, so S-05's exact-sum guarantee rests
  on integer arithmetic throughout.
