---
change_id: deployment
title: First Deploy — Walking Skeleton to Mikr.us FROG
created_at: 2026-09-25
status: deployed (2026-09-28)
phase: 1 (manual)
platform: Mikr.us FROG
database: MariaDB 10.5.29 (FROG shared)
driver: mysqlclient 2.3.0 (prebuilt wheel, verified on VPS 2026-09-25)
django: ">=5.2,<6.0 (5.2 LTS — 6.x cannot connect to MariaDB 10.5)"
inputs:
  - context/foundation/infrastructure.md
  - context/foundation/tech-stack.md
---

# First Deploy — Walking Skeleton to Mikr.us FROG

Ship the bare Django project plus a `/healthz` endpoint to the live FROG server, backed by
FROG's **shared MariaDB 10.5** (not local SQLite), served by gunicorn under OpenRC
`supervise-daemon`, with TLS handled by the shared `wykr.es` proxy. Manual Phase 1 only — the
goal is to prove the VPS path end-to-end *before* any domain code exists, so the ledger app
later lands on a known-good runway.

The project today is `django-admin startproject` output: insecure hardcoded `SECRET_KEY`,
`DEBUG=True`, empty `ALLOWED_HOSTS`, SQLite, no `STATIC_ROOT`. So most of the work is making
it configurable, not deploying it.

## Decisions locked with the user

