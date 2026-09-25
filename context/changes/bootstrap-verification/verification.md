---
bootstrapped_at: 2026-09-23T13:40:45Z
starter_id: django
starter_name: Django
project_name: 10x-money-allocation
language_family: python
package_manager: uv
cwd_strategy: native-cwd
bootstrapper_confidence: verified
phase_3_status: ok
audit_command: pip-audit --format json
---

## Hand-off

```yaml
starter_id: django
package_manager: uv
project_name: 10x-money-allocation
hints:
  language_family: python
  team_size: solo
  deployment_target: self-host
  ci_provider: github-actions
  ci_default_flow: auto-deploy-on-merge
  bootstrapper_confidence: verified
  path_taken: standard
  quality_override: false
  self_check_answers: null
  has_auth: true
  has_payments: false
  has_realtime: false
  has_ai: false
  has_background_jobs: false
```

## Why this stack

A solo saver-ledger MVP with a hard three-week after-hours budget can afford almost
no infrastructure work, and nearly every requirement in the PRD maps onto something
Django already ships: username/password sign-in, password change, admin-created
accounts, per-user data isolation, integer-money models, migrations, and an
append-only transaction table. Django is the recommended default for a Python web
app and its scaffolding confidence is verified, so bootstrapping should be smooth.
Deployment is self-hosted on a small Mikr.us VPS, which suits the expected load
(a few dozen users, low traffic, small data) and avoids a platform bill; CI runs on
GitHub Actions with auto-deploy on merge to main. The one known gap is that plain
Django is not type-annotated, so an agent reasons less reliably from source alone —
compensated by a project convention of type hints everywhere, explicit schema
validation at form/API boundaries, and mypy in CI, recorded in the project's
instruction file. FastAPI was the alternative considered and rejected: it would have
meant hand-building auth, ORM, and migrations this timeline cannot absorb.

## Pre-scaffold verification

| Signal      | Value                                     | Severity | Notes                                                        |
| ----------- | ------------------------------------------ | -------- | ------------------------------------------------------------- |
| PyPI package | django v6.1.1 published 2026-09-02T17:20:39Z | fresh    | card's `docs_url` (docs.djangoproject.com) is not a GitHub repo, so PyPI release recency was used as the best-effort recency signal instead of the GitHub check |
| GitHub repo | not run                                    | n/a      | `docs_url` (`https://docs.djangoproject.com`) does not point at `github.com/<owner>/<repo>`; no GitHub recency check performed |

Recency: django v6.1.1 published 2026-09-02 (fresh). Proceeding.

## Scaffold log

**Resolved invocation**: `uv venv && uv pip install django && django-admin startproject money_allocation .`
**Strategy**: native-cwd
**Exit code**: 0
**Pre-flight files-to-touch**: `manage.py`, `money_allocation/__init__.py`, `money_allocation/settings.py`, `money_allocation/urls.py`, `money_allocation/asgi.py`, `money_allocation/wsgi.py`, `.venv/` (uv-managed virtualenv)
**Files written by CLI**: 6 (plus the `.venv/` virtualenv created by `uv venv`)
**Pre-existing files preserved**: `context/`, `.git/`, `.github/`, `.agents/`, `idea-notes-eng.md`, `idea-notes-pl.md`, `skills-lock.json`, `.10x-cli.json` — none touched by the scaffold

Note: the card's `cmd_template` is `django-admin startproject {name} .`; the card also carries a `pre: "pip install django"` step (adapted here to `uv venv && uv pip install django` per the hand-off's `uv` package manager) to make `django-admin` available before the template runs. `{name}` could not be substituted with the literal `.` (Django requires a valid Python identifier for the project name) — substituted with `money_allocation`, the snake_case form of `project_name` (`10x-money-allocation`), consistent with the template's own `.` destination argument for the native-cwd strategy.

`.gitignore` handling: created post-scaffold (see "Post-scaffold follow-up" below) — absent in scaffold (django-admin does not generate one) and absent in cwd at scaffold time.

### Post-scaffold follow-up: uv project mode

`uv pip install django` (the pre-step above) runs in uv's pip-compatible mode — it manages `.venv/` directly and does not produce `pyproject.toml` or `uv.lock`. Per the hand-off's `deployment_target: self-host`, the user asked to convert to uv's **project mode** ahead of any VPS migration, so the following manual follow-up ran after Step 4 (not part of the automated v1 workflow):

