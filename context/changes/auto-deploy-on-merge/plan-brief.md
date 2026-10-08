# Auto-deploy on merge to `main` — Plan Brief

> Full plan: `context/changes/auto-deploy-on-merge/plan.md`
> Research: `context/changes/auto-deploy-on-merge/research.md`

## What & Why

Merging to `main` should update the live FROG server without an SSH session, gated on the existing test, type and lint run. Today the deploy is a hand-run sequence that was validated on 2026-09-28; this promotes it to automation (roadmap S-10, MS-01) and makes re-running the workflow against an older commit the rollback.

## Starting Point

CI (`tests.yml`) already gates correctness. The deploy exists only as the runbook and an unpinned `scripts/launch_vps.sh`. Every deploy step needs root on the VPS and `sudo` prompts for a password, so CI currently has no way in. `infrastructure.md`'s Phase 2 description is stale against the runbook.

## Desired End State

A push to `main` runs CI, then deploys that exact SHA and fails the run if the service, local `/healthz`, the warning allowlist or the public `/healthz` is wrong. A manual dispatch with a `ref` redeploys an older commit without re-running tests. CI holds only a key that can run one script taking a SHA.

## Key Decisions Made

| Decision | Choice | Why (1 sentence) | Source |
| --- | --- | --- | --- |
| Root access for CI | Restricted SSH key, forced command to one root-owned script (via sudoers rule limited to that script) | A leaked key can only deploy a git SHA, not get a shell | Plan |
| Workflow shape | New `deploy.yml`; `tests.yml` becomes `workflow_call` and ignores pushes to `main` | One copy of the CI job, no double run on merge | Plan |
| Rollback | Keep `workflow_dispatch` `ref`; skips the test job | Fast rollback to a known-good commit; server still requires the SHA to be on `origin/main` | Plan |
| Post-deploy checks | Local and public `/healthz`, plus `check --deploy` warning allowlist (W004, W008) after restart | `rc-service status` can lie; allowlist is brittle on Django upgrades but accepted | Plan |
| SSH mechanism | Plain `ssh` with pinned `known_hosts` | No third-party code holds the deploy key | Plan |
| Overlapping deploys | Queue via server-side `flock`, no workflow `concurrency` group | GitHub could drop a queued rollback; cancelling could kill a deploy mid-migrate | Plan |
| Deploy script location | `scripts/vps_deploy.sh` in git, installed root-owned by operator | Source of truth in git, but the server copy is updated by hand | Plan |
| Deploy by SHA | `fetch` + `checkout --detach <sha>` | Works for push and rollback; avoids the detached-HEAD `git pull` failure | Research |
| Branch protection | Out of scope; direct pushes to `main` also deploy | Not decided in docs, not required by the outcome | Plan |

## Scope

**In scope:** deploy script, restricted-key setup docs, `deploy.yml`, reusable `tests.yml`, ShellCheck step, correcting `infrastructure.md`, runbook and `AGENTS.md`, live proof of deploy and rollback.

**Out of scope:** migration auto-reversal, DB backups, admin-login smoke test, init-script or env management from CI, keep-alive cron, `appleboy/ssh-action`, branch protection.

## Architecture / Approach

`push` to `main` → `deploy.yml` calls `tests.yml` as the gate → `deploy` job resolves the SHA and runs `ssh frog@host <sha>`. The forced command runs `sudo` on `/usr/local/sbin/deploy-money-allocation`, which validates the SHA, takes a lock, deploys as `app`, restarts, and verifies locally. The runner then curls the public `/healthz`.

## Phases at a Glance

| Phase | What it delivers | Key risk |
| --- | --- | --- |
| 1. Server script and access | `vps_deploy.sh`, ShellCheck CI step, operator setup docs, manual SSH proof | Human-only server setup; script drifts from the git copy |
| 2. Deploy workflow | `deploy.yml`, reusable `tests.yml`, secrets wiring | First run touches production; trigger changes could skip CI on `main` |
| 3. Docs and live proof | Corrected foundation docs, push and rollback run on real server | First real migrate-on-deploy has no ledger migrations to exercise it |

**Prerequisites:** F-01 (done); operator access to the VPS with the sudo password; ability to create GitHub repository secrets.
**Estimated effort:** About 3 phases, with the main wait on the manual server setup.

## Open Risks & Assumptions

- Assumes Alpine has `sudo` and busybox `flock` (the `sudo su` route suggests the first; to be confirmed during setup).
- No staging server: a bad merge reaches production, and migrations are forward-only with no backup.
- Rollback to a SHA older than an applied migration leaves code and schema out of step.
- Rollback skips tests by decision; the only guard is the server's "ancestor of `origin/main`" check.
- The warning allowlist will need editing on legitimate new warnings.

## Success Criteria (Summary)

- A merge to `main` deploys with a green `Deploy` run and a 200 from the public `/healthz`, with no SSH session.
- Dispatching an older `ref` restores that commit.
- The CI key cannot open a shell or run anything but the deploy script.
