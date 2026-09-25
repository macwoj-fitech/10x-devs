---
project: 10x-money-allocation
researched_at: 2026-09-24
recommended_platform: Mikr.us FROG (self-hosted VPS)
runner_up: Railway
context_type: mvp
tech_stack:
  language: python
  framework: django
  runtime: uv
---

## Recommendation

**Deploy on Mikr.us FROG** — the free tier of Mikr.us (a Polish budget VPS provider), confirming the `deployment_target: self-host` hint already recorded in `tech-stack.md`.

This is a solo, after-hours, three-week course project with mocked demo data and no real production stakes (per `prd.md` Open Questions: "the intended real-world use has no accounts and no admin at all"). The course certification requires a CI pipeline that builds and runs tests — **deployment itself is optional** and only a bonus factor. FROG is free (one-time 5 PLN identity-verification payment), fits the low-traffic dozen-to-several-dozen-user scale, and its shared `wykr.es` subdomain proxy auto-handles HTTPS — eliminating the TLS-management burden that would otherwise be the single biggest self-host risk. The trade-off, accepted knowingly: 256MB RAM with no swap and community-only support score weak, and there's no managed process supervision or MCP/structured tool integration. Direct root SSH access substitutes reasonably well for a purpose-built CLI, though — it covers deploy, log-tail, restart, and rollback headlessly and scriptably, just without a stable typed contract or least-privilege scoping.

**Important refinement**: FROG includes a free shared MySQL database (200MB, credentials in `/root/mysql.txt`, PHPMyAdmin at `frogNN.mikr.us/pma/`) that **does not consume the server's 256MB RAM budget** and **survives a full server reinstall** — the exact disaster-recovery scenario FROG's community support covers for SQLite-on-local-disk would not. Given the app's append-only, integer-money ledger is the one thing that must not be lost, using this shared MySQL database instead of `db.sqlite3` is a stronger default than the current `tech-stack.md` assumption of SQLite, at effectively zero extra cost or RAM pressure. This is flagged as a recommended stack-level follow-up, not applied here directly (out of scope for this skill).

## Platform Comparison

| Platform | CLI-first | Managed/Serverless | Agent-readable docs | Stable deploy API | MCP / Integration | Total |
|---|---|---|---|---|---|---|
| Mikr.us FROG | Partial | Fail | Pass | Partial | Fail | Weak-to-Moderate |
| Railway | Pass | Pass | Pass | Pass | Pass (GA) | Strong |
| Render | Pass | Pass | Pass | Pass | Pass (GA) | Strong |