| Question | Answer |
| --- | --- |
| Server provisioned? | Yes — `frog@frog03.mikr.us:10541`, host `f3541.mikr.us`, assigned TCP ports 20541 / 30541 / 40541 |
| Database | FROG shared **MariaDB 10.5.29** (`/root/mysql.txt`) — survives reinstall, no RAM cost |
| Driver | `mysqlclient` 2.3.0, installed from a prebuilt wheel (see [Driver verification](#driver-verification-on-the-live-vps-2026-09-25)) |
| Deploy scope | Walking skeleton: bare project + health endpoint |
| Phases | Phase 1 only (manual SSH deploy, validated by hand) |
| GitHub remote | Exists |

## Ground rule — one engine everywhere, no SQLite

Local dev, tests, CI and production all run **MariaDB 10.5**, pinned to the same minor version
FROG runs. There is no SQLite fallback anywhere in this project.

Rationale: during intense development most testing happens locally, so a local environment that
differs from FROG converts every engine difference into a bug discovered in production. The
engines are not interchangeable in ways this app touches — `@@transaction_isolation` does not
exist on MariaDB 10.5, and constraint enforcement, locking semantics and migration SQL all
differ. A proportional interest/fee split bug can pass on SQLite and corrupt balances on FROG.

Consequences, all load-bearing:

- `mysqlclient` is a **base dependency**, not an optional extra. A clone that cannot connect to
  MariaDB is not a working clone.
- [docker-compose.yml](../../../docker-compose.yml) runs `mariadb:10.5` and passes the same
  server flags FROG reports (`utf8mb4`, InnoDB, `STRICT_TRANS_TABLES`, `REPEATABLE-READ`,
  16 MB `max_allowed_packet`). [init.sql](../../../init.sql) additionally narrows the app user
  to FROG's exact grant list — the stock image hands out `ALL PRIVILEGES`, which is *more*
  permissive than production and would hide a permission bug — and opens the `test_*` namespace
  so Django's test runner can create its scratch database. [init.sql](../../../init.sql) additionally narrows the app user
  to FROG's exact grant list — the stock image hands out `ALL PRIVILEGES`, which is *more*
  permissive than production and would hide a permission bug — and opens the `test_*` namespace
  so Django's test runner can create its scratch database.
- [.github/workflows/tests.yml](../../../.github/workflows/tests.yml) uses a `mariadb:10.5`
  service container and asserts `connection.mysql_is_mariadb` before running anything, so a
  silent fallback to SQLite fails the build instead of producing a green lie.
- `mysqlclient` has no Linux wheels on PyPI, so it compiles — developers need `libmariadb-dev`
  locally (one-time), CI installs it per run, and the VPS uses the prebuilt wheel at
  `/opt/wheels/`. Use the MariaDB connector, not `default-libmysqlclient-dev`: that pulls
  Oracle's `libmysqlclient`, whereas FROG links `libmariadb` 3.4.6.
- Pinning `mariadb:10.5` is deliberate. Bumping to `mariadb:11` or `mysql:8` re-introduces the
  exact mismatch this rule exists to prevent, and MariaDB 11 would also un-cap Django.
### Parity verified 2026-09-25

Full record, including the local↔VPS switching guide and residual differences, is in
[mismatch-inspection.md](mismatch-inspection.md). Summary:

Local container brought up and queried side by side with the values measured on FROG:

| Variable | FROG (production) | `docker-compose.yml` (local) |
| --- | --- | --- |
| `VERSION()` | `10.5.29-MariaDB-0+deb11u1` | `10.5.29-MariaDB-ubu2004` |
| `@@default_storage_engine` | `InnoDB` | `InnoDB` |
| `@@character_set_server` | `utf8mb4` | `utf8mb4` |
| `@@tx_isolation` | `REPEATABLE-READ` | `REPEATABLE-READ` |
| `@@max_allowed_packet` | `16777216` | `16777216` |
| `@@sql_mode` | `STRICT_TRANS_TABLES,ERROR_FOR_DIVISION_BY_ZERO,NO_AUTO_CREATE_USER,NO_ENGINE_SUBSTITUTION` | identical |

Same upstream 10.5.29; only the distro build string differs (Debian vs Ubuntu), which carries
no behavioural difference for SQL semantics. The `command:` flags in `docker-compose.yml` are
what force the last four rows to match \u2014 the stock image defaults differ.
## RESOLVED — Django 6.1 cannot talk to MariaDB 10.5

Found while verifying the driver. This was **independent of the driver choice**; PyMySQL would
have hit exactly the same wall.

- FROG's shared DB reports `10.5.29-MariaDB-0+deb11u1`.
- This repo's Django 6.1.1 set `minimum_database_version = (10, 11)` for MariaDB
  (`django/db/backends/mysql/features.py`). Django raises `NotSupportedError` at connect time —
  there is no override.
- Django **5.2 LTS** sets `(10, 5)`, so it is compatible.

Options considered:

| # | Option | Cost |
| --- | --- | --- |
| A | Pin `django>=5.2,<6.0` (LTS, supported to Apr 2028) | Lose 6.x features; the walking skeleton uses none of them |
| B | Keep Django 6.1, drop back to local SQLite | Data dies on VPS reinstall; needs an own backup story; matches `tech-stack.md` as written |
| C | Keep Django 6.1, self-host MariaDB 10.11 / Postgres on the VPS | Not viable — 256 MB RAM, no swap |

**Decision: A**, applied 2026-09-25. It keeps data on the reinstall-proof shared DB, which was
the whole reason for choosing MySQL in `infrastructure.md`. `pyproject.toml` now pins
`django>=5.2,<6.0`; `uv lock` resolved 5.2.17 and `manage.py check` reports no issues. The
project has no apps or models yet, so the downgrade cost nothing.

Standing consequence: lifting the `<6.0` cap is a **platform decision**, not a dependency
chore — it requires a database at MariaDB >= 10.11 first.

## Driver verification on the live VPS (2026-09-25)

Run as root on `f3541.mikr.us` before any deploy work, to settle the PyMySQL-vs-mysqlclient
question with evidence instead of a guess.

| Check | Result |
| --- | --- |
| Build `mysqlclient` 2.3.0 from sdist | ✅ 8.3 s wall, linked `-lmariadb` against `mariadb-connector-c` 3.4.6 |
| `MySQLdb.version_info` | `(2, 3, 0, 'final', 0)` — clears Django's `>= 2.2.1` gate |
| Installed size | 560 KB (`_mysql.cpython-312-x86_64-linux-musl.so`) |
| Toolchain disk cost | +309 MiB while installed (128.9 → 438.2 MiB); fully reclaimed by `apk del` |
| Prebuilt wheel | `/opt/wheels/mysqlclient-2.3.0-cp312-cp312-linux_x86_64.whl`, 156 KB |
| **Install from wheel with no compiler present** | ✅ 4 ms, only `mariadb-connector-c` (runtime) installed |
| Live DB round-trip after toolchain removal | ✅ DDL, `executemany`, `commit`, `rollback`, utf8mb4 (`zloty łódź`), `BIGINT` max |

Server facts confirmed in the same run (this discharges step 7):

- `VERSION()` → `10.5.29-MariaDB-0+deb11u1` — **MariaDB, not MySQL**
- `@@default_storage_engine` → `InnoDB`; a probe table was created and read back as `InnoDB`
- `@@character_set_server` → `utf8mb4`
- `@@tx_isolation` → `REPEATABLE-READ` (note: `@@transaction_isolation` does not exist on 10.5)
- `@@sql_mode` → includes `STRICT_TRANS_TABLES` — good, no silent truncation of money columns
- `@@max_allowed_packet` → 16 MB

Baseline after cleanup: 271 MB of 2.9 GB disk used, 222 MB of 256 MB RAM available, no swap.

## Steps

### Phase A — make the project production-configurable (local) — **DONE 2026-09-28**

0. ~~Resolve the Django/MariaDB blocker.~~ **Done** — `pyproject.toml` pins `django>=5.2,<6.0`
   and adds `mysqlclient>=2.3.0` as a base dependency; `uv lock` → Django 5.2.17.
   `docker-compose.yml` and `.github/workflows/tests.yml` now pin `mariadb:10.5` per the
   [ground rule](#ground-rule--one-engine-everywhere-no-sqlite).
1. ~~Add `gunicorn` and `whitenoise`~~ **Done** — gunicorn 26.2.0, whitenoise 6.12.0 in
   `uv.lock`. Both are pure-Python wheels, so they add nothing to the compiler-less VPS
   constraint. `libmariadb-dev` was already present locally.
2. No driver shim — `mysqlclient` *is* `MySQLdb`, so `money_allocation/__init__.py` stays empty.
   Verified on the live box; see [Driver verification](#driver-verification-on-the-live-vps-2026-09-25).
3. Rewrite the config block in `money_allocation/settings.py` to read plain `os.environ`
   (no new dependency):
   - `DEBUG` defaults **False**.
   - `SECRET_KEY` raises `ImproperlyConfigured` when absent in non-debug — the app refuses to
     start rather than falling back to an insecure default.
   - `ALLOWED_HOSTS` / `CSRF_TRUSTED_ORIGINS` comma-split from env.
   - **MariaDB backend always** — `DJANGO_DB_{NAME,USER,PASSWORD,HOST,PORT}`, with
     `OPTIONS={"charset": "utf8mb4"}`. No SQLite branch: a missing `DJANGO_DB_NAME` must raise
     `ImproperlyConfigured`, not silently fall back, per the
     [ground rule](#ground-rule--one-engine-everywhere-no-sqlite).
   - `CONN_MAX_AGE = 600` and `CONN_HEALTH_CHECKS = True`. FROG's `wait_timeout` was measured at
     28800 s, so 600 s is a wide margin; the health check turns a stale connection into a
     transparent reconnect instead of `(2006, 'MySQL server has gone away')`. Do **not** use
     `None` — `max_connections` is only 151 across all tenants. See
     [mismatch-inspection.md](mismatch-inspection.md).
   - Secure session/CSRF cookies + `X_FRAME_OPTIONS = "DENY"` when not debug.
   - `STATIC_ROOT = BASE_DIR / "staticfiles"`, WhiteNoise middleware after `SecurityMiddleware`,
     WhiteNoise staticfiles storage.
   - Do **not** set `SECURE_PROXY_SSL_HEADER` yet — see step 19.
   *Parallel with step 4.*
4. New `money_allocation/views.py` with `healthz` doing a real `SELECT 1` via
   `django.db.connection`, returning `JsonResponse({"status": "ok"})` or 503. Route it in
   `money_allocation/urls.py`. Deliberate exception to AGENTS.md's "create an app, don't put
   code in the project package" — this is infra glue, not domain code. Must not leak versions,
   settings, or stack traces. *Parallel with step 3.*
4a. Add a guarded test runner so the suite **cannot** be pointed at a remote database. The FROG
   account holds `DROP` on `db_f3541.*` — which in MariaDB permits `DROP DATABASE db_f3541` —
   and Django's runner drops without confirmation under `--noinput`, so a misconfigured
   `TEST["NAME"]` is unrecoverable. Roughly:

   ```python
   # money_allocation/test_runner.py
   from django.core.exceptions import ImproperlyConfigured
   from django.db import connections
   from django.test.runner import DiscoverRunner

   ALLOWED_TEST_DB_HOSTS = {"127.0.0.1", "::1"}

   class SafeDiscoverRunner(DiscoverRunner):
       def setup_databases(self, **kwargs):
           for alias in connections:
               host = connections[alias].settings_dict.get("HOST")
               if host not in ALLOWED_TEST_DB_HOSTS:
                   raise ImproperlyConfigured(
                       f"Refusing to run tests against non-local database host {host!r}."
                   )
           return super().setup_databases(**kwargs)
   ```

   Then `TEST_RUNNER = "money_allocation.test_runner.SafeDiscoverRunner"` in settings. CI and
   local dev both use `127.0.0.1`, so neither is affected; only a run carrying FROG credentials
   is refused. Turns "remember not to" into "cannot".
5. Add `staticfiles/` and `.env` to `.gitignore`. **Done** — both were already listed.
6. *Depends on 1–5:* smoke test locally against `docker compose up -d` (`mariadb:10.5`, the same
   tag CI uses) — `check --deploy`, `migrate`, `collectstatic --noinput`, `runserver`,
   `curl localhost:8000/healthz`. `migrate` is the meaningful exercise: it drives DDL,
   introspection, and transaction handling through the driver, and it is where a Django/MariaDB
   version mismatch surfaces. **Done — see [Phase A smoke test](#phase-a-smoke-test-2026-09-28).**

### Phase A smoke test (2026-09-28)

All against `docker compose`'s `mariadb:10.5`, using only env vars — no code path differs from
the VPS.

| Check | Result |
| --- | --- |
| Missing `DJANGO_SECRET_KEY` with `DJANGO_DEBUG` unset | `ImproperlyConfigured` — no insecure fallback |
| Missing `DJANGO_DB_NAME` (even with `DEBUG=1`) | `ImproperlyConfigured` — no SQLite fallback |
| `manage.py check` | no issues |
| `manage.py migrate` | 18 migrations applied to MariaDB (driver/DDL/transaction smoke test) |
| `collectstatic --noinput` | 127 files, 381 post-processed (manifest hashing works) |
| `manage.py test` with `DJANGO_DB_HOST=192.168.1.1` | **refused** by `SafeDiscoverRunner` |
| `manage.py test` with `DJANGO_DB_HOST=127.0.0.1` | runs; `test_db_f3541` created and dropped |
| gunicorn `DEBUG=0`, DB up: `/healthz` | `200 {"status": "ok"}` |
| gunicorn `DEBUG=0`, DB port dead: `/healthz` | `503 {"status": "error"}`; traceback to the server log only, nothing leaked in the body |
| gunicorn `DEBUG=0`: `/admin/login/` + hashed CSS | `200`, `/static/admin/css/base.96c479cedf7a.css` served `200 text/css` by WhiteNoise |

`manage.py check --deploy` (with `DEBUG=0`) leaves exactly **two** warnings, both consciously
accepted for now and both env-toggleable without a code change:

- `security.W004` (`SECURE_HSTS_SECONDS`) — `wykr.es` is a **shared** domain; HSTS from one
  tenant's subdomain is a commitment not to un-break lightly. Enable via
  `DJANGO_SECURE_HSTS_SECONDS` once the custom-domain question is settled.
- `security.W008` (`SECURE_SSL_REDIRECT`) — the app is served plain HTTP behind the shared
  TLS-terminating proxy. Turning this on before `SECURE_PROXY_SSL_HEADER` is verified (step 19)
  produces a redirect loop. Enable via `DJANGO_SECURE_SSL_REDIRECT` together with step 19.

Note `runserver` cannot be used to test the DB-down path: it runs `check_migrations()` at boot
and exits. gunicorn boots fine and fails per-request, which is the production behaviour.

### Phase B — prepare the server — **DONE 2026-09-28** *(ran against commit `a936fcf`)*

7. ~~Identify the DB engine.~~ **Done** — see
   [Driver verification](#driver-verification-on-the-live-vps-2026-09-25). Credentials live in
   `/root/mysql.txt` as `Serwer:` / `dbuser:` / `dbpass:` / `dbname:` lines; copy them into the
   env file at step 11 without echoing them.
8. `apk add git curl logrotate mariadb-connector-c`. `mariadb-connector-c` is the **runtime**
   library the wheel links against — not the `-dev` package. Alpine 3.23 already ships
   python3 3.12.14, which satisfies `requires-python >= 3.12`; uv is present at
   `/home/frog/.local/bin/uv`.
8a. Install `mysqlclient` from the prebuilt wheel at `/opt/wheels/`, so no compiler ever lands
   on the production box: `uv pip install /opt/wheels/mysqlclient-2.3.0-cp312-cp312-linux_x86_64.whl`,
   or point the whole `uv sync` at it with `UV_FIND_LINKS=/opt/wheels`. The wheel is tagged
   `cp312` and was built against the **system** interpreter, so the venv must use it
   (`--python-preference only-system`) — a uv-managed 3.13 would reject the wheel.
   To rebuild after a Python or connector upgrade:
   `apk add --virtual .build build-base python3-dev mariadb-connector-c-dev pkgconf`, `uv build
   --wheel` in the extracted sdist, then `apk del .build`. Takes under a minute.
9. `adduser -D -h /opt/money-allocation app` — gunicorn does not run as root.
10. Generate an ed25519 keypair as `app`, register the public key as a **read-only** GitHub
    deploy key, `git clone` into `/opt/money-allocation`. Read-only so a compromised VPS cannot
    push to `main`.
11. Write `/etc/money-allocation.env`, owner `root:app`, mode `0640`: a **freshly generated**
    `DJANGO_SECRET_KEY` (via `get_random_secret_key()` — never the `django-insecure-` one in
    git), `DJANGO_DEBUG=0`, `DJANGO_ALLOWED_HOSTS=frogNN-PORT.wykr.es`,
    `DJANGO_CSRF_TRUSTED_ORIGINS=https://frogNN-PORT.wykr.es`, and the `DJANGO_DB_*` values from
    step 7. Never committed.

### Phase B record (2026-09-28)

| Item | Value |
| --- | --- |
| Subdomain | **`frog03-20541.wykr.es`** — confirmed from the mikr.us panel/wiki; closes the open item in [mismatch-inspection.md](mismatch-inspection.md) |
| App port | **20541** (the subdomain maps to the first assigned port); gunicorn binds `0.0.0.0:20541` |
| Already installed | `git`, `curl`, `mariadb-connector-c`, `python3` 3.12.14 — only `logrotate` had to be added |
| Deploy key | ed25519, `SHA256:Lv67VXQsQMMM1kHi4Vy+nvIPo7K055ywMOsOXf2jYwM`, registered read-only on `macwoj-fitech/10xdevs` |
| GitHub host key | pinned in `known_hosts`, fingerprint verified as `SHA256:+DiY3wvvV6TuJJhbpZisF/zLDA0zPMSvHdkr4UvCOqU` |
| Disk | 270.9 MB → 328.1 MB of 2.9 GB |

Three deviations from the plan as written, all deliberate:

1. **uv was only at `/home/frog/.local/bin/uv`** — inside another user's home, so every deploy
   would depend on frog's home staying traversable. Copied to `/usr/local/bin/uv` (root-owned,
   0755, same 0.12.18) and verified resolvable by `app` via `PATH`. Costs 58 MB.
2. **The checkout is `/opt/money-allocation/src`, not `/opt/money-allocation`.** The latter is
   `app`'s home and already held `.ssh`, and `git clone` refuses a non-empty target. Keeping the
   deploy key *outside* the worktree is the better arrangement anyway — an untracked `.ssh/`
   sitting inside a git repo is one `git add -A` away from a leaked private key. Every later
   step that says "in `/opt/money-allocation`" means `/opt/money-allocation/src`.
3. **`DJANGO_ALLOWED_HOSTS` includes `127.0.0.1`** alongside the subdomain, because step 17
   curls the app on loopback and would otherwise get a 400 from Django's host validation.

The env file is `root:app` `0640`, 367 bytes, and every value is single-quoted so a password
with shell metacharacters could not break sourcing (this one is 10 alphanumerics — checked
without printing it). `DJANGO_SECRET_KEY` is a freshly generated `secrets.token_urlsafe(64)`
(86 chars, URL-safe alphabet only, so it is also quote-safe) — **not** the `django-insecure-`
key from git. Verified that `app` can source the file and read every value.

### Phase C local dry-run (2026-09-28)

Steps 12–13 rehearsed on the laptop against `docker compose`'s `mariadb:10.5` before touching
FROG, using the same commands and the same `0.0.0.0:20541` bind. Only the connection
coordinates differ; `DJANGO_DEBUG=0` was exported over `.env`'s dev default so the run matched
production.

| Check | Result |
| --- | --- |
| `uv sync --frozen` | 6 packages, no lock drift — `--frozen` would have failed on a stale `uv.lock` |
| `manage.py migrate` | no-op (already applied in Phase A) — confirms idempotence |
| `collectstatic --noinput` | 127 unmodified, 354 post-processed |
| `createsuperuser` | interactive, row confirmed in MariaDB |
| `uv run --with pip-audit pip-audit` | **No known vulnerabilities found** — refreshes the stale Django 6.1.1 result in the risk table |
| gunicorn `--bind 0.0.0.0:20541 --workers 1 --threads 4` | boots clean, gthread worker |
| `curl /healthz` | `200 {"status": "ok"}` with `X-Frame-Options: DENY`, `nosniff`, `no-store` |
| `/admin/login/` + hashed CSS | `200`; `/static/admin/css/base.96c479cedf7a.css` → `200 text/css` |

**Step 20 cannot be rehearsed locally, and now we know exactly why.** With `DEBUG=0` the login
page sets `csrftoken=...; SameSite=Lax; Secure`. A browser will not return a `Secure` cookie
over plain HTTP, so an admin login POST against `http://127.0.0.1:20541` fails at CSRF *by
design*. On FROG the same plaintext gunicorn works because the browser's leg is HTTPS to the
shared proxy. So a local CSRF failure here proves nothing, and a local success would have meant
the secure-cookie settings were not applied.

Steps 14–15 have no local counterpart at all — OpenRC and Alpine's `supervise-daemon` do not
exist on the dev machine.

### Phase C — bring it up *(depends on Phase B)*

12. As `app`, in `/opt/money-allocation/src`, with the env file sourced. **`UV_FIND_LINKS` does
    not work here — see the correction below.** The working sequence is:

    ```sh
    uv sync --frozen --python-preference only-system --no-install-package mysqlclient
    uv pip install --no-deps /opt/wheels/mysqlclient-2.3.0-cp312-cp312-linux_x86_64.whl
    .venv/bin/python manage.py migrate
    .venv/bin/python manage.py collectstatic --noinput
    .venv/bin/python manage.py createsuperuser
    ```

    **Why `UV_FIND_LINKS=/opt/wheels uv sync --frozen` fails** (found 2026-09-28, the original
    text of this step was wrong): `uv.lock` records, for `mysqlclient` 2.3.0, an sdist plus
    **Windows-only** wheels — PyPI publishes no Linux wheel. A `--frozen` sync installs exactly
    what the lock names and verifies its hashes, so on Linux there is precisely one admissible
    artifact: the sdist. `--find-links` cannot substitute a local wheel that the lock does not
    mention, so uv dutifully tried to compile on a box with no compiler and died with
    `Exception: Can not find valid pkg-config name`. The flag was never going to help; the
    conflict is with the lock, not with discovery. Hence: exclude that one package from the
    locked sync, then install the wheel into the same venv afterwards. **Order matters** — a
    later `uv sync` would treat the hand-installed package as extraneous.

    **Never use `uv run` on this box.** It re-syncs before executing, which re-triggers exactly
    the build above. Invoke `.venv/bin/python` / `.venv/bin/gunicorn` directly — which is what
    the OpenRC service does anyway.

    `--python-preference only-system` is still required: the wheel is tagged `cp312` and built
    against the system interpreter, so a uv-managed 3.13 would reject it.
13. Run gunicorn in the **foreground first** to shake out binding/config errors with visible
    output: `gunicorn money_allocation.wsgi:application --bind 0.0.0.0:<ASSIGNED_PORT>
    --workers 1 --threads 4`. One worker is a hard constraint of 256MB with no swap; threads
    give concurrency without a second process. Bind `0.0.0.0`, not `127.0.0.1`, so the shared
    proxy can reach it.
14. OpenRC service `/etc/init.d/money-allocation` (Alpine has no systemd/journald) using
    `supervise-daemon` — not `command_background` — so an OOM-killed worker auto-restarts.
    `command_user="app:app"`, env file sourced, `output_log`/`error_log` to
    `/var/log/money-allocation/`. Then `rc-update add money-allocation default`.
15. Logrotate config for `/var/log/money-allocation/*.log` — the 3GB disk is shared with the OS,
    pip caches, and code; unrotated logs are a slow-motion outage.

### Phase D — verify and record *(depends on Phase C)*

16. Service control: `rc-service money-allocation start|restart|stop`, `rc-status`.
17. On-server: `curl -i http://127.0.0.1:<PORT>/healthz` → 200 `{"status":"ok"}`.
18. From the laptop: `curl -i https://frogNN-PORT.wykr.es/healthz` → 200 over HTTPS via the
    shared proxy.
19. **Proxy header check.** Only set `SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO",
    "https")` if the proxy genuinely sets it *and* strips any client-supplied value — otherwise
    a client can forge `X-Forwarded-Proto: https` and make Django treat a plaintext request as
    secure. If unverified, leave it unset; CSRF still works via `CSRF_TRUSTED_ORIGINS` Origin
    matching.

    **The app has two front doors, which raises the stakes here.** Per the MOTD,
    `frog03.mikr.us:20541` is publicly reachable plain TCP, and the `wykr.es` proxy forwards to
    that same port — so Django is exposed over plaintext *and* HTTPS simultaneously. Verify this
    with a direct `curl -i http://frog03.mikr.us:20541/healthz` from the laptop at step 18. If it
    answers, then setting `SECURE_PROXY_SSL_HEADER` while that port stays open is a real
    vulnerability, not a theoretical one: anyone can hit the raw port with a forged
    `X-Forwarded-Proto: https` and have Django treat the connection as secure. Leaving it unset
    is the safe default, and `Secure` cookies are what currently stop a session leaking through
    the plaintext door.

    Note *why* login works today with the header unset: `is_secure()` is false, so Django builds
    `good_origin = http://frog03-20541.wykr.es`, which does **not** match the browser's
    `Origin: https://frog03-20541.wykr.es`. It passes only because `CSRF_TRUSTED_ORIGINS` lists
    the https form. That entry is load-bearing — removing it breaks admin login, and no local
    check would reveal it.

### Step 19 — DECIDED 2026-09-28: `SECURE_PROXY_SSL_HEADER` stays **unset**

Measured from the laptop against the live server, not inferred:

| Probe | Result |
| --- | --- |
| `https://frog03-20541.wykr.es/healthz` | `HTTP/2 200`, `server: cloudflare`, `cf-ray: ...-WAW` — the proxy is **Cloudflare**, not a bare mikr.us nginx |
| `http://frog03.mikr.us:20541/healthz` | `400 Bad Request` from **gunicorn directly** — the plaintext port is publicly reachable and bypasses Cloudflare entirely |
| same, with `Host: frog03-20541.wykr.es` | **`200 OK`** — `ALLOWED_HOSTS` was the only thing rejecting it, and it is one header away from being defeated |
| same, plus forged `X-Forwarded-Proto: https` | `200` — a client can inject the header at will |

So the theoretical concern is concrete here: `ALLOWED_HOSTS` is a routing guard, **not** a
security boundary, and the raw port accepts arbitrary forged proxy headers. Setting
`SECURE_PROXY_SSL_HEADER` would let any attacker make Django believe a plaintext request is
secure. **Decision: leave it unset.** Consequently `SECURE_SSL_REDIRECT` also stays off
(`security.W008` remains consciously accepted), since with `is_secure()` permanently false it
would loop.

Residual risk, accepted for MVP: someone who deliberately spoofs the Host header can use the app
over cleartext and would submit credentials unencrypted. They cannot steal an *existing* session
— `SESSION_COOKIE_SECURE`/`CSRF_COOKIE_SECURE` mean a browser never sends those cookies over
plain HTTP — and the natural URL (`http://frog03.mikr.us:20541`) returns 400 rather than a
working login form. Proper fixes (restricting the port to Cloudflare's ranges, or origin
authentication via a Cloudflare Tunnel) are Phase 2 items; note Cloudflare's IP ranges change,
so a static firewall rule is its own maintenance burden.
20. **Admin login over HTTPS** at `/admin/` — the real integration test. CSS loading proves
    WhiteNoise + collectstatic; the login POST succeeding proves CSRF and secure cookies behind
    a TLS-terminating proxy. This is the single most likely failure of the whole deploy.
21. Confirm the superuser row exists in the shared MariaDB DB (PHPMyAdmin at `frogNN.mikr.us/pma/`
    or CLI) — proves data lives off the reinstall-wipeable local disk.
22. Reboot the VPS, then re-run steps 17–18 to prove `rc-update` autostart works.
23. Record `free -h` and `df -h` right after a restart — the reference point for judging whether
    a later dependency is affordable.
24. `manage.py check --deploy` on the server with prod env; review every warning and record any
    consciously accepted.
25. Update this file with the deploy record: exact commands run, the frogNN/port/subdomain
    values, the DB engine verified in step 7, the `SECURE_PROXY_SSL_HEADER` decision from step
    19, the resource baseline from step 23, and anything that deviated from this plan. Phase 2's
    GitHub Actions `deploy.yml` will copy its commands verbatim from that record.

### Phase C/D deploy record (2026-09-28) — **LIVE**

Deployed from commit `17a221e`. `https://frog03-20541.wykr.es/healthz` answers `200
{"status":"ok"}` over HTTP/2, and the admin logs in over HTTPS.

| Step | Outcome |
| --- | --- |
| 12 | `uv sync` **failed as planned-for-but-mis-mitigated** — see the corrected step 12. Two-command sequence succeeded; `MySQLdb.version_info == (2, 3, 0, 'final', 0)` on musl |
| 12 | `migrate` applied all 18 migrations to FROG's shared MariaDB; `collectstatic` 127 files / 381 post-processed (identical to local) |
| 12 | superuser `macwoj` created, confirmed `is_staff`/`is_superuser`/`is_active` |
| 13 | foreground gunicorn bound `0.0.0.0:20541`, gthread worker, no errors |
| 14 | OpenRC service live; `rc-update add ... default` |
| 15 | logrotate config validated with `logrotate -d` |
| 16–17 | `rc-service start/status` ok; `curl http://127.0.0.1:20541/healthz` → `200` |
| 18 | `https://frog03-20541.wykr.es/healthz` → `HTTP/2 200`, `server: cloudflare` |
| 19 | **`SECURE_PROXY_SSL_HEADER` stays unset** — decided on evidence, see above |
| 20 | admin login over HTTPS **succeeded**, page styled, no server-side errors |
| 21 | superuser row present in the shared DB (verified via Django ORM against `192.168.1.1`) |
| 22 | `reboot` → back in ~30 s (LXC), `up 0 min`, gunicorn at PIDs 289/331 started by OpenRC as `app` |
| 23 | **Baseline: 165 MB RAM available** (90 MB used of 256, no swap); **386 MB disk of 2.9 GB** |
| 24 | `check --deploy` → exactly the two accepted warnings, W004 and W008 |

Supervision was tested rather than assumed: `kill -9` on the gunicorn master produced a new
master within the 5 s respawn delay and `/healthz` returned `200` again. That is the behaviour
the 256 MB/no-swap constraint depends on.

Three deviations from the plan as written:

1. **`UV_FIND_LINKS` does not work** — root cause and fix in step 12 above. The lock, not
   discovery, is what forces the sdist.
2. **`supervise-daemon` has no `--env-file`.** Alpine's OpenRC build accepts only `-e/--env` for
   one variable at a time, so the init script sources `/etc/money-allocation.env` at top level
   with `set -a`. Root can read the `0640 root:app` file, and the values must reach gunicorn's
   environment regardless — that is how Django reads them — so nothing is weakened.
3. **`--access-logfile -` / `--error-logfile -` added** to `command_args`. Without them gunicorn
   writes no access log at all, which is why the step-20 admin login produced no request lines.
   Routing both to stdout/stderr lets OpenRC's `output_log`/`error_log` capture them.

The `/` route 404s (only `admin/` and `healthz` are mounted), so the admin's "VIEW SITE" link
leads nowhere — expected. Worth noting the 404 is the plain page, not Django's pattern-listing
debug 404, which is independent confirmation that `DEBUG=0` is in effect.

### Follow-ups — CSRF / secure-cookie coverage *(blocked on step 19)*

The Phase C dry-run established that admin login cannot be exercised locally: with `DEBUG=0` the
csrftoken cookie is `Secure`, and browsers do not return `Secure` cookies over plain HTTP. That
limitation is narrower than it first appears — almost all of it is closable in CI, because
Django's test client ignores the `Secure` attribute entirely and `request.is_secure()` can be
forced. Only the proxy's own behaviour is genuinely production-only.

These are deliberately **deferred until step 19 is decided**, because `SECURE_PROXY_SSL_HEADER`
determines whether `is_secure()` is true in production — which is exactly what they assert.
Writing them first means guessing the answer and rewriting them. Land them with the first
feature app, alongside the mypy/ruff setup `tech-stack.md` already owes.

1. **A base `TestCase` that reproduces the production request path in-process** — `client =
   Client(enforce_csrf_checks=True)` and requests issued `secure=True`. This is the highest-value
   item and it is not really about HTTPS: Django's test client defaults to
   `enforce_csrf_checks=False`, so `CsrfViewMiddleware` never rejects. A suite full of green POST
   tests is otherwise perfectly compatible with CSRF being broken in production. `secure=True`
   additionally exercises the branch that only runs for secure requests (Referer checking).
   Include a negative test — the same POST *without* a token must return 403 — since that is what
   proves the enforcement is actually on.
2. **Assert cookie flags on a real login response** — `sessionid` and `csrftoken` carry `Secure`,
   `HttpOnly` where applicable, and `SameSite`. Converts "we set it in settings" into "it is true
   of the response".
3. **A post-deploy smoke script** performing a real login against
   `https://frog03-20541.wykr.es` and asserting `302` plus a session cookie. Step 20 is the most
   likely failure of any deploy, so it belongs in a repeatable command rather than a manual
   click — and it is the natural seed for Phase 2's `deploy.yml`.

Considered and **not** adopted: a local TLS-terminating proxy (e.g. Caddy behind a
docker-compose profile) forwarding plain HTTP with `X-Forwarded-Proto`, mirroring wykr.es. It is
the only option that makes local *structurally* identical rather than simulated, which is
consistent with the one-engine-everywhere discipline — but items 1–3 cover the realistic failure
modes, and it adds a moving part that itself has to be kept in sync with a proxy we do not
control. Revisit if a CSRF/TLS defect ever reaches production despite 1–3.

## Verification

1. `curl -i https://frogNN-PORT.wykr.es/healthz` → `200 {"status":"ok"}` from the laptop.
2. Log into `/admin/` over HTTPS — styled page, successful POST, session persists.
3. Superuser row visible via PHPMyAdmin at `frogNN.mikr.us/pma/`.
4. `reboot`, then repeat checks 1–2 without touching the server.
5. `manage.py check --deploy` clean, or every warning consciously accepted in the record.
6. `free -h` / `df -h` baseline captured.

## Relevant files

- `money_allocation/settings.py` — env-driven `SECRET_KEY`/`DEBUG`/`ALLOWED_HOSTS`/CSRF/
  `DATABASES`/`STATIC_ROOT` + WhiteNoise.
- `money_allocation/views.py` (new) — `healthz` with a real DB round-trip.
- `money_allocation/urls.py` — add the `healthz` route.
- `pyproject.toml` / `uv.lock` — gunicorn, whitenoise, mysqlclient, and the Django pin from the
  blocker decision.
- `.gitignore` — `staticfiles/`, `.env`.
- Server-side, not in the repo: `/etc/money-allocation.env`, `/etc/init.d/money-allocation`,
  `/etc/logrotate.d/money-allocation`, `/opt/wheels/` (prebuilt mysqlclient wheel).

## Decisions

- **MariaDB over SQLite** — drift from `context/foundation/tech-stack.md`, matching the stronger
  recommendation in `context/foundation/infrastructure.md`. Flagged here, not rewritten there.
  Note the shared DB is MariaDB 10.5, which forces the Django-version decision in the blocker
  section above.
- **mysqlclient over PyMySQL** — *reversed on 2026-09-25 after testing on the live VPS.* The
  original argument against it was that a compiled driver adds a failure class (toolchain,
  musl linkage, `pkg-config` discovery) and pins ~309 MiB of build tooling to a 3 GB disk
  forever. Both concerns measured out smaller than expected: the build takes 8.3 s and
  `pkg-config` resolves `libmariadb` with no hand-holding, and the toolchain does **not** have
  to stay — the wheel is built once into `/opt/wheels/` and `apk del` reclaims every byte.
  Verified end-to-end: install from that wheel on a box with no compiler, then a full DDL /
  `executemany` / commit / rollback round-trip against the production DB.
  What this buys: the driver Django actually tests against, C-speed parsing, and no
  `install_as_MySQLdb()` monkey-patch executing at import time in a money-handling app.
  Accepted cost: the wheel is tagged `cp312-linux_x86_64` and is only valid for this box's
  system interpreter — a Python or `mariadb-connector-c` upgrade means a rebuild (recipe in
  step 8a). Local dev now needs MySQL/MariaDB headers to `uv sync`, which is a real papercut
  for a new contributor.
  **Reversal trigger:** none outstanding — the test that would have triggered it has passed.
- **Health endpoint in the project package** — knowing exception to the AGENTS.md app-boundary
  rule; ledger domain code still belongs in a future app.
- **Dedicated `app` user + read-only deploy key** — least privilege on a box where the platform
  hands you root by default.

## Out of scope

- GitHub Actions `deploy.yml` and the `workflow_dispatch` rollback path (Phase 2).
- The ledger app, models, business logic, tests, mypy/ruff config.
- Custom domain + certbot — stays on the shared `wykr.es` subdomain for auto-HTTPS.
- Docker image, multi-region, HA.
- Editing `tech-stack.md`'s SQLite assumption.

## Open risks carried into execution

| Risk | Caught at | Mitigation |
| --- | --- | --- |
| ~~Django 6.1 rejects MariaDB 10.5~~ | Driver verification, 2026-09-25 | **Resolved** — pinned `django>=5.2,<6.0`. Residual: lifting the cap needs MariaDB >= 10.11 first |
| Wheel goes stale after a Python or `mariadb-connector-c` upgrade | `uv sync` fails on a future deploy | Rebuild recipe in step 8a; also means never let the venv use a uv-managed Python |
| Someone runs `uv sync` on the VPS without excluding `mysqlclient` | uv tries to compile it on a compiler-less box and fails | **Root cause corrected 2026-09-28** — `UV_FIND_LINKS` was never a valid mitigation, because the lock names only an sdist + Windows wheels for Linux. Use the two-command sequence in step 12, in that order, and never `uv run` |
| ~~MariaDB under a "MySQL" label~~ | Confirmed — it *is* MariaDB 10.5.29 | `mariadb:10.5` pinned in `docker-compose.yml` and CI |
| ~~MyISAM default engine~~ | Confirmed InnoDB, probe table verified | — |
| A `mariadb:10.5` tag bump (or drift to `mysql:8`) silently re-opens the engine gap | Code review | Both files carry an inline warning; treat the tag as a production constant |
| CI asserts MariaDB before running tests, so it is **red until settings.py reads env** (Phase A step 3) | First push | Intentional — a green CI on SQLite would be worse than a red one |
| `pip-audit` result in the bootstrap record is stale (ran against Django 6.1.1) | Dependency change, 2026-09-25 | **Resolved 2026-09-28** — re-run against the 5.2.17 lock: no known vulnerabilities |
| A config path resolves the **test** database name onto `db_f3541` | Grants read 2026-09-25 | The account holds `DROP` on `db_f3541.*`, which in MariaDB permits `DROP DATABASE db_f3541` — and the test runner drops without confirmation under `--noinput`. Mitigated structurally by the guarded `TEST_RUNNER` in step 4a, which refuses any non-local DB host |
| OOM under 256MB / no swap | Steps 13, 23 | 1 worker + `supervise-daemon` + recorded baseline (222 MB free at idle) |
| FROG deletes servers after 3 months idle | — | **Email reminder is sent first** (confirmed 2026-09-25), so this only bites if that mail is missed. Keep the account address monitored; a monthly scheduled GHA curl is the belt-and-braces option and is a Phase 2 item |

## Further considerations

1. `tech-stack.md` still says SQLite, and still implies an unconstrained Django. Option A: leave
   it, note the drift here (recommended for now). Option B: update the contract once MariaDB is
   proven in production — at which point it should also record the `<6.0` Django cap, since that
   is now a stack-level constraint rather than a deployment detail.
2. FROG's 3-month inactivity deletion is preceded by an email reminder, so the calendar-reminder
   option is redundant. Option A: rely on the email (fine for Phase 1). Option B: a monthly
   scheduled GHA curl, which removes the dependency on noticing mail — naturally belongs with
   Phase 2.
3. Should `/healthz` be rate-limited? Recommendation: keep it minimal and unauthenticated for
   now; it exposes nothing beyond liveness.
