<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Auto-deploy on merge to `main`

- **Plan**: context/changes/auto-deploy-on-merge/plan.md
- **Scope**: Phase 1 of 3
- **Reviewed phases**: 1
- **Date**: 2026-10-08
- **Verdict**: NEEDS ATTENTION
- **Findings**: 0 critical, 3 warnings, 2 observations

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| Plan Adherence | PASS |
| Scope Discipline | PASS |
| Safety & Quality | WARNING |
| Architecture | PASS |
| Pattern Consistency | PASS |
| Success Criteria | PASS |

## Findings

### F1 — Runbook install step breaks after the first deploy

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: context/changes/deployment/local-to-vps-deploy-instruction.md:245-246, 299-300
- **Detail**: Step 1 starts with `git pull --ff-only`, but after the first deploy the checkout is a detached HEAD, where the pull fails. The closing paragraph tells the operator to re-run step 1's `install` after changing the script. During setup, `install` also silently placed the file inside an existing directory of the same name instead of failing.
- **Fix**: Read the script from `origin/main` without touching the checkout (`git fetch` then `git show origin/main:scripts/vps_deploy.sh > /tmp/vps_deploy.sh`), install from that, and add a check that the target is a file (`ls -l` shows one file).
- **Decision**: FIXED

### F2 — A dropped SSH session can still abort `migrate` mid-way

- **Severity**: ⚠️ WARNING
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Safety & Quality
- **Location**: scripts/vps_deploy.sh:35-36
- **Detail**: `trap '' HUP PIPE` only protects the shell. If a CI run is cancelled, the client dies and stdout/stderr point at a closed channel. The next write by `manage.py migrate` (or `uv`, `git`) fails with BrokenPipe, because Python ignores SIGPIPE regardless of the trap. MariaDB DDL is not transactional, so a migration aborted this way can be left half-applied. The plan says a cancelled run lets an in-flight deploy finish; that is not fully true.
- **Fix A ⭐ Recommended**: Document that cancelling a deploy run is unsafe and keep `cancel-in-progress` out of the workflow
  - Strength: No code change; matches the plan's no-concurrency-group decision.
  - Tradeoff: A manual cancel is still possible and can half-apply a migration.
  - Confidence: MED — only manual cancellation triggers it.
  - Blind spot: Not reproduced against a real cancelled run.
- **Fix B**: After taking the lock, redirect all output to a log file and print it at the end
  - Strength: Removes the broken-pipe write path entirely.
  - Tradeoff: CI output is no longer streamed live; more script logic.
  - Confidence: MED — straightforward, but changes how CI logs look.
  - Blind spot: Log file location and rotation on a 256 MB box.
- **Decision**: FIXED via Fix A

### F3 — Two quick merges can deploy out of order

- **Severity**: ⚠️ WARNING
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Safety & Quality
- **Location**: scripts/vps_deploy.sh:50-54
- **Detail**: The ancestor check only asks whether the SHA is on `origin/main`, not whether it is newer than what is deployed. The lock serialises deploys but does not order them. If runs for commits A then B finish their test job in the order B, A, production ends up on A while B's migrations stay applied.
- **Fix A ⭐ Recommended**: In `deploy.yml` (Phase 2), skip a push-triggered deploy when its SHA is no longer the head of `origin/main`
  - Strength: Keeps rollback dispatch free to deploy any commit; no script change.
  - Tradeoff: A superseded commit is never deployed on its own; its changes arrive with the newer one.
  - Confidence: HIGH — the newer run deploys a tree that includes it.
  - Blind spot: Behaviour when `main` moves again during the deploy itself.
- **Fix B**: Make the server script refuse a SHA that is behind the deployed `HEAD`, with an override for rollback
  - Strength: Enforced even for manual invocations.
  - Tradeoff: The forced command passes one argument, so the override needs argument parsing and a protocol change.
  - Confidence: MED — larger change to a root-owned script that is hand-installed.
  - Blind spot: How rollback dispatch would signal the override.
- **Decision**: ACCEPTED — the `flock` lock serialises deploys but does not order them; out-of-order arrival of two near-simultaneous merges is an accepted risk for a solo project, revisit if it happens.

### F4 — `check --deploy` warning parse can false-pass

- **Severity**: 💬 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Safety & Quality
- **Location**: scripts/vps_deploy.sh:90-99
- **Detail**: Django exits 0 for warnings, so the parsed IDs are the only gate. The regex `\([a-z_]+\.[A-Z][0-9]+\)` misses check tags with digits in the prefix, and if Django's output format changed, nothing would be parsed and the script would pass.
- **Fix**: Also read the `System check identified N issues` line and fail if N does not equal the number of parsed IDs.
- **Decision**: FIXED

### F5 — Script does not print the previous commit before switching

- **Severity**: 💬 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Safety & Quality
- **Location**: scripts/vps_deploy.sh:54
- **Detail**: If `uv sync` or the wheel install fails after the checkout, the venv is broken while the old gunicorn runs. The documented recovery is to deploy the previous SHA, but the failed run never says what that was.
- **Fix**: `say "from $(as_app 'git rev-parse --short HEAD')"` before the checkout.
- **Decision**: FIXED
