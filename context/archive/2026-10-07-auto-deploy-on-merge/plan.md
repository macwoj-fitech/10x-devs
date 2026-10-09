# Auto-deploy on merge to `main` Implementation Plan

## Overview

Promote the hand-validated SSH deploy (runbook Part 3) into a GitHub Actions workflow. A push to `main` runs the full CI gate, then deploys that exact commit to the FROG VPS; a manual `workflow_dispatch` with a `ref` input redeploys an older commit as the rollback. Root rights on the server are never handed to CI: the CI key can only run one root-owned script that accepts a commit SHA.

## Current State Analysis

- CI is one job `test` in [.github/workflows/tests.yml](../../../.github/workflows/tests.yml), triggered on `[push, pull_request]`, with a `mariadb:10.5` service and steps: grants, libmariadb headers, `uv sync --frozen`, ruff, mypy, MariaDB assertion, migrate, test, `check --deploy`. No `permissions`, `concurrency`, `workflow_call` or `workflow_dispatch`.
- The validated deploy is runbook Part 3 ([local-to-vps-deploy-instruction.md:158-235](../deployment/local-to-vps-deploy-instruction.md#L158-L235)); [scripts/launch_vps.sh](../../../scripts/launch_vps.sh) chains the same commands but uses `git pull`, hard-codes the wheel filename, has no shebang and no health check.
- Every step needs root (`su app`, `rc-service`); `sudo` prompts for a password, so CI has no usable access path today. Nothing about sudoers or sshd is recorded in the repo.
- `/healthz` does a real `SELECT 1` and returns 503 on DB failure ([money_allocation/views.py:13-24](../../../money_allocation/views.py#L13-L24)); `rc-service status` is not trustworthy right after a crash ([lessons.md](../../foundation/lessons.md)).
- [infrastructure.md:162, 198](../../foundation/infrastructure.md#L162) is stale against the runbook (command list, service name, "SECRET_KEY injected at deploy time").
- `/etc/init.d/money-allocation` (with the `check_admin_sync` `start_pre()` guard), `/etc/money-allocation.env` and `/opt/wheels` live only on the server.

## Desired End State

Merging to `main` produces a green deploy run with no SSH session: CI gate passes, the server checks out that SHA, syncs, migrates, collects static, restarts, passes a local `/healthz` and the warning allowlist, and the public `https://frog03-20541.wykr.es/healthz` returns 200. Dispatching the workflow with an older `ref` redeploys it without re-running tests. A failure at any step turns the run red. Verified by one real push-to-`main` deploy and one real `ref` rollback (Phase 3).

### Key Discoveries:

- `uv.lock` has no Linux `mysqlclient` wheel, so deploy must be `uv sync --no-install-package mysqlclient` followed by the `/opt/wheels` wheel install, in that order, never `uv run` ([runbook:177-205](../deployment/local-to-vps-deploy-instruction.md#L177-L205)).
- A detached HEAD (rollback) breaks the runbook's `git pull --ff-only`; deploying by explicit SHA (`fetch` + `checkout --detach`) serves both push and rollback ([research.md §5](research.md)).
- The init script's `start_pre()` makes a drifted admin fail `rc-service restart` synchronously, so a non-zero restart must fail the run and needs no special handling.
- `check --deploy` exits 0 with warnings; any allowlist check has to parse warning IDs from its output.

## What We're NOT Doing

- Branch protection on `main` (a direct push to `main` also deploys; that is accepted).
- Auto-reversing migrations, running tests on the VPS, or any database backup. The pipeline is forward-only.
- A post-deploy admin-login smoke test, or storing admin credentials in GitHub.
- Updating `/etc/init.d/money-allocation`, `/etc/money-allocation.env` or the wheel from the pipeline.
- A scheduled keep-alive curl, a GitHub `environment` with approvals, or `appleboy/ssh-action`.
- Handling the server `sudo` password in any agent-run step (human-only).

## Implementation Approach

Three layers, built in dependency order:

1. A server-side script is the only thing CI can trigger. It validates its single argument, serialises concurrent runs with a lock, does the deploy and verifies locally. It lives in git as the source of truth and is installed root-owned by the operator.
2. `deploy.yml` calls the existing CI as a reusable workflow for the gate, then SSHes with plain `ssh` and runs the script, then checks the public URL.
3. Docs are corrected to match, and the whole path is proven on the real server.

Overlapping deploys are queued, not cancelled: the server script blocks on `flock`, so every run that reaches the server executes one after another in arrival order. No workflow-level `concurrency` group is used, because GitHub keeps only the newest pending run and could silently drop a queued rollback.

## Phase 1: Server deploy script and access path

### Overview

Replace `scripts/launch_vps.sh` with a validated, lock-serialised deploy script and document how the operator installs it with a restricted key. After this phase a deploy can be triggered over SSH with only a SHA, by hand, before any workflow exists.

### Changes Required:

#### 1. Deploy script

**File**: `scripts/vps_deploy.sh` (replaces `scripts/launch_vps.sh`, which is deleted)

**Intent**: One POSIX `sh` script (Alpine busybox) that performs the runbook Part 3 sequence for an explicit commit and fails fast with a clear message. It replaces the unpinned, unchecked `launch_vps.sh`.

**Contract**:
- Single argument: a 40-hex-character commit SHA. Anything else exits 2 before touching git, the lock or the service. Input arrives via the forced command's `$SSH_ORIGINAL_COMMAND`.
- Rejects a SHA that is not an ancestor of `origin/main` (after `git fetch`), so dispatch cannot deploy an unmerged branch.
- Takes a blocking `flock` on a lock file before any mutation, and ignores SIGHUP/SIGPIPE in the shell. That does not protect child processes writing to a closed channel, so cancelling a deploy run is unsafe and documented as such in the runbook.
- As `app`: `git fetch`, `git checkout --detach <sha>`, `uv sync --frozen --python-preference only-system --no-install-package mysqlclient`, `uv pip install --no-deps` of the single `/opt/wheels/mysqlclient-*.whl` (fails unless exactly one matches), then `migrate` and `collectstatic --noinput` via `.venv/bin/python` after sourcing `/etc/money-allocation.env`. Never `uv run`.
- As root: `rc-service money-allocation restart`; then polls `http://127.0.0.1:20541/healthz` with retries and fails unless it returns 200.
- Runs `check --deploy` and fails if any warning ID other than `security.W004` and `security.W008` appears; the allowlist is a named constant at the top with a comment saying why (TLS terminates at FROG's proxy).
- Prints the deployed short SHA on success.

#### 2. CI lint of the script

**File**: `.github/workflows/tests.yml`

**Intent**: Catch shell mistakes in the script that only run on the server. Add a `ShellCheck` step running `shellcheck scripts/vps_deploy.sh` (preinstalled on `ubuntu-latest`).

**Contract**: step added before the Python steps; no other change in this phase.

#### 3. Operator install and access runbook

**File**: `context/changes/deployment/local-to-vps-deploy-instruction.md`

**Intent**: Add a "One-time CI access setup" section for the human to follow over the existing SSH+`sudo su` path. Agents do not run it (sudo password).

**Contract**: documents (a) installing the repo script root-owned at `/usr/local/sbin/deploy-money-allocation` (mode 0755), (b) generating a CI-only ed25519 keypair, (c) an `authorized_keys` entry on `frog` with `restrict` and `command="sudo -n /usr/local/sbin/deploy-money-allocation \"$SSH_ORIGINAL_COMMAND\""`, (d) a sudoers rule permitting only that script for `frog` without a password, (e) confirming busybox `flock` exists, (f) capturing the server host key line for the `known_hosts` secret, and (g) that changing deploy steps later means re-copying the script by hand.

### Success Criteria:

#### Automated Verification:

- Script parses under busybox-style sh: `sh -n scripts/vps_deploy.sh`
- Script rejects bad input before any side effect: `sh scripts/vps_deploy.sh not-a-sha; test $? -eq 2`
- Script rejects missing input: `sh scripts/vps_deploy.sh; test $? -eq 2`
- ShellCheck is clean: `shellcheck scripts/vps_deploy.sh` (runs in CI; locally only if installed)
- Existing gates unaffected: `scripts/lint.sh && scripts/typecheck.sh`
- `launch_vps.sh` is gone and nothing references it: `test ! -e scripts/launch_vps.sh`

#### Manual Verification:

- Operator completed the one-time setup on the VPS and the script is installed root-owned.
- From the laptop with the CI key only: `ssh -i <ci-key> -p 10541 frog@frog03.mikr.us <current-main-sha>` deploys and exits 0.
- The same key with another command (`ssh ... whoami`) or a non-SHA argument is refused and gives no shell.
- Two simultaneous invocations run one after the other, not interleaved.

**Implementation Note**: After completing this phase and all automated verification passes, pause here for manual confirmation from the human that the manual testing was successful before proceeding to the next phase. Phase blocks use plain bullets; the checkboxes live in `## Progress`.

---

## Phase 2: Deploy workflow

### Overview

Add `deploy.yml`, make the existing CI callable as the gate, and wire plain `ssh` to the restricted key with a public health check.

### Changes Required:

#### 1. Make CI reusable and stop double-running on `main`

**File**: `.github/workflows/tests.yml`

**Intent**: Let `deploy.yml` reuse the one CI job as its gate, and avoid running CI twice for a merge to `main`.

**Contract**: triggers become `push` with `branches-ignore: [main]`, `pull_request`, and `workflow_call`. The job body is unchanged.

#### 2. Deploy workflow

**File**: `.github/workflows/deploy.yml` (new)

**Intent**: Gate on CI, then deploy the commit and verify the public URL; also serve as the rollback entry point.

**Contract**:
- Triggers: `push` to `main`; `workflow_dispatch` with an optional string input `ref` (SHA, tag or branch; default empty meaning the run's own SHA).
- `permissions: contents: read`. No `concurrency` group (queueing is the server lock's job; cancelling a deploy run is unsafe).
- Job `test`: `uses: ./.github/workflows/tests.yml`, only for `push` events.
- Job `deploy`: `needs: test`, runs when `test` succeeded or the event is `workflow_dispatch` (rollback skips the suite by decision). Checks out with full history, resolves `ref` (or `github.sha`) to a full 40-hex SHA with `git rev-parse --verify <ref>^{commit}`, writes the CI key and pinned `known_hosts` from secrets with strict host-key checking, and runs `ssh -p <port> frog@<host> <sha>`. Fails on any non-zero exit.
- Then waits on `https://frog03-20541.wykr.es/healthz` with retries (`curl --fail --retry`) and fails unless it returns 200.
- Secrets (repository secrets): `DEPLOY_SSH_KEY`, `DEPLOY_KNOWN_HOSTS`, `DEPLOY_HOST`, `DEPLOY_PORT`. The key file is created with mode 600 and never echoed. The ref input is passed through an environment variable, not interpolated into the shell script.

### Success Criteria:

#### Automated Verification:

- Both workflow files parse as YAML: `python -c "import yaml,sys; [yaml.safe_load(open(f)) for f in ('.github/workflows/tests.yml','.github/workflows/deploy.yml')]"`
- `deploy.yml` has no `concurrency` key and no third-party deploy action: `! grep -nE 'concurrency:|appleboy' .github/workflows/deploy.yml`
- The PR's own `Tests` run passes on its branch (gate unchanged): `gh run list --workflow tests.yml --branch <branch> --limit 1`
- Lint and type gates unaffected: `scripts/lint.sh && scripts/typecheck.sh`

#### Manual Verification:

- The four repository secrets exist and `DEPLOY_KNOWN_HOSTS` contains the FROG host key line.
- Merging this PR to `main` triggers exactly one `Deploy` run (and no separate `Tests` run) that goes green.
- A `workflow_dispatch` run with an older `ref` skips the test job and redeploys that commit.
- Dispatching with a SHA of an unmerged branch is rejected by the server script and the run is red.

**Implementation Note**: After completing this phase and all automated verification passes, pause here for manual confirmation from the human that the manual testing was successful before proceeding to the next phase.

---

## Phase 3: Docs correction and live proof

### Overview

Bring the written record in line with what was built and prove both entry points on the real server.

### Changes Required:

#### 1. Foundation doc

**File**: `context/foundation/infrastructure.md`

**Intent**: Replace the stale Phase 2 step 7 and secrets line so they describe the real flow.

**Contract**: step 7 names `deploy.yml`, the gate via `workflow_call`, SHA-based checkout, the two-step `uv sync` + wheel install, `collectstatic`, service `money-allocation`, plain `ssh` to a forced-command script, and `workflow_dispatch` `ref`. The line at 162 says CI holds only an SSH key, host, port and known-hosts; `SECRET_KEY` and admin credentials stay in `/etc/money-allocation.env` on the server.

#### 2. Runbook

**File**: `context/changes/deployment/local-to-vps-deploy-instruction.md`

**Intent**: Make the manual path the fallback and fix rollback wording.

**Contract**: Part 3 opens with a note that routine deploys are automated and the manual steps are the fallback; the rollback section replaces `git checkout <good-commit>` with "dispatch Deploy with `ref`" and notes that a manual detached checkout breaks `git pull --ff-only`; the admin-login-in-browser check stays marked as manual.

#### 3. Project guide

**File**: `AGENTS.md`

**Intent**: One short entry so future agents know deploy is automatic and the VPS script is not a free-for-all.

**Contract**: a "Deploy" bullet pointing at `.github/workflows/deploy.yml` and `scripts/vps_deploy.sh`, stating that pushing to `main` deploys.

### Success Criteria:

#### Automated Verification:

- No stale references remain: `! grep -rn 'django-app restart\|launch_vps' context/foundation AGENTS.md scripts`
- Markdown links in edited docs resolve: `grep -c 'deploy.yml' context/foundation/infrastructure.md` returns at least 1
- Gates unaffected: `scripts/lint.sh && scripts/typecheck.sh`

#### Manual Verification:

- A real push to `main` deploys end to end and the public `/healthz` returns 200.
- The admin login at `https://frog03-20541.wykr.es/admin/` works in a browser after an automated deploy (styled page, successful POST).
- A rollback dispatch to the previous SHA succeeds and the previous behaviour is live.
- A deliberately failing step (for example a bad `ref`) leaves the run red and the server on its previous commit.

**Implementation Note**: Final phase; after verification, the change is ready for review and archive.

---

## Testing Strategy

### Unit Tests:

- No Python tests: no app code changes. The script's argument validation is exercised by the exit-code checks in Phase 1; ShellCheck covers shell mistakes.

### Integration Tests:

- Phase 1 manual SSH invocation with the restricted key, Phase 2 dispatch run, Phase 3 push-to-`main` run and rollback run on the real VPS.

### Manual Testing Steps:

1. Install the script and key per the runbook, deploy the current `main` SHA by hand with the CI key.
2. Try a non-SHA argument and an unrelated command with the same key; both must be refused.
3. Start two deploys at once and confirm they serialise.
4. Merge a trivial change and watch `Deploy` go green, then dispatch a rollback.

## Performance Considerations

The server has 256 MB RAM and no swap; the lock guarantees at most one migrate/sync/restart at a time. The script does no compilation (wheel is prebuilt).

## Migration Notes

Forward-only: `migrate` is the only schema command; destructive migrations remain a human SSH decision. Rolling back to an older SHA after a newer migration has applied leaves code and schema out of step, as documented in the runbook. `ledger/migrations/` is empty today, so the first schema-bearing slice is the first real test of migrate-on-deploy. The server copy of the script is not updated by deploys; a changed `scripts/vps_deploy.sh` must be re-installed by the operator.

## References

- Related research: `context/changes/auto-deploy-on-merge/research.md`
- Validated manual deploy: `context/changes/deployment/local-to-vps-deploy-instruction.md:158-235`
- Roadmap item: `context/foundation/roadmap.md` (S-10, MS-01)
- Current CI: `.github/workflows/tests.yml:1-85`
- Health endpoint: `money_allocation/views.py:13-24`

## Progress

> Convention: `- [ ]` pending, `- [x]` done. Append ` — <commit sha>` when a step lands. Do not rename step titles. See `references/progress-format.md`.

### Phase 1: Server deploy script and access path

#### Automated

- [x] 1.1 Script parses under busybox-style sh: `sh -n scripts/vps_deploy.sh` — da0bd69
- [x] 1.2 Script rejects bad input before any side effect: `sh scripts/vps_deploy.sh not-a-sha; test $? -eq 2` — da0bd69
- [x] 1.3 Script rejects missing input: `sh scripts/vps_deploy.sh; test $? -eq 2` — da0bd69
- [x] 1.4 ShellCheck is clean: `shellcheck scripts/vps_deploy.sh` (runs in CI; locally only if installed) — da0bd69
- [x] 1.5 Existing gates unaffected: `scripts/lint.sh && scripts/typecheck.sh` — da0bd69
- [x] 1.6 `launch_vps.sh` is gone and nothing references it: `test ! -e scripts/launch_vps.sh` — da0bd69

#### Manual

- [x] 1.7 Operator completed the one-time setup on the VPS and the script is installed root-owned — da0bd69
- [x] 1.8 From the laptop with the CI key only, deploying the current `main` SHA exits 0 — da0bd69
- [x] 1.9 The same key with another command or a non-SHA argument is refused and gives no shell — da0bd69
- [x] 1.10 Two simultaneous invocations run one after the other, not interleaved — da0bd69

### Phase 2: Deploy workflow

#### Automated

- [x] 2.1 Both workflow files parse as YAML — 7eb55d6
- [x] 2.2 `deploy.yml` has no `concurrency` key and no third-party deploy action — 7eb55d6
- [x] 2.3 The PR's own `Tests` run passes on its branch (gate unchanged) — 7eb55d6
- [x] 2.4 Lint and type gates unaffected: `scripts/lint.sh && scripts/typecheck.sh` — 7eb55d6

#### Manual

- [x] 2.5 The four repository secrets exist and `DEPLOY_KNOWN_HOSTS` contains the FROG host key line — 7eb55d6
- [x] 2.6 Merging this PR to `main` triggers exactly one `Deploy` run (and no separate `Tests` run) that goes green — 7eb55d6
- [x] 2.7 A `workflow_dispatch` run with an older `ref` skips the test job and redeploys that commit — 7eb55d6
- [x] 2.8 Dispatching with a SHA of an unmerged branch is rejected by the server script and the run is red — 7eb55d6

### Phase 3: Docs correction and live proof

#### Automated

- [x] 3.1 No stale references remain: `! grep -rn 'django-app restart\|launch_vps' context/foundation AGENTS.md scripts` — 12258ff
- [x] 3.2 Edited docs reference the new workflow: `grep -c 'deploy.yml' context/foundation/infrastructure.md` returns at least 1 — 12258ff
- [x] 3.3 Gates unaffected: `scripts/lint.sh && scripts/typecheck.sh` — 12258ff

#### Manual

- [x] 3.4 A real push to `main` deploys end to end and the public `/healthz` returns 200 — 12258ff
- [x] 3.5 The admin login works in a browser after an automated deploy (styled page, successful POST) — 12258ff
- [x] 3.6 A rollback dispatch to the previous SHA succeeds and the previous behaviour is live — 12258ff
- [x] 3.7 A deliberately failing step (for example a bad `ref`) leaves the run red and the server on its previous commit — 12258ff
