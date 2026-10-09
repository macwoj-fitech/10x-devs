---
date: 2026-10-07T00:00:00+02:00
researcher: Maciej Wojtyś (via GitHub Copilot)
git_commit: ef0fe19abf3b3596c712b7c43672398998da593e
branch: main
repository: 10xdevs
topic: "What does S-10 auto-deploy-on-merge need, given the current CI, the manual VPS deploy and the server's constraints?"
tags: [research, codebase, ci, deploy, github-actions, frog-vps, openrc]
status: partial
last_updated: 2026-10-07
last_updated_by: Maciej Wojtyś (via GitHub Copilot)
---

# Research: S-10 `auto-deploy-on-merge`

**Date**: 2026-10-07 (clock time not captured; timezone assumed local)
**Git Commit**: ef0fe19 (`main`, equal to `origin/main`; only `context/changes/auto-deploy-on-merge/` untracked)
**Repository**: macwoj-fitech/10xdevs (private)

## Research Question

`change.md` only carries the roadmap pointer: "Merging to `main` deploys to the live server" (S-10, traces to MS-01, prerequisite F-01 done). Derived question: what does the existing repo, runbook and server evidence settle about how to build that, and what is still undecided or unverified?

Scope inspected: `context/foundation/{roadmap,infrastructure,tech-stack,lessons}.md`, `context/changes/deployment/*`, `.github/workflows/tests.yml` (the only workflow), `scripts/launch_vps.sh`, `.github/skills/vps-root-session/SKILL.md`, `money_allocation/views.py`, repo memory notes. No SSH to the VPS was made; no workflow was run.

## Summary

