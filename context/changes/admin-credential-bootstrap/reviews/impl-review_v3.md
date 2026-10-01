<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Admin Credential Bootstrap Implementation Plan

- **Plan**: context/changes/admin-credential-bootstrap/plan.md
- **Scope**: Full plan (Phases 1–4), plus three post-deployment hardening fixes found via live production incidents and tracked in `reviews/impl-review_v2.md` (F7, F8, F9) — not in the original plan, reviewed here as part of the same change's current state.
- **Reviewed phases**: 1, 2, 3, 4
- **Date**: 2026-10-01
- **Verdict**: APPROVED
- **Findings**: 0 critical, 0 warnings, 2 observations

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| Plan Adherence | PASS |
| Scope Discipline | WARNING |
| Safety & Quality | PASS |
| Architecture | PASS |
| Pattern Consistency | PASS |
| Success Criteria | PASS |

## Method

- Git scope: `4ef40bb~1..HEAD` (every commit from Phase 1's first commit through the latest F9/docs commits), filtered to application-relevant files (excluding unrelated CLI-tooling commits interleaved in the same range).
- Two parallel review agents: plan-drift detection (31 planned/documented items checked against actual code) and safety/quality/pattern compliance (16 changed files read in full).
- Automated verification re-run fresh for this review: `manage.py test`, `manage.py check`, `manage.py check --deploy`, `git status`, and GitHub Actions run history for the last 5 pushes.

## Automated Verification (re-run fresh)

- `uv run python manage.py test` → **32 tests, OK** (0 failures/errors)
- `uv run python manage.py check` → **0 issues**
- `uv run python manage.py check --deploy` → **6 issues**, all the documented locally-accepted set (W004, W008, W009, W012, W016, W018 — W012/W016/W018 appear because `.env.example` ships `DJANGO_DEBUG=1`; matches the long-standing documented baseline, not a regression)
- `git status --short` → clean except pre-existing, unrelated CLI-tooling artifacts (`.github/.10x-cli-manifest.json`, `.github/copilot-instructions.md`, `.github/skills/10x-impl-review/`), untouched by this change
- GitHub Actions (`Tests` workflow, last 5 runs on `main`, covering every commit from F7 through the F8/F9 docs commit): **✓ all green**

## Findings

### F1 — Implementation extends beyond the original 4-phase plan via three live-incident fixes

- **Severity**: 👁️ OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Scope Discipline
- **Location**: `ledger/admin_identity.py`, `money_allocation/wsgi.py`, `ledger/management/commands/check_admin_sync.py`
- **Detail**: `plan.md`'s four phases are fully implemented with no drift (see Agent 1 results below). After Phase 4 shipped, three additional findings (F7, F8, F9) were discovered via live production incidents on FROG and fixed: F7 (refuse to silently promote a username collision), F8 (`check_admin_in_sync()` + `wsgi.py` gate), F9 (move the gate into a `manage.py check_admin_sync` command wired into the VPS init script's `start_pre()`, after F8's version was found to crash-loop under `supervise-daemon`'s unlimited respawn). None of these are in `plan.md`'s "Changes Required" — this is scope beyond what was planned, which is the literal condition for an EXTRA-change flag. However, each is independently documented in `reviews/impl-review_v2.md` with its own rationale, root-cause analysis, fix, regression tests, and live verification — this is traceable incident response following the project's own review workflow, not undocumented scope creep.
- **Fix**: No action needed — already fully documented in `impl-review_v2.md`. Optionally fold a one-line pointer into `plan.md`'s own history so a reader of `plan.md` alone knows to also check `impl-review_v2.md` for F7–F9.

### F2 — New test file lacks the class docstring convention used by its sibling

- **Severity**: 👁️ OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Pattern Consistency
- **Location**: `ledger/tests/test_check_admin_sync_command.py`
- **Detail**: `test_admin_identity.py`'s test classes carry short docstrings/comments explaining non-obvious setup (e.g. the baseline-admin-row `setUp` clearing). `CheckAdminSyncCommandTests` in the newer file has no class docstring, though its `setUp` repeats the same baseline-row rationale. Test method names are self-documenting, so this is a minor consistency nit, not a correctness issue.
- **Fix**: Add a one-line class docstring to `CheckAdminSyncCommandTests` noting the shared baseline-row rationale (or a comment on `setUp`, matching the existing convention in `test_admin_identity.py`).

## Agent 1 — Plan Drift Detection (summary)

31 planned/documented items checked (Phases 1–4 plus F7/F8/F9), each verified by reading the actual current file content:

- **MATCH: 31 / 31. DRIFT: 0. MISSING: 0. EXTRA: 0** (beyond the F7/F8/F9 extension already captured as F1 above).
- Every Phase 1–4 contract item (settings, `.env.example`, CI env block, `ledger` app package, `admin_identity.py`'s full surface, `admin.py`'s form/permission overrides, and the full test suite) matches the plan's stated intent.
- F7/F8/F9 each verified against their own documented intent in `impl-review_v2.md`: the collision guard in `sync_admin_account`, `check_admin_in_sync()` + its `wsgi.py` call site, and the `check_admin_sync` management command all match their descriptions exactly, including the corresponding regression tests.
- The VPS-only `start_pre()` wiring (F9) is correctly absent from this repo (operational change, not tracked in git) — confirmed as expected, not missing.

## Agent 2 — Safety, Quality & Pattern Compliance (summary)

16 changed files read in full. **0 CRITICAL, 0 WARNING findings.** Highlights:

- **Signal wiring verified correct**: `_sync_admin_account` (a local closure) is wired with `weak=False` — required, since the default `weak=True` would let it be garbage-collected before `post_migrate` fires; this exact class of bug bit this project once before (see `lessons.md`) and is now covered by a dedicated regression test (`PostMigrateReceiverSurvivesGcTests`). `guard_admin_deletion`/`guard_admin_integrity` are correctly left at default `weak=True` since they're plain module-level functions with their own strong referrers.
- **DB-alias scoping verified correct**: every query in `admin_identity.py` uses `.using(using)` / `.using(instance._state.db)` rather than assuming the default connection — matters during Django's test-database setup.
- **`check_admin_in_sync()` call-site confirmed safe**: called exactly once, at WSGI module import time (process boot), not per-request — no N+1 or per-request performance concern. `manage.py` commands never import `wsgi.py`, so `migrate` is never blocked by it.
- **Destructive operations (stale privileged-row deletion in `sync_admin_account`) confirmed intentional and scoped**: `.exclude(pk=user.pk)` ensures only *other* privileged rows are ever removed, matching the PRD's single-admin model.
- Two non-blocking OBSERVATIONS raised (folded into F1/F2 above).

## Note for future readers

This is the third review file for this change (`impl-review.md` → `impl-review_v2.md` → this file). `impl-review.md` (v1) has stale `PENDING` Decision fields for F1/F2/F5 that were superseded by `impl-review_v2.md`'s re-reasoned F1/F2/F6 and F7's fix — not corrected here, carried forward as a known, low-priority loose end.
