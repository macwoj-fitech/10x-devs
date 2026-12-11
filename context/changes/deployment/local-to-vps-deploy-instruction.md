---
change_id: deployment
title: Local Development → VPS Deploy Runbook
created_at: 2026-09-28
status: active
related:
  - context/changes/deployment/deployment-plan.md
  - context/changes/deployment/mismatch-inspection.md
---

# Local Development → VPS Deploy Runbook

The working loop: **develop on a feature branch locally → verify everything verifiable locally →
merge to `main` and push → deploy to the VPS.** Pushing to `main` runs the `Deploy` GitHub Actions
workflow automatically; Part 3 is the manual fallback that workflow was built from.

Every command below was executed and verified on 2026-09-28. Commands are not interchangeable
between environments — in particular `uv run` works locally and **must never** be used on the
VPS (see [Part 3](#part-3--deploy-to-the-vps)).

| | Local | VPS |
| --- | --- | --- |
| Config source | `.env`, shell-sourced | `/etc/money-allocation.env`, sourced by the init script |
| Database | `docker compose` MariaDB 10.5 on `127.0.0.1` | FROG shared MariaDB 10.5 on `192.168.1.1` |
| Run command | `uv run python manage.py runserver` | OpenRC service (gunicorn) |
| `DJANGO_DEBUG` | `1` | `0` |
| URL | `http://127.0.0.1:8000/` | `https://frog03-20541.wykr.es/` |

---

## Part 1 — Run the app locally

### First time on a new machine

`mysqlclient` compiles from source and needs the **MariaDB** client headers. Do not install
`default-libmysqlclient-dev` — that is Oracle's `libmysqlclient`, while production links
`libmariadb`:

```sh
sudo apt install libmariadb-dev    # Ubuntu/Debian
brew install mariadb-connector-c   # macOS
```

Then create your local config. `.env` is gitignored and holds your values; `.env.example` is
tracked and documents which variables exist:

```sh
cp .env.example .env
```

### Every session

```sh
set -a; . ./.env; set +a     # in EVERY new shell — Django reads os.environ and nothing else
docker compose up -d         # MariaDB 10.5; do this first, everything needs it
uv sync                      # install/refresh .venv from uv.lock
uv run python manage.py migrate
uv run python manage.py runserver
```

App at http://127.0.0.1:8000/ — admin at http://127.0.0.1:8000/admin/.
`/` is intentionally unrouted and 404s; only `admin/` and `healthz` are mounted.

`migrate` creates (or adopts) the admin account itself, from `DJANGO_ADMIN_USERNAME` /
`DJANGO_ADMIN_PASSWORD` in `.env` — do **not** run `createsuperuser`; it would create a second,
unmanaged account instead of the one the app protects from deletion.

Stop the database with `docker compose down`, or `docker compose down -v` to also wipe the data
volume and start from an empty schema.

### Why `set -a; . ./.env; set +a` every time

`settings.py` reads `os.environ` and nothing else — there is no `python-dotenv`, deliberately.
One config interface means local and production cannot quietly disagree. A shell that has not
sourced `.env` fails loudly with `ImproperlyConfigured`, which is the intended behaviour, not a
papercut to work around.

---

## Part 2 — Verify locally before pushing

Run these on your feature branch. Everything here is a genuine pre-deploy gate; anything that
fails locally will fail on the VPS.

```sh
set -a; . ./.env; set +a

uv run python manage.py check                     # settings sane
uv run python manage.py makemigrations --check --dry-run   # no un-generated model changes
uv run python manage.py migrate                   # migrations actually apply
uv run python manage.py test                      # full suite against MariaDB 10.5
uv run python manage.py collectstatic --noinput   # static pipeline + manifest hashing
```

Then check the app the way production runs it — `DEBUG=0` and gunicorn, not `runserver`:

```sh
DJANGO_DEBUG=0 uv run python manage.py check --deploy
DJANGO_DEBUG=0 uv run gunicorn money_allocation.wsgi:application \
    --bind 127.0.0.1:8001 --workers 1 --threads 4
# in another shell:
curl -i http://127.0.0.1:8001/healthz          # expect 200 {"status": "ok"}
```

`check --deploy` should report **exactly three** warnings locally, all expected:

- `security.W004` — HSTS, not set because `wykr.es` is a shared domain.
- `security.W008` — SSL redirect, not set because `SECURE_PROXY_SSL_HEADER` is deliberately
  unset and it would loop. Both are explained in
  [deployment-plan.md](deployment-plan.md#step-19--decided-2026-09-28-secure_proxy_ssl_header-stays-unset).
- `security.W009` — weak `SECRET_KEY`. **Local only.** `.env.example` is tracked in git, so it
  must not contain a real secret; the placeholder it ships is intentionally weak. The VPS uses a
  freshly generated 86-character `secrets.token_urlsafe(64)` in `/etc/money-allocation.env` and
  therefore shows only W004 and W008.

So: **three locally, two on the VPS.** A fourth (or a third on the server) means you introduced
it — fix it, or record why it is acceptable.

Before a dependency change reaches the server:

```sh
uv lock                                  # then COMMIT uv.lock — the VPS uses --frozen
uv run --with pip-audit pip-audit
```

### What cannot be checked locally

Know these so you do not misread a local result as a green light.

| Cannot be tested locally | Why | Where it is caught |
| --- | --- | --- |
| **Admin login with `DEBUG=0`** | Cookies get the `Secure` flag; browsers never return them over plain HTTP. A local CSRF failure proves nothing | Step 20 by hand on the VPS |
| The `wykr.es`/Cloudflare proxy behaviour | Someone else's infrastructure | Post-deploy curl |
| OpenRC service, `supervise-daemon`, logrotate | Alpine-only | Part 3 |
| musl `mysqlclient` wheel | Local is glibc | `migrate` on the VPS |

Use `DJANGO_DEBUG=1` for day-to-day local admin work — that is what `.env.example` ships, and it
is why local login works at all.

Also note `runserver` cannot test the **database-down** path: it runs `check_migrations()` at
boot and exits. Use gunicorn for that, which is production behaviour anyway.

### Then merge and push

```sh
git checkout main
git merge --ff-only <feature-branch>
git push
```

CI ([.github/workflows/tests.yml](../../../.github/workflows/tests.yml)) runs migrations, the
suite and `check --deploy` against a `mariadb:10.5` service container, and asserts
`connection.mysql_is_mariadb`. **Wait for CI to go green before deploying** — it is the same
engine and minor version FROG runs, so a green CI is real evidence about production.

---

## Part 3 — Deploy to the VPS

> Routine deploys are automated: a push to `main` runs `.github/workflows/deploy.yml`, which
> runs `scripts/vps_deploy.sh` on the server. The manual steps below are the fallback (CI down,
> or debugging the script).

### 0. Connect

```sh
ssh frog@frog03.frogvps.dev -p 10541
sudo su
```

### 1. Pull the new code

```sh
su app -s /bin/sh -c 'cd /opt/money-allocation/src; git pull --ff-only; git log --oneline -1'
```

The checkout is `/opt/money-allocation/src`, **not** `/opt/money-allocation` (that is `app`'s
home and holds the deploy key, which is kept outside the worktree on purpose). The deploy key is
read-only, so the VPS cannot push.

### 2. Sync dependencies — only if `uv.lock` changed

```sh
su app -s /bin/sh -c 'cd /opt/money-allocation/src; uv sync --frozen --python-preference only-system --no-install-package mysqlclient'
su app -s /bin/sh -c 'cd /opt/money-allocation/src; uv pip install --no-deps /opt/wheels/mysqlclient-2.3.0-cp312-cp312-linux_x86_64.whl'
```

**Both commands, in this order, every time.** This is the single most error-prone step:

- `uv.lock` names only an **sdist plus Windows wheels** for `mysqlclient` — PyPI publishes no
  Linux wheel. A `--frozen` sync installs exactly what the lock names, so it would try to
  **compile** on a box with no compiler and fail with `Can not find valid pkg-config name`.
  `UV_FIND_LINKS` does not help: the conflict is with the lock, not with wheel discovery.
- Order matters — `uv sync` prunes packages it does not expect, so the wheel goes in *after*.
- `--python-preference only-system` keeps the `cp312` wheel valid; a uv-managed Python would
  reject it.
- `--frozen` fails on a stale lock. If it complains, you forgot to commit `uv.lock`.

### 3. Migrate and collect static

```sh
su app -s /bin/sh -c 'cd /opt/money-allocation/src; set -a; . /etc/money-allocation.env; set +a; .venv/bin/python manage.py migrate'
su app -s /bin/sh -c 'cd /opt/money-allocation/src; set -a; . /etc/money-allocation.env; set +a; .venv/bin/python manage.py collectstatic --noinput'
```

> **Never use `uv run` on this box.** It re-syncs before executing, which re-triggers the
> `mysqlclient` compile from step 2 and fails. Always call `.venv/bin/python` directly.

These run against the **live** shared database. `migrate` is also the driver smoke test — if the
musl wheel or the connector had a problem, this is where it surfaces.

### 4. Restart the service

```sh
rc-service money-allocation restart
rc-service money-allocation status
```

### 5. Verify

```sh
# on the server
curl -i http://127.0.0.1:20541/healthz
su app -s /bin/sh -c 'cd /opt/money-allocation/src; set -a; . /etc/money-allocation.env; set +a; .venv/bin/python manage.py check --deploy'
tail -20 /var/log/money-allocation/error.log
```

```sh
# from the laptop
curl -i https://frog03-20541.wykr.es/healthz
```

Expect `200 {"status":"ok"}`, `HTTP/2`, `server: cloudflare`, and `check --deploy` reporting
**two** warnings (W004 and W008 — not the local three; see [Part 2](#part-2--verify-locally-before-pushing)).
Then **log into https://frog03-20541.wykr.es/admin/ in a browser** — this is the one check no
automation currently covers and the most likely thing to break. Confirm the page is styled
(proves WhiteNoise + collectstatic) and the POST succeeds (proves CSRF and secure cookies).

---

## One-time CI access setup

Done once by a human over the `ssh` + `sudo su` path from [Part 3](#0-connect); agents never run
it (the `sudo` password is human-only). The result: the CI key can run exactly one root-owned
script, which takes a commit SHA, and nothing else. CI never gets a shell or root.

**1. Install the deploy script, root-owned.** On the server, as root. The script is read from
`origin/main` without touching the checkout, because after the first deploy the checkout is a
detached HEAD and `git pull` fails there:

```sh
su app -s /bin/sh -c 'cd /opt/money-allocation/src; git fetch --quiet origin'
tmp=$(mktemp)
su app -s /bin/sh -c 'cd /opt/money-allocation/src; git show origin/main:scripts/vps_deploy.sh' > "$tmp"
test ! -d /usr/local/sbin/deploy-money-allocation    # install would silently put the file inside a directory
install -o root -g root -m 0755 "$tmp" /usr/local/sbin/deploy-money-allocation
rm -f "$tmp"
ls -l /usr/local/sbin/deploy-money-allocation        # must show one -rwxr-xr-x root root file
command -v flock curl      # both must resolve; busybox ships flock, apk add curl if missing
```

The copy is deliberate: `app` owns the checkout, so running the repo file directly as root would
let `app` alter what root executes.

**2. Generate a CI-only keypair** on the laptop, with no passphrase (CI cannot type one):

```sh
ssh-keygen -t ed25519 -N '' -C github-actions-deploy -f ~/.ssh/money-allocation-ci
```

**3. Restrict the key in `/home/frog/.ssh/authorized_keys`** — one line, public key from
`money-allocation-ci.pub`:

```
restrict,command="sudo -n /usr/local/sbin/deploy-money-allocation \"$SSH_ORIGINAL_COMMAND\"" ssh-ed25519 AAAA... github-actions-deploy
```

`restrict` turns off pty, port/agent/X11 forwarding. Whatever the client asks to run arrives only as
`$SSH_ORIGINAL_COMMAND`, which the script accepts only if it is a 40-character lowercase hex SHA.

**4. Allow `frog` to run that script without a password, and nothing else:**

```sh
echo 'frog ALL=(root) NOPASSWD: /usr/local/sbin/deploy-money-allocation' > /etc/sudoers.d/money-allocation-deploy
chmod 0440 /etc/sudoers.d/money-allocation-deploy
visudo -cf /etc/sudoers.d/money-allocation-deploy
```

**5. Capture the host key** for the `DEPLOY_KNOWN_HOSTS` secret, and compare its fingerprint with
the server's own before trusting it:

```sh
ssh-keyscan -p 10541 -t ed25519 frog03.frogvps.dev        # laptop; paste the output line into the secret
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub      # server; fingerprint must match
```

The known-hosts line is keyed by host name, so when `DEPLOY_HOST` changes (the 2026-12 move from
`frog03.mikr.us` to `frog03.frogvps.dev`) re-capture it with the new name. The host key itself did
not change.

**6. Prove it from the laptop** with the CI key only (`<sha>` = a commit already on `origin/main`):

```sh
ssh -i ~/.ssh/money-allocation-ci -p 10541 frog@frog03.frogvps.dev <sha>     # deploys, exits 0
ssh -i ~/.ssh/money-allocation-ci -p 10541 frog@frog03.frogvps.dev whoami    # refused (exit 2), no shell
ssh -i ~/.ssh/money-allocation-ci -p 10541 frog@frog03.frogvps.dev           # refused (exit 2), no shell
```

Two deploys started at once must run one after the other: the second prints
`deploy: waiting for deploy lock` until the first finishes.

**Changing the deploy steps later** means editing `scripts/vps_deploy.sh` in git **and**
re-running the `install` command from step 1 by hand. A deploy never updates its own script, the
init script or `/etc/money-allocation.env`. See [CD-setup.md](CD-setup.md) for when a re-install
is needed and the exact procedure.

---

## If something breaks

**Check the logs first.** Alpine has no journald; everything is in files:

```sh
tail -50 /var/log/money-allocation/error.log   # tracebacks, gunicorn startup failures
tail -50 /var/log/money-allocation/app.log     # access log
```

**Service will not start.** Run gunicorn in the foreground to see the error directly:

```sh
su app -s /bin/sh -c 'cd /opt/money-allocation/src; set -a; . /etc/money-allocation.env; set +a; .venv/bin/gunicorn money_allocation.wsgi:application --bind 0.0.0.0:20541 --workers 1 --threads 4'
```

**Never cancel a running Deploy workflow.** `trap '' HUP PIPE` in the script protects only the
shell; once the SSH client is gone, the next write by `migrate`, `uv` or `git` fails with
BrokenPipe. MariaDB DDL is not transactional, so a cancelled `migrate` can leave the schema
half-applied. The workflow has no `concurrency` group on purpose, so nothing cancels runs
automatically. If a run was cancelled anyway, check `manage.py showmigrations`, then redeploy the
same SHA.

**Rolling back code** — dispatch the `Deploy` workflow (Actions → Deploy → Run workflow) with
`ref` set to the good commit SHA. It skips the test job and redeploys that commit. The commit
must be an ancestor of `origin/main`.

A manual `git checkout <good-commit>` on the server leaves a detached HEAD, which breaks the
`git pull --ff-only` in step 1; return to the branch with `git checkout main` before using it.
The automated script checks out by SHA and is unaffected.

**Rolling back a migration is not symmetric with rolling back code.** Reverting the checkout
does *not* undo schema changes, and a data-destroying migration is not recoverable — there is
**no backup of the FROG database** (mikr.us states this explicitly). Before deploying any
migration that drops a column or table, decide the rollback path first.

**503 from `/healthz`** means Django cannot reach the database. Check `/etc/money-allocation.env`
against `/root/mysql.txt` — FROG's DB password **rotates on every server reinstall** while the
data survives, so after a reinstall the env file needs updating.

**Out of memory.** 256 MB, no swap. `supervise-daemon` restarts an OOM-killed worker
automatically (verified with `kill -9`), but check `free -h` against the recorded baseline of
165 MB available before blaming the app.

---

## Quick reference

```sh
# LOCAL
set -a; . ./.env; set +a
docker compose up -d
uv sync && uv run python manage.py migrate
uv run python manage.py runserver

# VPS (ssh frog@frog03.frogvps.dev -p 10541, then sudo su)
su app -s /bin/sh -c 'cd /opt/money-allocation/src; git pull --ff-only'
su app -s /bin/sh -c 'cd /opt/money-allocation/src; uv sync --frozen --python-preference only-system --no-install-package mysqlclient'
su app -s /bin/sh -c 'cd /opt/money-allocation/src; uv pip install --no-deps /opt/wheels/mysqlclient-2.3.0-cp312-cp312-linux_x86_64.whl'
su app -s /bin/sh -c 'cd /opt/money-allocation/src; set -a; . /etc/money-allocation.env; set +a; .venv/bin/python manage.py migrate'
su app -s /bin/sh -c 'cd /opt/money-allocation/src; set -a; . /etc/money-allocation.env; set +a; .venv/bin/python manage.py collectstatic --noinput'
rc-service money-allocation restart
curl -i http://127.0.0.1:20541/healthz
```

## Server facts worth remembering

| | |
| --- | --- |
| SSH | `frog@frog03.frogvps.dev -p 10541`, then `sudo su` |
| Checkout | `/opt/money-allocation/src` (owner `app`) |
| Config | `/etc/money-allocation.env` (`root:app`, `0640`) |
| Service | `/etc/init.d/money-allocation` — `rc-service money-allocation start|stop|restart|status` |
| Logs | `/var/log/money-allocation/{app,error}.log`, rotated by `/etc/logrotate.d/money-allocation` |
| Port | `20541`, gunicorn binds `0.0.0.0` |
| Public URL | https://frog03-20541.wykr.es (Cloudflare terminates TLS) |
| Prebuilt wheel | `/opt/wheels/mysqlclient-2.3.0-cp312-cp312-linux_x86_64.whl` |
| Autostart | `rc-update add money-allocation default` — already done, verified across a reboot |