```
uv init --bare --vcs none --name 10x-money-allocation --no-pin-python .
uv add django
```

Result: `pyproject.toml` (`dependencies = ["django>=6.1.1"]`) and `uv.lock` now exist at the project root. `uv run python manage.py check` confirmed the scaffold still works under project mode. A `.gitignore` was added at this point (`​.venv/`, `__pycache__/`, `*.pyc`, `db.sqlite3`) — the file did not exist in cwd and django-admin does not generate one, so no conflict-matrix merge was needed.

## Post-scaffold audit

**Tool**: pip-audit --format json
**Summary**: 0 CRITICAL, 0 HIGH, 0 MODERATE, 0 LOW
**Direct vs transitive**: not distinguished by this tool

0 findings across CRITICAL, HIGH, MODERATE, and LOW. Clean tree (31 packages scanned, including Django 6.1.1 and its transitive dependencies plus pip-audit's own toolchain).

## Post-bootstrap amendment — Django downgraded to 5.2 LTS (2026-09-25)

Everything above is the bootstrap record as it ran on 2026-09-23 and is left unedited. This
section records a dependency change made afterwards, for a reason the bootstrap could not have
known.

**What changed**: `dependencies` went from `django>=6.1.1` to `django>=5.2,<6.0`, and
`mysqlclient>=2.3.0` was added. `uv lock` resolved Django to 5.2.17.

**Why**: deployment targets FROG's free shared database, which was verified over SSH to be
**MariaDB 10.5.29** — not MySQL, as its label suggests. Django 6.x sets
`minimum_database_version = (10, 11)` for MariaDB and raises `NotSupportedError` at connect
time with no override; Django 5.2 LTS sets `(10, 5)`. So the bootstrapped version simply could
not have connected to the intended production database. Full evidence in
[context/foundation/infrastructure.md](context/foundation/infrastructure.md) under "Live
verification on the host", and the deploy consequences in
[context/changes/deployment/deployment-plan.md](context/changes/deployment/deployment-plan.md).

**Why 5.2 specifically**: it is the LTS, supported through April 2028 — comfortably past this
project's horizon. The scaffold has no apps, models, or views yet, so the downgrade cost
nothing: `uv run python manage.py check` reports "no issues (0 silenced)" on 5.2.17.

**Why `mysqlclient` is a base dependency**: the project runs **one database engine everywhere**
— MariaDB 10.5 locally via `docker-compose.yml`, in CI via a service container, and on FROG.
The bootstrap's SQLite default is gone. Most testing happens locally during development, so a
local engine that differs from production turns every engine difference into a production bug,
in money arithmetic that must not be wrong. The driver compiles from source, so a first clone
needs `apt install libmariadb-dev` once (the MariaDB connector specifically, matching what
production links) — accepted as a setup step rather than dodged with an optional extra, which
would just invite the drift back in.

**Consequence for the audit above**: the `pip-audit` run is against the Django 6.1.1 tree and
is now stale. Re-run `uv run --with pip-audit pip-audit` before the first deploy — Django 5.2
is a supported LTS receiving security fixes, so a clean result is expected, but it has not
been re-verified.

## Hints recorded but not acted on

| Hint                     | Value              |
| ------------------------ | ------------------- |
| bootstrapper_confidence  | verified             |
| quality_override         | false                |
| path_taken               | standard             |
| self_check_answers       | null                 |
| team_size                | solo                 |
| deployment_target        | self-host            |
| ci_provider              | github-actions       |
| ci_default_flow          | auto-deploy-on-merge |
| has_auth                 | true                 |
| has_payments             | false                |
| has_realtime             | false                |
| has_ai                   | false                |
| has_background_jobs      | false                |

## Next steps

Next: a future skill will set up agent context (CLAUDE.md, AGENTS.md). For now, your project is scaffolded and verified — happy hacking.

Useful manual steps in the meantime:
- `git add -A` your scaffold once you've reviewed it — no `git init` needed, this repo already has history.
- Add a `.gitignore` (none was generated by the Django CLI) — at minimum ignore `.venv/`, `__pycache__/`, `*.pyc`, and `db.sqlite3`.
- Run `python manage.py migrate` and `python manage.py createsuperuser` to get the admin-created-accounts flow working per the PRD.
- Address audit findings per your project's risk tolerance — none found in this run.
