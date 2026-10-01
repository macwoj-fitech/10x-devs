---
change_id: deployment
title: Local ↔ FROG Mismatch Inspection
created_at: 2026-09-25
status: verified
related:
  - context/changes/deployment/deployment-plan.md
  - context/foundation/infrastructure.md
---

# Local ↔ FROG Mismatch Inspection

Record of the hands-on comparison between the local development stack and the Mikr.us FROG
production stack, run before any application code exists. The governing rule is in the deploy
plan: **one engine everywhere, no SQLite**. This file is the evidence that the rule actually
holds, plus the short list of things that legitimately differ between the two environments.

Everything below was measured, not inferred from documentation.

## Method

The same probe script was run twice — once from the VPS as root against FROG's shared database,
once from the project venv against `docker compose`'s container. It queried the server variables
that affect SQL semantics, then exercised a full round-trip: `CREATE TABLE ... ENGINE=InnoDB`,
`executemany` insert, `rollback`, re-insert, `commit`, read back, `DROP TABLE`.

## Results — what matches

| Layer | Local | FROG (production) | Verdict |
| --- | --- | --- | --- |
| Server version | `10.5.29-MariaDB-ubu2004` | `10.5.29-MariaDB-0+deb11u1` | Same upstream 10.5.29 |
| `@@default_storage_engine` | `InnoDB` | `InnoDB` | Match |
| `@@character_set_server` | `utf8mb4` | `utf8mb4` | Match |
| `@@tx_isolation` | `REPEATABLE-READ` | `REPEATABLE-READ` | Match |
| `@@max_allowed_packet` | `16777216` | `16777216` | Match |
| `@@sql_mode` | `STRICT_TRANS_TABLES,ERROR_FOR_DIVISION_BY_ZERO,NO_AUTO_CREATE_USER,NO_ENGINE_SUBSTITUTION` | identical | Match |
| Driver | `mysqlclient` 2.3.0 | `mysqlclient` 2.3.0 | Match |
| Django | 5.2.17 | 5.2.17 (from `uv.lock`) | Match |
| Round-trip (DDL / `executemany` / commit / rollback / utf8mb4 / max `BIGINT`) | pass | pass | Match |

Django's own version gate was exercised rather than assumed:
`connection.check_database_version_supported()` **passes**, with
`get_database_version() == (10, 5, 29)` against `minimum_database_version == (10, 5)`.

Note the `command:` flags in `docker-compose.yml` are load-bearing. The stock `mariadb:10.5`
image does **not** default to FROG's `sql_mode`, isolation level or packet size — four of the
six rows above only match because those flags force them.

## Results — residual differences (accepted)

| Difference | Local | FROG | Why it is acceptable |
| --- | --- | --- | --- |
| Distro build of the server | Ubuntu 20.04 build | Debian 11 build | Same upstream 10.5.29 source; build string has no effect on SQL semantics |
| Client connector | `libmariadb` 3.3.17 (Ubuntu `libmariadb-dev`) | `libmariadb` 3.4.6 (Alpine `mariadb-connector-c`) | Same connector family, protocol-stable across minors. Closest apt can get on Ubuntu 24.04 |
| libc / wheel | glibc, locally compiled | musl, prebuilt `cp312` wheel from `/opt/wheels/` | Both are `mysqlclient` 2.3.0 built from the same sdist; differences are link-time only |
| Database isolation | Private container, disposable volume | **Shared** server at `192.168.1.1`, other tenants, 200 MB informal quota | See "Shared-database constraints" below — this is the one difference with real behavioural consequences |

If a defect ever reproduces in exactly one environment, the connector minor is the first thing
to suspect (auth plugins and TLS negotiation are where 3.3 and 3.4 differ most).

## What to switch between local and VPS

**Nothing in the code, the driver, the SQL, or the Django settings module.** The only thing that
changes is the connection coordinates, and they arrive purely through environment variables.

| Env var | Local (`docker-compose.yml`) | VPS (`/etc/money-allocation.env`) |
| --- | --- | --- |
| `DJANGO_DB_HOST` | `127.0.0.1` | `192.168.1.1` (`Serwer:` in `/root/mysql.txt`) |
| `DJANGO_DB_PORT` | `3306` | `3306` — **not stated in `/root/mysql.txt`**, see below |
| `DJANGO_DB_NAME` | `db_f3541` | `db_f3541` (`dbname:`) |
| `DJANGO_DB_USER` | `f3541` | `f3541` (`dbuser:`) |
| `DJANGO_DB_PASSWORD` | `localdevpass` (throwaway) | `dbpass:` — the only secret; never committed |

The local names were deliberately chosen to mirror production, so **only the host and the
password actually change** between environments.

