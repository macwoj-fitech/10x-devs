<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Auto-deploy on merge to `main`

- **Plan**: context/changes/auto-deploy-on-merge/plan.md
- **Scope**: Full plan (Phases 1-3 of 3)
- **Reviewed phases**: 1, 2, 3
- **Date**: 2026-10-09
- **Verdict**: APPROVED
- **Findings**: 0 critical, 0 warnings, 3 observations

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| Plan Adherence | PASS |
| Scope Discipline | PASS |
| Safety & Quality | PASS |
| Architecture | PASS |
| Pattern Consistency | PASS |
| Success Criteria | PASS |

## Verification evidence

- Automated: `sh -n` rc=0; bad SHA and no-arg invocations exit 2; `launch_vps.sh` gone; both workflows parse as YAML; no `concurrency:`/`appleboy` in `deploy.yml`; no stale `django-app restart`/`launch_vps` in `context/foundation`, `AGENTS.md`, `scripts`; `deploy.yml` referenced in `infrastructure.md`; `scripts/lint.sh` and `scripts/typecheck.sh` pass.
- ShellCheck is not installed locally; the CI `ShellCheck` step (`tests.yml:48`) is green on the PR runs.
- Live proof from `gh run list`: merge push to `main` produced one green `Deploy` run (no separate `Tests` run on `main`); `workflow_dispatch` runs succeeded; failing dispatches (unmerged ref / bad ref) went red.
- Phase 1 findings F1, F2, F4, F5 from `impl-review-phase-1.md` are visibly fixed in the script and runbook; F3 remains an accepted risk (not re-raised).

## Findings

### F1 — Phase 3 progress edits are uncommitted and carry no commit SHAs

- **Severity**: 💬 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Success Criteria
- **Location**: context/changes/auto-deploy-on-merge/plan.md:289-292, 275-284
- **Detail**: Items 3.4-3.6 were ticked in the working tree only (`git status` shows `plan.md` modified). Items 2.5-2.8 and 3.1-3.7 have no `— <sha>` suffix, unlike 1.x and 2.1-2.4. Manual item 3.5 (browser admin login) cannot be evidenced from the repo; the run list supports 3.4, 3.6 and 3.7.
- **Fix**: Commit the `plan.md` change and append the landing SHA to the unstamped Progress items.
- **Decision**: FIXED

### F2 — Unplanned `CD-setup.md` is not linked from anywhere

- **Severity**: 💬 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Scope Discipline
- **Location**: context/changes/deployment/CD-setup.md
- **Detail**: The plan lists no such file. Its content (when to re-install the root-owned script) is accurate and useful, but nothing references it, and the runbook's "Changing the deploy steps later" paragraph and `AGENTS.md` still point only at the runbook.
- **Fix**: Link it from the runbook's "Changing the deploy steps later" paragraph (and optionally `AGENTS.md`), so the doc is discoverable.
- **Decision**: FIXED

### F3 — `infrastructure.md` Rollback and Approval bullets still describe the pre-automation flow

- **Severity**: 💬 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: context/foundation/infrastructure.md:162-164
- **Detail**: Phase 3 only required step 7 and the Secrets line to change, and both did. The Rollback bullet still says the workflow re-runs `checkout <ref> && migrate && restart`, and the Approval bullet says Phase 2 promotes "the same commands" (`git pull`, etc.). The real flow is `fetch` + `checkout --detach` of a SHA inside a root-owned script. Not wrong enough to mislead, but a drift from step 7.
- **Fix**: Reword both bullets to point at `scripts/vps_deploy.sh` and the SHA-based checkout.
- **Decision**: FIXED