- The roadmap prerequisite is met: CI already runs ruff, mypy, a MariaDB assertion, migrations, tests and `check --deploy` ([tests.yml:59-85](../../../.github/workflows/tests.yml#L59-L85)). That job is the gate S-10 needs. No deploy job, no `deploy.yml`, and no `workflow_dispatch` trigger exists yet; the only workflow triggers on `[push, pull_request]` ([tests.yml:3](../../../.github/workflows/tests.yml#L3)).
- The deploy commands are fully specified and were executed by hand on 2026-09-28 ([local-to-vps-deploy-instruction.md:170-211](../deployment/local-to-vps-deploy-instruction.md#L170-L211)); [scripts/launch_vps.sh](../../../scripts/launch_vps.sh) is the same sequence chained with `&&`.
- **`infrastructure.md` Phase 2 step 7 is stale against that runbook** and must not be copied verbatim: it says `git checkout <ref>`, `uv sync`, `migrate`, `rc-service django-app restart` ([infrastructure.md:198](../../foundation/infrastructure.md#L198)). Observed-correct values are a two-command `uv sync`+wheel install, `collectstatic`, service name `money-allocation`, and `.venv/bin/python` instead of `uv run`.
- **Biggest unverified blocker: unattended root.** Every deploy step needs root (`su app`, `rc-service`), and the documented route is `ssh frog@…` then `sudo su`, where `sudo` prompts for a password ([vps-root-session/SKILL.md:17-19, 54-57](../../../.github/skills/vps-root-session/SKILL.md#L17-L19)). A CI runner cannot answer that. Nothing in the inspected files records a passwordless-sudo rule, a root SSH login, or a dedicated deploy user. This needs a one-time decision/check on the server.
- The rollback design in `infrastructure.md` (`workflow_dispatch` `ref` input) is compatible with the runbook only if the deploy checks out a specific SHA in detached mode each time; the runbook's own `git pull --ff-only` fails on a detached HEAD (inference, see below).

## Detailed Findings

### 1. The CI gate already exists

- Single job `test` on `ubuntu-latest` with a `mariadb:10.5` service ([tests.yml:5-25](../../../.github/workflows/tests.yml#L5-L25)). Steps in order: init.sql grants, libmariadb headers, `uv sync --frozen`, `ruff check`, `mypy`, MariaDB assertion, `migrate`, `test`, `check --deploy` (lines 44-85).
- Triggered on every `push` (any branch) and every `pull_request`. A push to `main` therefore already produces a CI run; a deploy job added to this file with `needs: test` would reuse it rather than duplicating the suite. A separate `deploy.yml` (as `infrastructure.md` describes) would either re-run the suite or have to key on `workflow_run`; which of these is wanted is a design choice not settled in the docs (see Open Questions).
- No `permissions:`, `concurrency:` or `environment:` keys exist in the file (grep of the inspected file). A deploy needs serialisation, because two quick merges could otherwise run `migrate` + restart concurrently on the single 256 MB server. This is an inference from the single-server constraint, not an observed failure.
- `check --deploy` in CI runs with a weak secret and exits per Django's default fail level; the runbook accepts local warnings W004/W008/W009 (runbook Part 2). Not a deploy blocker.

### 2. The deploy sequence (what the job must run)

Runbook order, run as root on the VPS ([local-to-vps-deploy-instruction.md:170-211](../deployment/local-to-vps-deploy-instruction.md#L170-L211)):

1. `su app -s /bin/sh -c 'cd /opt/money-allocation/src; git pull --ff-only'`
2. `uv sync --frozen --python-preference only-system --no-install-package mysqlclient` then `uv pip install --no-deps /opt/wheels/mysqlclient-2.3.0-cp312-cp312-linux_x86_64.whl`, "both, in this order, every time" (line 184).
3. `.venv/bin/python manage.py migrate` and `collectstatic --noinput`, after sourcing `/etc/money-allocation.env`.
4. `rc-service money-allocation restart`.
5. Verify: `curl http://127.0.0.1:20541/healthz`, `check --deploy` expecting exactly two warnings (W004, W008), then public `curl https://frog03-20541.wykr.es/healthz`.

Constraints that bind the job:

- Never `uv run` on the VPS (re-triggers the `mysqlclient` build) ([runbook:202-204](../deployment/local-to-vps-deploy-instruction.md#L202-L204); repo memory).
- The wheel path in step 2 hard-codes `mysqlclient-2.3.0-cp312`; a `mysqlclient` bump in `uv.lock` would break the step silently until it runs (inference from the hard-coded filename).
- `scripts/launch_vps.sh` mirrors steps 1-4 but: has no shebang or `set -e` (the `&&` chain gives fail-fast), is not executable (`-rw-rw-r--`), uses `git pull` (not a pinned ref), and has no health check. It is tracked in git (`git ls-files`).
- Admin-sync guard: `/etc/init.d/money-allocation` has a hand-edited `start_pre()` running `manage.py check_admin_sync`; on drift `rc-service restart` fails synchronously with a one-line message (repo memory, F9). That file is not in the repo. A restart failure must therefore fail the workflow, and the job needs no special handling beyond a non-zero exit.
- `rc-service status` can report "started" after a crash; `/healthz` is the only reliable liveness signal ([lessons.md "`rc-service status` can lie"](../../foundation/lessons.md)). `/healthz` does a real `SELECT 1` and returns 503 on DB failure ([views.py:13-24](../../../money_allocation/views.py#L13-L24)). It does not expose the deployed commit, so "the new SHA is live" cannot be asserted from it alone (observed from the inspected view).

### 3. Access path: the unresolved blocker

- Documented access: `ssh frog@frog03.mikr.us -p 10541`, `sudo su` (runbook line 164; skill lines 12, 54-57). The skill states `sudo` prompts for a password (lines 17-19).
- `su app` and `rc-service` both need root, and the `app` user cannot run `rc-service`. The deploy key on the box belongs to `app` and is read-only; the VPS can fetch from the private repo but not push ([deployment-plan.md:292-293](../deployment/deployment-plan.md#L292-L293), repo memory).
- `infrastructure.md` assumes "direct root SSH access" and a "dedicated deploy keypair" with the key and FROG's non-standard port in repo secrets ([infrastructure.md:198](../../foundation/infrastructure.md#L198)), but a search of `context/**`, the skill and `AGENTS.md` for `PermitRootLogin`, `sudoers`, `doas`, `passwordless` found no record of either being configured (search miss over those paths only, not proof of absence on the server).
- Options that would work technically, each needing a server-side change the user must approve and perform (none verified): (a) a CI-only SSH key for a user with NOPASSWD sudo; (b) a CI-only key allowed root login; (c) a single root-owned deploy script, invoked via a restricted `authorized_keys` `command=` or a narrow sudoers rule, taking only a SHA. Option (c) narrows blast radius, relevant because infrastructure.md itself calls root-equivalent access a weakness (Devil's Advocate #3).
- Per the `vps-root-session` rules, an agent must not handle the sudo password; this step is human-only.

### 4. Action choice and secrets

- `infrastructure.md` names `appleboy/ssh-action` ([infrastructure.md:198](../../foundation/infrastructure.md#L198)). Its README (fetched 2026-10-07, master, latest release v1.2.5) lists inputs `host`, `port`, `username`, `key`, `fingerprint` (SHA256 host-key check), `script`/`script_path`, `envs`, `command_timeout` (default 10m); `script_stop` was removed and `set -e` must be placed in the script. Third-party action: pinning by SHA vs tag `@v1` is a supply-chain choice. A plain `ssh` step with a pinned `known_hosts` is an alternative with no third-party code (not evaluated further).
- Secrets needed (names are a design choice): SSH private key, host, port (10541), username, host-key fingerprint. Secrets are stored per `infrastructure.md:162`. Whether the repository secrets exist now is unknown; not checkable from the workspace.
- Runtime env on the VPS stays in `/etc/money-allocation.env`; no app secret needs to travel through GitHub for a git-pull deploy (observed from the runbook flow). `infrastructure.md:162` lists `SECRET_KEY` and admin credentials as GitHub secrets "injected at deploy time", which does not match the actual flow (the runbook never injects them). Verdict: contradicted for the current flow.

### 5. Rollback and migrations

- Design on record: one workflow, also `workflow_dispatch` with an optional `ref` input; rollback means re-running against an older SHA. It never auto-reverses migrations ([infrastructure.md:163, 173](../../foundation/infrastructure.md#L163)). Roadmap Unknown: whether to keep this `ref` input; owner user, non-blocking ([roadmap.md:343-344](../../foundation/roadmap.md#L343-L344)).
- Runbook rollback today is `git checkout <good-commit>` then repeat steps 2-4 ([runbook:252-257](../deployment/local-to-vps-deploy-instruction.md#L252-L257)). It leaves the checkout on a detached HEAD, after which step 1's `git pull --ff-only` cannot fast-forward (inference from git semantics, not run). A deploy that always does `git fetch` + checkout of an explicit SHA avoids this and serves both push and manual-ref cases.
- `ledger/migrations/` contains only `__init__.py` at this commit, so no deploy so far has exercised a ledger migration under automation (observed: `ls ledger/migrations`). The first schema-bearing change (S-03) will be the first real test of migrate-on-deploy.
- No database backup exists on FROG; a destructive migration is not recoverable ([runbook:260](../deployment/local-to-vps-deploy-instruction.md#L260)). The pipeline must stay forward-only.
- Rollback to an older SHA with a newer, already applied migration leaves code and schema out of step; this is the documented limit, not a bug.

### 6. What automation does not cover

- The runbook flags admin login over HTTPS as "the one check no automation currently covers" (runbook, Part 3 step 5 closing paragraph). A post-deploy login smoke test is a listed follow-up seed for the workflow ([deployment-plan.md:485](../deployment/deployment-plan.md#L485), item 3); it is not required by the S-10 outcome text in the roadmap.
- `check --deploy` on the VPS should show exactly two warnings after a deploy (W004, W008) per the runbook; asserting that automatically would add a parse step the docs do not require.

## Code References

- `.github/workflows/tests.yml:3` - triggers `[push, pull_request]`, no `workflow_dispatch`
- `.github/workflows/tests.yml:59-85` - lint, mypy, MariaDB assert, migrate, test, check --deploy
- `scripts/launch_vps.sh:1-6` - chained deploy commands (no shebang, no `set -e`, not executable)
- `money_allocation/views.py:13-24` - `/healthz` DB round-trip, 503 on failure
- `context/changes/deployment/local-to-vps-deploy-instruction.md:164-211` - validated deploy steps
- `context/changes/deployment/local-to-vps-deploy-instruction.md:252-257` - code rollback via checkout
- `context/foundation/infrastructure.md:162-164, 173, 196-198` - secrets, rollback, approval, Phase 2 step 7
- `context/foundation/roadmap.md:331-352` - S-10 definition, unknowns, risk
- `.github/skills/vps-root-session/SKILL.md:17-19, 54-57` - sudo password prompt

## Architecture Insights

- The repo already encodes "CI is the correctness gate, deploy verifies wiring only" ([local-vs-vps-mismatch-inspection.md, "So how is the deploy verified"]); the deploy job should not run `manage.py test` on the VPS (shared DB grants include `DROP` on `db_f3541.*`; repo memory).
- Server-side state not in git (`/etc/init.d/money-allocation`, `/etc/money-allocation.env`, `/opt/wheels`) means the pipeline is only as reproducible as that hand-maintained state. A deploy cannot update the init script.
- Lesson "Enumerate what a reused framework surface grants beyond the requirement" applies by analogy: a CI SSH key with root grants far more than "deploy this SHA".

## Historical Context (from prior changes)

- `context/changes/deployment/deployment-plan.md` - "Phase 2's `deploy.yml` will copy its commands verbatim from that record" (line 441). Supported for the commands in the deploy record; contradicted by `infrastructure.md` step 7's older command list, which predates the 2026-09-28 corrections (`UV_FIND_LINKS` finding, service name).
- `context/archive/2026-10-01-ledger-app-foundation/` - delivered the CI type/lint gates S-10 depends on.
- `deployment-plan.md` "Further considerations" item 2 and the risk register: a monthly scheduled curl to prevent inactivity deletion is a Phase 2 option. Supported as an optional extra; not in S-10's outcome text.
- Prior `lessons.md` entries on `rc-service status` and on terminal output apply directly to verification design.

## Related Research

None under `context/changes/**/research.md` or `context/archive/**/research.md`.

## Open Questions

1. **Root access path for CI** (blocking): which of options (a)-(c) in §3, or another, will be configured on FROG? Needs a human on the server; sudoers/sshd state was not inspected.
2. **Workflow shape**: add a `deploy` job to `tests.yml` (`needs: test`, only on `push` to `main`) versus a new `deploy.yml`. With the `workflow_dispatch` rollback input, should an older-SHA run re-execute the test gate or skip it? Not settled in the docs.
3. **Keep the `workflow_dispatch` `ref` rollback** (roadmap Unknown, non-blocking).
4. **Post-deploy checks**: health check only, or also a login smoke test and asserting the two-warning `check --deploy` result.
5. **Does branch protection exist on `main`?** Direct pushes to `main` (the runbook does `git merge --ff-only` then `git push`) would also trigger a deploy; whether a PR-only merge is intended was not found in the docs. Not checkable from the workspace.
6. **Stale docs to correct when planning**: `infrastructure.md:198` (command list, service name) and `infrastructure.md:162` (secrets injected at deploy time).
7. **Third-party action policy**: `appleboy/ssh-action` (tag vs SHA pin) versus plain `ssh`.
8. Unverified: whether GitHub repository secrets already exist; the current commit running on the VPS (last recorded deploy `17a221e`, 2026-09-28; later `init.d` edits per repo memory).