`/root/mysql.txt` contains no port and no capacity beyond an informal quota:

```
Serwer: 192.168.1.1
dbuser: f3541
dbpass: <masked>
dbname: db_f3541

Pojemność: 200MB
```

Port `3306` is not an assumption: the inspection probe parsed `Serwer:`, found no `host:port`
form, defaulted to 3306, and connected successfully. That is the working value.

Note `192.168.1.1` is **not** the VPS's own internal address (the MOTD reports the container as
`192.168.5.141`), so the shared database is a separate host on mikr.us's internal network. Two
consequences follow from that one fact:

- **It survives a server reinstall** — not as a backup feature, but because a reinstall rebuilds
  the LXC container from a base image and destroys only *that* filesystem. A `db.sqlite3` file,
  or a locally-installed MariaDB's `/var/lib/mysql`, would both be on the wiped disk. Data on
  another machine is simply out of reach of the wipe. (Reprovisioning does write a fresh
  `/root/mysql.txt` and reset the DB user's password — the credentials rotate, the rows do not.)
- **Every query is a network hop** — VPS → DB host across an internal bridge, versus loopback
  locally. Latency was not measured, but structurally it is orders of magnitude above loopback
  and exposed to packet loss, firewall state and other tenants' load on that DB host. This is
  what makes `CONN_MAX_AGE` a real decision on the VPS and a non-issue locally; see Open items.

### Traps

1. **Never use `localhost` as the host — always an IP.** For MySQL/MariaDB clients `localhost`
   is not a synonym for `127.0.0.1`: it means "connect over a Unix socket", and `127.0.0.1`
   means TCP. Locally the server is in a container with no shared socket, and on the VPS it is a
   different machine entirely — so `localhost` (and an empty Django `HOST`, which means the
   same) fails in both environments, with an error that blames the socket path rather than the
   config.
2. **The FROG database is remote, the local one is loopback.** Every query on the VPS crosses
   the network. That makes connection setup cost real and makes transient connection errors
   possible in a way loopback never shows — see the `CONN_MAX_AGE` open item below.
3. **Only `dbpass` is sensitive.** The host, user and database name above are internal,
   non-secret coordinates and are recorded here deliberately so the env file can be written
   without re-reading the server. The password was masked throughout this inspection and must
   go straight into `/etc/money-allocation.env` (`root:app`, mode `0640`), never into git.
4. **The FROG password rotates on every server reinstall**, while the data survives. After any
   reinstall, re-read `/root/mysql.txt` and update the env file, or the app will fail to
   authenticate against a database that is otherwise perfectly intact.

### Shared-database constraints (VPS only)

FROG's database is shared infrastructure, and that changes what the app may do. Grants were
read on 2026-09-25 (`SHOW GRANTS FOR CURRENT_USER()` as `f3541@%`, password hash redacted):

```
GRANT USAGE ON *.* TO `f3541`@`%`
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, DROP, REFERENCES, INDEX, ALTER,
      CREATE TEMPORARY TABLES, LOCK TABLES ON `db_f3541`.* TO `f3541`@`%`
```

`USAGE ON *.*` means *no* global privileges. `SHOW DATABASES` returns only `db_f3541` and
`information_schema` — other tenants' databases are not even visible.

- **`manage.py test` cannot run against FROG, and that is now a fact rather than a caution.**
  The account has no `CREATE DATABASE`, so Django's attempt to create `test_db_f3541` fails with
  an access error. It follows that the earlier concern about test databases consuming shared
  disk outside the 200 MB quota is **void** — the operation never succeeds. The blast radius on
  other tenants is provably zero: no global grants, no visibility, no reachable objects.
- **The real hazard is your own data, and it is live.** The account *does* hold `DROP` on
  `db_f3541.*`, and in MariaDB a database-level `DROP` grant permits `DROP DATABASE db_f3541`
  itself — not just tables. Django's test runner drops databases without confirmation under
  `--noinput`. So a `TEST["NAME"]` (or any config path) that resolves onto `db_f3541` destroys
  the production ledger, silently and successfully. Keep FROG credentials out of any shell that
  runs `test`; that is self-protection, not courtesy.
- Server variables cannot be tuned — no `SUPER`, so `sql_mode` and friends are whatever the host
  sets. Matching them locally (rather than changing them remotely) is the only available
  direction, which is what `docker-compose.yml` does.
- Capacity is an informal ~200 MB (`Pojemność: 200MB`) with no documented overage behaviour.
- Privileges are otherwise a sane least-privilege set for Django's ORM: no `SUPER`, `PROCESS`,
  `RELOAD`, `FILE`, `TRIGGER`, `EVENT` or `CREATE ROUTINE`. Nothing Django needs for normal
  model work is missing.

### So how is the deploy verified, if not by tests?

The two activities are separate and use different tools. Conflating them is what makes the
question feel like a gap.

**Code correctness is gated *before* deploy, by CI** — the full suite against `mariadb:10.5`,
the same engine and minor version FROG runs. That is precisely what the parity work buys: a
green CI is meaningful evidence about production behaviour, which a SQLite-based CI could never
provide. Nothing about correctness is deferred to the server.

**The deploy then verifies only *wiring*** — config, connectivity, static files, TLS, service
supervision — and none of that needs a scratch database:

| Check | Command | Effect on the production DB |
| --- | --- | --- |
| Settings sane | `manage.py check --deploy` | none — does not connect |
| Driver, DDL, transactions | `manage.py migrate` | forward-only writes |
| Migration state matches code | `manage.py showmigrations` | read-only |
| Live connectivity | `curl /healthz` | `SELECT 1` |
| CSRF, cookies, static, TLS | admin login over HTTPS | normal app writes |
| Data lives off the wipeable disk | inspect the row in PHPMyAdmin | read-only |
| Survives restart | `reboot`, repeat the curl | none |

That is Phase D of the deploy plan; the framing above is what it is *for*.

**`migrate` is the driver smoke test on the VPS.** It drives `CREATE TABLE`, `ALTER`, index
creation, introspection and transaction handling through `mysqlclient` against the real server.
If the musl wheel, the connector minor, or MariaDB 10.5 itself had a problem, that is where it
surfaces — which is why it runs before anything else touches the box. The suite never runs on
the VPS and does not need to.

### Which databases the tests actually use

Exactly two, both ephemeral MariaDB 10.5 containers — and in neither case is it `db_f3541`.
Django's runner creates **`test_db_f3541`** (plus `test_db_f3541_N` under `--parallel`), uses
it, and drops it.

| Environment | Container | Database the tests touch |
| --- | --- | --- |
| Local | `docker compose` (`mariadb:10.5`) | `test_db_f3541`, created and dropped per run |
| CI | GitHub Actions service container (`mariadb:10.5`) | same |
| FROG | — | **never** |

This required a fix found on 2026-09-25. The `mariadb` image grants the app user
`ALL PRIVILEGES` on `db_f3541.*` and nothing else, so `CREATE DATABASE test_db_f3541` failed
with `ERROR 1044 (42000): Access denied` — the suite would not have run locally *or* in CI on
its first invocation. The same check surfaced a second, opposite problem: `ALL PRIVILEGES`
includes `TRIGGER`, `EVENT`, `CREATE ROUTINE`, `EXECUTE` and `CREATE VIEW`, none of which FROG
grants, so local was **more permissive than production** — code using any of them would have
passed locally and failed on deploy.

`init.sql` fixes both, and is mounted by `docker-compose.yml` and piped into the CI service
container (service containers start before checkout, so they cannot mount it — piping the same
file keeps one source of truth). It revokes the blanket grant, re-grants FROG's exact
11-privilege list on `db_f3541.*`, and extends that same list over the `` `test\_%` `` namespace
so the runner can create and drop its scratch databases. Verified: grants now read identically
to production, and `CREATE`/`DROP` of both `test_db_f3541` and `test_db_f3541_1` succeed as the
app user.

## Things that must never differ

These are the pins the whole inspection rests on. Changing any one re-opens the gap:

- `mariadb:10.5` in `docker-compose.yml` **and** `.github/workflows/tests.yml`. Not `mysql:8`
  (different variable names — `@@transaction_isolation` does not exist on MariaDB 10.5), not
  `mariadb:11`.
- `django>=5.2,<6.0` in `pyproject.toml`. Django 6.x refuses MariaDB < 10.11 at connect time.
- `mysqlclient` as a **base** dependency — an optional extra invites a `uv sync` that silently
  produces a driverless environment.
- No SQLite branch in `DATABASES`; a missing `DJANGO_DB_NAME` must raise `ImproperlyConfigured`.
- CI asserts `connection.mysql_is_mariadb` before running tests, so a fallback fails the build
  instead of producing a green run that tested nothing relevant.
- `init.sql` must stay applied in **both** local and CI, and its privilege list must keep
  matching the production grants quoted above. If FROG's grants ever change, this file is what
  re-establishes parity.

## Open items

### `@@wait_timeout` — measured 2026-09-25, resolved

Measured on FROG: `@@global.wait_timeout = 28800` (8 h), `@@global.interactive_timeout = 28800`,
`@@global.max_connections = 151`, no per-account connection cap
(`@@session.max_user_connections = 0`).

8 hours is MariaDB's stock default — the host has **not** tightened it, which is the favourable
outcome. Persistent connections are therefore safe with a wide margin.

**Why this mattered.** Locally, `127.0.0.1` never leaves the loopback interface. On the VPS
every query crosses mikr.us's internal network from `192.168.5.141` to `192.168.1.1`. With
Django's default `CONN_MAX_AGE = 0`, a connection is opened at the start of each request and
closed at the end — a TCP three-way handshake *plus* the MySQL protocol handshake (greeting →
auth → OK), paid per request. Invisible on loopback, not invisible over a network hop.

**The trap that made it worth measuring rather than assuming.** MariaDB closes idle connections
after `wait_timeout`; if `CONN_MAX_AGE` exceeds it, Django hands a request a connection the
server already dropped and the query fails with `(2006, 'MySQL server has gone away')` — and
low-traffic apps hit this *more* often, not less, because long idle gaps are the trigger. Note
also that `SELECT @@wait_timeout` from the `mysql` CLI would have given the wrong answer: the
CLI sets `CLIENT_INTERACTIVE`, so its session value is seeded from `interactive_timeout`.
Django/mysqlclient does not set that flag. The globals were queried from Python for this reason.
(Here both are 28800, so the distinction happened not to bite — but it would have gone unnoticed
if the host had tuned them differently.)

**Settings to use**: `CONN_MAX_AGE = 600` (10 min — two orders of magnitude inside the 8 h
timeout) plus `CONN_HEALTH_CHECKS = True` (Django 4.1+, available in 5.2) as a backstop, which
pings a persistent connection on first use each request and reconnects transparently rather than
raising 2006.

**Connection budget**: `max_connections = 151` is shared across all tenants on that server, so
it is not a large pool. gunicorn at 1 worker × 4 threads caps this app at 4 persistent
connections (Django caches per thread), which is negligible — but it is a reason to keep worker
and thread counts deliberate rather than generous, and not to set `CONN_MAX_AGE = None`.

### Connector minor differs

3.3.17 locally vs 3.4.6 on FROG — accepted, recorded here so it is the first hypothesis if an
environment-specific bug appears.

### `wykr.es` subdomain — resolved 2026-09-28

**`frog03-20541.wykr.es`** (pattern: `<serwer>-<port>.wykr.es`, mapping to the first assigned
port, 20541). Not discoverable from the server — it came from the mikr.us panel/wiki, so a
server reinstall does not change it but a server *move* would. TLS is terminated by the shared
proxy, so the app itself serves plain HTTP.

### `post_migrate` receiver masking — found 2026-10-01, resolved

Not a database/driver mismatch like the rest of this file — an **application-layer** one, found
live during `admin-credential-bootstrap`'s FROG rollout, and worth recording here because it
fooled local testing for three phases before it surfaced.

`ledger/apps.py` connected a `post_migrate` receiver as a local closure inside `AppConfig.ready()`
with the default `post_migrate.connect(fn, sender=self)` — i.e. a **weak** reference. Nothing else
holds a strong reference to that closure once `ready()` returns, so it is eligible for garbage
collection before `migrate` ever emits the signal, and `sync_admin_account` silently never runs —
no exception, no log line, `migrate` reports success either way.

**Why it passed locally (Phases 2–4) but failed on FROG (live rename test):** Django's own
`Signal.connect()` calls `django.utils.inspect._get_func_parameters` (an `@lru_cache(maxsize=512)`
helper used to validate the receiver's signature) at connect time. That cache incidentally holds a
**strong** reference to the closure, accidentally keeping a `weak=True` receiver alive — until
unrelated cache churn evicts the entry. Locally, a short-lived `manage.py shell`/`manage.py
migrate`/`manage.py test` process rarely pushes enough distinct functions through that cache to
evict it, so the bug stayed masked. On FROG, by the time the signal was checked the entry was
already gone (confirmed via `post_migrate.receivers`, which showed the closure's weakref as `dead`)
— reproduced locally too, once the same cache was cleared with
`_get_func_parameters.cache_clear()` before `gc.collect()`.

**Lesson for this project specifically**: a signal receiver "working" in local/CI testing is not
reliable evidence it is wired correctly — GC timing (and incidental caches that mask it) can differ
between a short local process and a longer-lived one on FROG. Any `AppConfig.ready()` receiver that
is a local closure must pass `weak=False` explicitly; don't rely on manual local/VPS testing to
catch a dead weak reference, since the masking cache can hide it in exactly the environment you'd
test in first. Fixed in `ledger/apps.py` (commit `a222be8`); regression test in
`ledger/tests/test_admin_identity.py::PostMigrateReceiverSurvivesGcTests` clears the masking cache
before asserting, so it is unaffected by the same masking it just described.

