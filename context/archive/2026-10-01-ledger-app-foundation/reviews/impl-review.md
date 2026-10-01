<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Ledger App Foundation

- **Plan**: context/changes/ledger-app-foundation/plan.md
- **Scope**: Full plan (Phase 1, 2, 3 of 3)
- **Reviewed phases**: 1, 2, 3
- **Date**: 2026-10-01
- **Verdict**: APPROVED
- **Findings**: 0 critical, 0 warnings, 3 observations

> **Revised 2026-10-01 after reviewer challenge.** F1 was initially filed as ⚠️ WARNING /
> 🔎 MEDIUM. Reachability testing (recorded in F1's Detail) showed no computational path can
> produce the triggering input, so F1 was downgraded to 👁️ OBSERVATION / 🏃 LOW, Safety & Quality
> moved WARNING → PASS, and the overall verdict moved NEEDS ATTENTION → APPROVED.

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| Plan Adherence | PASS |
| Scope Discipline | PASS |
| Safety & Quality | PASS |
| Architecture | PASS |
| Pattern Consistency | WARNING |
| Success Criteria | PASS |

### Verdict rationale

**Plan Adherence — PASS.** All 13 contracted items verified MATCH against the files on disk.
Both recorded deviations (`files = ["."]` in `[tool.mypy]`, the `is_finite()` guard in
`from_decimal`) are present, necessary, and were disclosed during implementation. The
`_get_func_parameters` private-API import the plan flagged as load-bearing survived the `I001`
fix at `ledger/tests/test_admin_identity.py:10`. One bookkeeping nit, not filed as a finding:
`uv.lock` landed in the Phase 1 commit `87a7b6c` rather than Phase 2's `eb0a8d8`, but the
binding contract was "must land in the same commit as the `pyproject.toml` group" — and the
group also landed in `87a7b6c`, so the constraint was honoured exactly; only the phase label
differs.

**Scope Discipline — PASS.** All 8 "What We're NOT Doing" guardrails respected: no split logic,
no `django-stubs`, no back-annotation, no model/migration/view/template/URL, no formatter, no
non-negativity enforcement (`from_decimal` stays sign-agnostic, proven by the `-250` round-trip),
no deploy changes, no currency named. The only file in the diff not named in a phase's "Changes
Required" is `context/changes/ledger-app-foundation/plan-brief.md` (+98/−0) — change-folder
bookkeeping, benign.

**Safety & Quality — PASS.** No security, performance or data-safety issues. `ledger/models.py`
was emptied safely (`ledger/migrations/` holds only `__init__.py`, so nothing was orphaned). The
CI workflow pins actions by tag, uses no untrusted input in `run:`, and its DB credentials are
CI-only. F1 and F2 are arithmetic-boundary gaps in `ledger/money.py`, both unreachable from any
computation the application performs — see F1's reachability table.

**Architecture — PASS.** `ledger/money.py` is genuinely the only first-party site that knows 1
unit is 100 minor units — the constant is defined once and referenced twice, both inside that
module. No Django model or settings import, so the module stays importable and testable without a
database, as contracted. The mypy strict override is effective, not vacuous: the module path
spelling matches, and `uv run mypy` reports success over 21 source files.

**Pattern Consistency — WARNING.** Scripts, tests and workflow steps all match their siblings
exactly (both new scripts are mode `100755` in git, same as `check.sh`/`test.sh`). F3 is the one
substantive mismatch.

**Success Criteria — PASS.** All 17 Progress items are `[x]` with commit SHAs. Re-ran every
automated check at review time: `scripts/lint.sh` → "All checks passed!" (exit 0);
`scripts/typecheck.sh` → "Success: no issues found in 21 source files" (exit 0); `uv lock --check`
→ resolved, no drift (exit 0); `scripts/test.sh` → "Ran 39 tests ... OK" (exit 0);
`scripts/check.sh --deploy` → exit 0 (6 security warnings, all pre-existing artefacts of the local
`DEBUG=True` dev `.env`, not introduced here). CI runs `36888982580` (Phase 2) and `36891198369`
(Phase 3) were both confirmed green with `Lint` and `Type check` passing. Manual items 2.4 and 3.5
are deliberate-break checks whose evidence is transient by nature — they leave no diff artefact —
but the break-check for Phase 3 was independently observed red-then-green during implementation,
so the gate is not vacuous.

## Findings

### F1 — `from_decimal` accepts a 29+ significant-digit literal instead of refusing it

- **Severity**: 👁️ OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Safety & Quality
- **Location**: ledger/money.py:17-21
- **Detail**: The integrality guard can be defeated by the multiplication that feeds it. `scaled =
  amount * MINOR_UNITS_PER_UNIT` runs under the default `decimal` context, whose precision is 28
  significant digits, so an input carrying more than that is *rounded before* the
  `scaled != scaled.to_integral_value()` comparison runs — the comparison then sees a clean integer
  and the function returns a value instead of raising:

  ```
  from_decimal(Decimal('1.0000000000000000000000000005'))   ->  100
  ```

  **Reachability — the part that decides the severity.** Measured at review time:

  | Input source | Significant digits | Result |
  |---|---|---|
  | `Decimal(1) / Decimal(3)` — a proportional-split share | 28 | ✅ correctly refused |
  | `Decimal(0.1)` — the classic `Decimal(float)` mistake | 55 | ✅ correctly refused |
  | `Decimal(2.675)` | 51 | ✅ correctly refused |
  | `Decimal(0.1 + 0.2)` | 52 | ✅ correctly refused |
  | `Decimal('1.0000000000000000000000000005')` | 29 | ❌ returns `100` |

  Both plausible computational sources are safe. `Decimal` division caps its result at the context
  precision, so arithmetic can never *exceed* 28 digits; and a `float`'s representation error
  appears around digit 17, far inside the rounding window, so it survives and still trips the
  integrality test. Only **string construction** — which ignores the context and is therefore
  exact — can build a value dense enough to defeat the guard, and it must additionally be shaped
  as integer-plus-microscopic-tail. That means the realistic vectors are a saver pasting a 29-digit
  string into an amount box whose `DecimalField` has no `max_digits` (S-04's ModelForm will have
  one, and `DecimalValidator` would reject it before `from_decimal` is reached), or a bulk import
  of junk data. In both cases the outcome is that `1.0000000000000000000000000005` is read as
  `1.00` rather than raising — a round to what the user plausibly meant, not a corrupted balance or
  a misallocated share. The alternative shape, a plausible-precision value large enough to push the
  cents past digit 28, needs roughly 27 digits of integer part — about 10^25 units — which is not a
  reachable money amount.

  Worth recording that the implementation followed the plan's "Critical Implementation Details"
  algorithm faithfully; the gap is in the plan's algorithm, not in its execution.
- **Fix**: If ever desired, scale inside a `decimal.localcontext()` with precision sized to the
  input so the multiplication is always exact. Cheap and self-contained, but on the evidence above
  it is a "do it when S-05 next opens this module" item, not a pre-merge one.
- **Decision**: PENDING

### F2 — `to_decimal` raises bare `InvalidOperation` instead of a Django error for large inputs

- **Severity**: 👁️ OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Safety & Quality
- **Location**: ledger/money.py:25
- **Detail**: `(Decimal(minor_units) / MINOR_UNITS_PER_UNIT).quantize(_TWO_PLACES)` raises
  `decimal.InvalidOperation` once the quantized result would exceed the context's 28-digit
  precision. Verified: `to_decimal(10**28)` and `to_decimal(10**30)` both raise
  `InvalidOperation`. Unlike `from_decimal`, this path has no type or finiteness guard, so a
  caller gets a raw `decimal` exception out of a typed boundary rather than a `ValidationError`.
  Practical risk is low — `minor_units` always originates from the project's own integer column,
  which will be bounded by S-03's schema — so this is an observation, not a warning.
- **Fix**: Apply the same `localcontext` widening suggested in F1 to the division, so `to_decimal`
  is exact for any integer the database column can hold.
- **Decision**: PENDING

### F3 — `ValidationError` raised without the `code=` kwarg its sibling module uses

- **Severity**: 👁️ OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Pattern Consistency
- **Location**: ledger/money.py:14, ledger/money.py:16, ledger/money.py:20
- **Detail**: `ledger/admin_identity.py:19-21` raises
  `ValidationError('This username is reserved...', code='reserved_admin_username')`, while all
  three raises in `money.py` pass a message only. The plan named `admin_identity` as the
  signalling pattern to match, and the stated reason for choosing `ValidationError` over
  `ValueError` was so "the S-04/S-05 forms surface the refusal to the saver without a translation
  layer" — form-level error customisation is exactly what `code=` enables. Harmless today since
  nothing calls `from_decimal` yet, but it is the sibling convention and cheaper to set now than
  to retrofit once call sites exist.
- **Fix**: Add a `code=` kwarg to each raise (e.g. `'invalid_amount'`, `'not_finite'`,
  `'too_many_decimal_places'`), matching `admin_identity.validate_not_admin_username`.
- **Decision**: PENDING