**Mikr.us FROG** — No purpose-built CLI or provisioning API, but direct root SSH access is the substitute, and it covers most of what the CLI-first criterion actually asks for: deploy, restart, log-tail, and rollback are all achievable headlessly and scriptably over SSH (exactly what the GitHub Actions pipeline in this doc does with `appleboy/ssh-action` + Alpine's OpenRC `rc-service`) — no browser required for any of those. What SSH doesn't provide is a stable, typed command contract: output is raw text with no documented schema, and access is root-equivalent rather than a platform-issued, scoped token. That gap — not the absence of headless access — is why CLI-first scores Partial rather than Pass, and why MCP/Integration is still a Fail: there's no structured, schema'd tool-calling surface at all, just a shell. Infra-level operations (reinstall, password reset) still require the `ssp.mikr.us` web panel. Docs (`wiki.mikr.us`) are markdown — an agent-parseable format — and mostly Polish; for a Polish-fluent operator (and an agent that reads Polish natively), that's a non-issue, not a drawback, so this scores Pass.

**Railway** — Full `railway` CLI (deploy, logs, redeploy-as-rollback, variable management), Nixpacks auto-detects Django, docs published as `llms.txt`, and a GA MCP server exposing 30+ structured tools. EU region (Amsterdam) available. Scores strong on every criterion — the clear pick if agent-driven ops mattered more than cost.

**Render** — Native Django deploy guide, scriptable CLI with JSON/YAML output and non-interactive auth for CI, markdown-exportable docs, GA MCP server with bundled agent skills, EU region (Frankfurt). Free tier web service cold-starts after 15 min idle; paid Postgres ($19+/mo) needed for backups/PITR. Scores strong but the free-tier Postgres 30-day expiry is a gotcha for a demo that needs to persist.

### Shortlisted Platforms

#### 1. Mikr.us FROG (Recommended)

Free, matches the already-decided self-host constraint, low enough stakes (demo data, optional deployment for certification) that its remaining gaps (no managed process supervision, no MCP/structured tool integration) are an acceptable trade for zero cost — partly offset by scriptable root SSH access, which covers routine operations (deploy, logs, restart, rollback) headlessly. Auto-HTTPS via the shared subdomain proxy removes the one risk that would otherwise dominate (self-managed TLS).

#### 2. Railway

Strongest agent-friendly score of any candidate researched (CLI, MCP, docs, deploy API all GA). Would be the pick if the goal were an agent operating the live platform post-deploy rather than a one-time course demo. ~$5/mo Hobby tier comfortably covers this app's scale.

#### 3. Render

Comparable strength to Railway, official Django deploy guide is the most explicit of any platform researched. Free web-tier cold starts and the 30-day free-Postgres expiry are the gaps versus Railway for a demo that needs to stay reachable and keep its data.

## Anti-Bias Cross-Check: Mikr.us FROG

### Devil's Advocate — Weaknesses

1. **256MB RAM with no swap possible** (LXC unprivileged forbids adding swap) — any dependency that needs compiling from source during `pip install`, or a gunicorn config with more than one worker, risks an OOM kill with no fallback memory to absorb the spike.
2. **No automated backups** — Mikr.us's backup story for FROG is limited to "full system image restore after total server destruction," not point-in-time data recovery; a bad migration or an accidental `rm` against `db.sqlite3` has no self-serve recovery path.
3. **No standing, scoped, or structured operational interface** — direct root SSH access covers routine operations (deploy, restart, log-tail, rollback) headlessly and scriptably, but it's root-equivalent (no least-privilege scoping), exists only via a manually-provisioned key rather than a platform-issued, revocable token, and returns raw unstructured text rather than a documented command contract — every deploy failure mode must be hand-coded for detection rather than relying on a stable API's exit codes or schema.
4. **Only one FROG server per identity** — no separate staging environment; every deploy goes straight to the only server, so a broken deploy is caught by users (or a CI smoke test), not by a platform health check.
5. **3-month inactivity auto-deletion** — if nobody logs in or hits the app for 3 months (plausible after a course submission is graded), the server and its data are deleted with no warning beyond the community docs.

### Pre-Mortem — How This Could Fail

The team deploys the Django app to a free Mikr.us FROG server to keep cost at zero during the three-week build. The GitHub Actions pipeline works fine at first — SSH in, `git pull`, migrate, restart gunicorn. Nobody sets up automated backups, because FROG's backup story only covers full server-destruction recovery, and "we'll add a cron backup later" never happens under deadline pressure. A migration merged late in the timeline runs against 256MB of RAM with no swap; gunicorn's single worker gets OOM-killed mid-request during a deploy that lands while a saver is submitting an interest-capitalization entry, and the app is unreachable for several minutes with no monitoring to notice automatically. Because there's only one FROG server, there's no staging environment where this would have been caught first. After the course submission is graded, nobody logs into the server again; three months later, Mikr.us's inactivity policy deletes it entirely, and the "working demo" referenced in the submission is gone by the time anyone circles back to show it off.

### Unknown Unknowns

- The 3GB disk includes the OS, so `apk` package installs, pip caches, and log growth all compete with app code and the SQLite file for the same tight budget — worth periodically checking `df -h`.
- FROG's shared `wykr.es` HTTPS proxy only terminates TLS on the assigned proxy port for that shared subdomain — a custom domain would need its own self-managed TLS (certbot), losing the auto-HTTPS benefit that makes FROG viable here.
- Outbound network traffic is restricted to a fixed port allowlist (80/443/22/3306/etc.) — most web-app and git-deploy needs are covered, but any future third-party API integration should be checked against this list before assuming it'll connect.
- FROG servers sit in Helsinki, Finland, on a shared IPv4 — acceptable for a single-region Polish/EU user base, but there's no click-to-scale or multi-region option if usage ever grew past "a few dozen users."
- Community support is explicitly scoped to "reinstall the OS or restore from a system backup after total destruction" — it does not cover debugging your own Django app or Alpine/musl-specific packaging issues; that troubleshooting is on the developer (or the agent) alone.
- The free shared MySQL database's PHPMyAdmin password **rotates on every server reinstall**, but the data itself does not — the new password must be re-read from `/root/mysql.txt` after any reinstall, or the app's `DATABASE_URL`/env config will silently point at stale credentials.
- The shared MySQL capacity ("200MB") is described as an informal/agreed limit ("umowna pojemność"), not a hard-enforced quota with a documented overage policy — worth confirming actual behavior at the limit before relying on it long-term.
- Local development and CI likely default to SQLite (Django's out-of-the-box engine) while production runs MySQL — the two engines differ in constraint enforcement, transaction/locking semantics, and migration SQL, so a bug in the proportional-split arithmetic could pass locally/in CI and fail only against the real production engine. Confirm whether the shared database is actually MySQL or MariaDB (budget shared hosts often run MariaDB under a "MySQL" label) before picking a matching local/CI image.

## Operational Story

- **Preview deploys**: None — FROG allows only one server per identity, so there is no separate preview/staging environment. Mitigate with a CI test-and-smoke-check gate in GitHub Actions before the deploy step runs, so a broken build never reaches the single live server.
- **Secrets**: Django `SECRET_KEY`, admin credential env vars, and the SSH deploy key live in GitHub Actions repository secrets (`Settings → Secrets and variables → Actions`), injected as env vars at deploy time — never committed to the repo. Only repo admins can read them; rotate by regenerating the SSH keypair and updating both the server's `authorized_keys` and the GitHub secret.
- **Rollback**: No platform-provided rollback command — Mikr.us FROG has no deploy API to call. Mitigated with a single deploy workflow that also accepts a manual `workflow_dispatch` `ref` input (see Getting Started, Phase 2) — triggering it with an older commit SHA re-runs the same `checkout <ref> && migrate && restart` steps, no separate rollback workflow to maintain. The script only ever runs `migrate` forward (idempotent, safe against any commit) and never attempts to auto-reverse a migration — that keeps it reliable for the common case (reverting an application-code bug) but it is **not** a safety net for a migration that dropped or renamed something older code still expects; undoing that requires a deliberate, manual `migrate <app> <prior_migration>` over SSH, judged case by case, never scripted.
- **Approval**: Two-phase rollout. **Phase 1 (early build)**: deploys are manual — SSH in, `git pull`, migrate, restart the service by hand — while VPS resource limits (256MB RAM, no swap) and the OpenRC service script are being validated. **Phase 2 (after the first clean end-to-end manual deploy)**: promote the same commands into the GHA workflow so merges to `main` auto-deploy per the recorded `ci_default_flow: auto-deploy-on-merge` convention; routine deploys become unattended from that point on. In both phases, treat destructive actions (dropping the database, server reinstall via `ssp.mikr.us`, rotating the admin credential) as human-only, never scripted into the pipeline.
- **Logs**: `ssh` in and tail the log file configured in the OpenRC service script's `output_log`/`error_log` (Alpine has no systemd/journald, so there's no `journalctl`). GitHub Actions' own run log covers build/deploy-time output. There is no MCP server or structured log API for this platform — log access is plain SSH only.

## Risk Register

| Risk | Source | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| OOM kill under 256MB RAM / no swap during deploy or traffic spike | Devil's advocate | M | M | Run gunicorn with a single worker; avoid dependencies needing compilation; use OpenRC's `supervise-daemon` (rather than plain `command_background`) so a crashed process auto-restarts; monitor with a lightweight `free -h` check in the deploy script before restarting the service |
| No automated backup of `db.sqlite3`, and SQLite lives on the same ephemeral local disk a reinstall would wipe | Devil's advocate | M | H | Prefer FROG's free shared MySQL database over local SQLite — it survives a full server reinstall and doesn't consume the 256MB RAM budget; if SQLite is kept, add a scheduled job that copies `db.sqlite3` off-server (e.g. as a GitHub Actions artifact) periodically |
| Hand-built CD pipeline has no rollback command | Devil's advocate | M | M | The one deploy workflow also accepts a `workflow_dispatch` `ref` input, so rollback is "re-run the same workflow against an older SHA" — documented and repeatable, not ad hoc SSH commands. It never auto-reverses migrations; a destructive schema rollback stays a manual, judged SSH action |
| Single server means no staging environment to catch a broken deploy | Devil's advocate | M | M | Require CI (build + `manage.py test` + `mypy`/`ruff`) to pass before the deploy step runs; treat CI failure as a hard gate |
| Server auto-deleted after 3 months of inactivity | Unknown unknowns | M | H | Set a recurring reminder (or a low-frequency scheduled GitHub Actions job that curl-hits the URL monthly) to keep the server active through the certification review window |
| Custom domain would lose FROG's auto-HTTPS benefit | Unknown unknowns | L | M | Stay on the shared `wykr.es` subdomain for the demo; if a custom domain is added later, budget time for self-managed certbot/nginx TLS |
| Disk (3GB total) exhausted by OS + pip cache + logs + SQLite growth | Unknown unknowns | L | M | Periodically check `df -h`; configure log rotation; avoid caching build artifacts on the server |
| Alpine/musl lacks a prebuilt wheel for a future dependency | Research finding | L | M | Prefer pure-Python packages; if a compiled dependency becomes necessary, test `apk add build-base` compilation cost against the 256MB/3GB budget before committing to it |
| Local/CI dev defaults to SQLite while production runs MySQL — engine-specific bugs (constraint enforcement, locking, migration SQL) could pass locally and fail only on FROG | Unknown unknowns | M | M | Run the same MySQL/MariaDB engine locally via a single Docker container, and add it as a GitHub Actions service container in CI so `manage.py test` runs against the real engine before every deploy; verify MySQL vs MariaDB on the actual FROG server to match the local/CI image |

## Getting Started

**Phase 1 — manual validation** (do this first, by hand over SSH, before automating anything):

1. Activate a Mikr.us FROG server at [frog.mikr.us](https://frog.mikr.us/) (requires the one-time 5 PLN verification payment) — eligibility is restricted to users in Poland.
2. Note the assigned SSH port and one of the three assigned TCP ports for the app to listen on; confirm the `wykr.es` shared-subdomain format (`frogNN-PORT.wykr.es`) for automatic HTTPS.
3. On the server (Alpine Linux): `apk add python3 py3-pip git` then set up the project with `uv` per the existing `pyproject.toml` / `uv.lock` convention (`uv sync`).
4. Read the shared MySQL credentials from `/root/mysql.txt` and point Django's `DATABASES` setting at it instead of `db.sqlite3`; use `PyMySQL` (pure-Python, no native compilation needed under the 256MB/no-swap constraint) rather than `mysqlclient`, and confirm the database uses the InnoDB engine (not MyISAM) before relying on it for the atomic proportional-split writes the business logic requires.
5. Write and manually test an OpenRC service script (Alpine uses OpenRC, not systemd) running `gunicorn` with a single worker against `money_allocation.wsgi`, listening on the assigned port over plain HTTP (the shared proxy handles TLS termination). Confirm `rc-service django-app start/stop/restart` all work cleanly, and that the app survives a VPS reboot.
6. Run through the core user story (US-01) against the deployed app once, by hand, to confirm the full happy path — migrations, static files, HTTPS via the shared proxy, MySQL persistence — all work together.

**Phase 2 — promote to CD** (once Phase 1's manual cycle is clean):

7. Add a single GitHub Actions workflow (`deploy.yml`) that runs `uv run python manage.py test` + lint, then, gated on that passing, uses `appleboy/ssh-action` (with a dedicated deploy keypair and FROG's non-standard SSH port stored as repo secrets) to run the exact same commands validated in Phase 1 — `git checkout <ref>`, `uv sync`, `manage.py migrate`, `rc-service django-app restart`. Trigger it two ways: automatically on push to `main` (`ref` = the pushed commit), and manually via `workflow_dispatch` with an optional `ref` input — the same workflow handles routine deploys and rollback to an older commit, with nothing extra to build or maintain. It never attempts to auto-reverse a migration; that stays a manual SSH decision.

## Out of Scope

The following were not evaluated in this research:
- Docker image configuration
- CI/CD pipeline setup (the CI half — build + test — is already covered by GitHub Actions independent of any hosting choice)
- Production-scale architecture (multi-region, HA, DR)
