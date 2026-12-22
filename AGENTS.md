# Repository Guidelines

## Project state

A Django project (`money_allocation/`) with one app, `ledger/`, which holds the models, the money/place
services (`goals.py`, `places.py`, `money.py`, `accounts.py`), forms, views, admin integration and the test
suite. The project package carries only settings, URL wiring, `/healthz` and the safe test runner (see
[context/changes/bootstrap-verification/verification.md](context/changes/bootstrap-verification/verification.md)
for the original bootstrap). Put domain code in `ledger/`, not in the project package.

## Data status

**DATA STATUS: DISPOSABLE.** Local and VPS data are mock, so a migration may reset them. Read
[context/foundation/migrations-and-data.md](context/foundation/migrations-and-data.md) before writing or deploying any
migration: it describes the planned one-time reset, and the day this line flips to **REAL** migrations only append
(never delete, squash or rewrite an applied migration) and a VPS backup comes first.

Full product spec: [context/foundation/prd.md](context/foundation/prd.md). Stack
rationale: [context/foundation/tech-stack.md](context/foundation/tech-stack.md).

## Domain rules an agent must not re-derive from scratch

These come from Socrates-reviewed decisions in the PRD and are easy to get subtly
wrong — re-check [context/foundation/prd.md](context/foundation/prd.md#business-logic)
before touching money-splitting or account logic:

- **Money is integer minor units** (cents), never floats. Two decimal places of
  presentation only.
- **Interest split** (per place): distribute proportionally to the balance each goal holds in the
  chosen active place *at the instant the entry is recorded*. Round each share **down**, and assign the leftover
  remainder to the goal with the **largest balance**, so shares always sum exactly to
  the entered amount.
- **Fee split** (per place): distribute proportionally to each goal's balance in the chosen place at the same
  instant. Round each share **down**, then take the leftover remainder oldest goal first, each goal
  giving up no more than its balance after its share, spilling to the next goal when one
  is full. The fee shares sum exactly to the fee entered and never drive a goal negative.
- Reject an interest/fee entry if the place's total is zero, or if a fee exceeds the place's total —
  never clamp or approximate. A retired place takes no entries.
- Deposits/withdrawals name a goal and a place (no proportional split); a withdrawal is capped by the
  goal's balance in that place. A goal is created with a name and a creation time and starts at zero:
  there is no starting amount, money enters through a deposit.
- Transactions are **append-only** — no editing/deleting past entries. **Every time is typed by the saver,
  read as Polish local time (Europe/Warsaw), and none is defaulted** (no "blank means now"): every entry
  (deposit, withdrawal, interest, fee), goal creation, goal closing, place creation, retiring and
  reactivating refuses a blank time with a message on the field. A time cannot be in the future, and
  back-dating is bounded by what the entry changes (`ledger.goals.checked_entry_time`), and every bound is
  **strict, at least one minute later**, so two actions in one scope never share a minute: an entry for a
  goal must be later than that goal's creation time (cut to the minute); a deposit/withdrawal for a goal
  in a place must be later than that goal's latest entry in that place, and than the latest interest or fee
  in that place; an interest/fee changes a whole place, so it must be later than the latest entry of any
  goal in it; no entry in a place can be at or before the place's latest opened or reactivated time. Other
  goals and other places stay free (a back-dated entry for goal 2 in place A is fine after goal 1's later
  entry there, until an interest or fee lands in A). A deposit and a withdrawal in one place never share a
  minute (`EntryTimeTaken`), in either order and within one request, while two deposits or two withdrawals
  can. Every time error names the time that would be accepted, taken from the binding (latest) bound, and a
  future time names the current time. Entries of unrelated scopes can still share a minute;
  their order is then the order of `Entry.id`, which equals the recording order across every kind of action
  because every writer creates its `Entry` after locking the saver row first. Read history as
  `(occurred_at, Entry.id)`, then `Transaction.id`. Every time-stamping action takes an optional message of at
  most 200 characters (one per interest or fee entry); it never reaches the split arithmetic. Retiring a
  place needs a typed time later than its last status event and its latest entry, and the
  place must hold no money (the Places deposit lookup shows Retire disabled); reactivating needs a time later than
  its last status event. Both happen on confirmation pages. A saver closes a zero-balance goal with
  `ledger.goals.close_goal` at a typed time later than the goal's creation and latest entry: its
  transactions are kept, it is renamed with a "closed on <date>" suffix, and closed goals are excluded from
  all active reads and splits. The one exception is admin account deletion, which removes a saver together
  with all their goals, transactions, places and place status log, regardless of balance (see
  `ledger/accounts.py:delete_saver_account`).
- Withdrawals and fee splits must never drive a goal balance negative.

## Access control model

Two fixed roles, not a permissions system to generalize:

- **Admin**: create/list/delete saver accounts only. Admin credentials come from
  startup config (env), never a default — the app must refuse to start without them.
  Admin can never read a saver's goals/balances/transactions.
- **Saver**: username+password only (no email, no OAuth, no self-service signup, no
  password reset — a forgotten password means admin deletes and recreates the
  account). A saver can change their own password.

Don't add a signup flow, password-reset flow, or email sending — these are explicit
non-goals in the PRD, not omissions.

## Never run against SQLite

**Production is MariaDB 10.5.29** (Mikr.us FROG's shared DB, verified over SSH 2026-09-25).
Every local run, every test, and CI all use the **same engine and the same minor version** via
[docker-compose.yml](docker-compose.yml). There is no SQLite fallback and none should be added.

This is not a style preference. The engines genuinely disagree on things this app depends on:
`@@transaction_isolation` doesn't exist on MariaDB 10.5 (it's `@@tx_isolation`), and constraint
enforcement, locking, and migration SQL all differ. A proportional interest/fee split bug can
pass on SQLite and corrupt balances on FROG.

Two pins follow from this and must not be "upgraded" casually:

- `mariadb:10.5` in [docker-compose.yml](docker-compose.yml) and
  [.github/workflows/tests.yml](.github/workflows/tests.yml) — not `mysql:8`, not `mariadb:11`.
- `django>=5.2,<6.0` in [pyproject.toml](pyproject.toml) — Django 6.x requires MariaDB >= 10.11
  and raises `NotSupportedError` at connect time against 10.5. Lifting that cap is a platform
  decision requiring a different database, not a dependency bump.

## Setup & commands

Package manager is **uv** (`pyproject.toml` + `uv.lock` — don't use bare `pip`/`venv`).

`mysqlclient` compiles from source and needs MariaDB client headers, so install those once
before the first `uv sync`. Use the **MariaDB** connector, not `default-libmysqlclient-dev` —
that one pulls Oracle's `libmysqlclient`, while production links `libmariadb`:

```
sudo apt install libmariadb-dev    # Ubuntu/Debian
brew install mariadb-connector-c  # macOS
```

Then:

```
cp .env.example .env                 # once; .env is gitignored
set -a; . ./.env; set +a             # in every new shell — nothing is read from a file by Django
docker compose up -d                 # start MariaDB 10.5 (do this first — everything needs it)
uv sync                              # install deps into .venv/
uv run python manage.py migrate
uv run python manage.py createsuperuser
uv run python manage.py runserver
uv run python manage.py test         # once tests exist
docker compose down                  # stop; add -v to also wipe the data volume
```

**All configuration arrives as environment variables** — `settings.py` reads `os.environ` and
nothing else, with no SQLite fallback and no insecure `SECRET_KEY` default, so a shell that
hasn't sourced [.env.example](.env.example) fails loudly instead of running against the wrong
database. The VPS sources `/etc/money-allocation.env` with the identical `set -a; . file; set +a`
idiom. Do not add `python-dotenv`/`django-environ`: a second config path is how local and
production start to disagree.

To verify a change, run **`scripts/verify.sh`** once (sync, no redirects). It runs lint,
typecheck, check, test and hooks-test (`scripts/hooks-test.sh`, the tests for the agent quality-gate
hooks in [.github/hooks/](.github/hooks/)) in ~10 s and ends with `VERDICT: ALL GATES PASSED` or
`VERDICT: FAILED`; trust only that line and the exit code, never partial scrollback or a log read
mid-run. If a command returns "no output", the shell is still busy: issue nothing else until it
finishes. Don't launch background/`setsid` runs or `while` wait loops — they jam the shared
terminal. Tests use a fast password hasher via
[money_allocation/test_runner.py](money_allocation/test_runner.py), which is why the suite is
sub-second; don't remove it.

For `check`, `test`, lint and type-check use [scripts/check.sh](scripts/check.sh),
[scripts/test.sh](scripts/test.sh), [scripts/lint.sh](scripts/lint.sh) and
[scripts/typecheck.sh](scripts/typecheck.sh) instead of typing the commands by hand. The first two
do the `set -a; . ./.env; set +a; uv run python manage.py ...` sourcing for you; the last two need
no `.env` because ruff and mypy never import settings. All forward any extra args
(e.g. `scripts/check.sh --deploy`, `scripts/test.sh --verbosity 1`). This keeps the command a
single stable string that tooling (e.g. an agent's terminal auto-approve allowlist) can
recognize, instead of a new variant each time. `migrate` has no wrapper on purpose — it mutates
the database, so it should keep getting a manual look each time.

CI ([.github/workflows/tests.yml](.github/workflows/tests.yml)) runs ruff and mypy first, then
migrations, tests and `check --deploy` against a `mariadb:10.5` service container, and fails
fast if the connection is not MariaDB. Both tools are configured in `pyproject.toml` and cover
the whole repo: ruff selects `E,F,I,B,UP` at line length 100; mypy runs at default strictness
with django, MySQLdb and whitenoise stubs waived, except `ledger.money`, which is held to
`disallow_untyped_defs`. New money arithmetic belongs in that module.

## Deploy

Pushing to `main` deploys to the VPS automatically: [.github/workflows/deploy.yml](.github/workflows/deploy.yml)
gates on CI, then runs [scripts/vps_deploy.sh](scripts/vps_deploy.sh) on the server over SSH. A
`workflow_dispatch` with `ref` redeploys an older commit. Never cancel a running Deploy run, and
changing the script means the operator must re-install it on the server (see the runbook in
[context/changes/deployment/local-to-vps-deploy-instruction.md](context/changes/deployment/local-to-vps-deploy-instruction.md)).

## UI

Styling is plain CSS with no build step or JavaScript dependency. Two small vanilla scripts are allowed, with no
library, and every page works without them because the server re-validates: `ledger/static/ledger/history.js`
(loaded only by the History page) and `ledger/static/ledger/forms.js` (loaded by `base.html` on every page). `forms.js`
shows the withdrawal / fee amount limit hint on the money page, moves focus to the next part of a date and time
once a typed part is full, and blocks a second submit of a POST form. It does no arithmetic: amount limits arrive as
server-rendered decimal strings (`places.money_limits`, embedded with `json_script`) and are only copied into the
`max` attribute and the hint text. Don't add another script without a decision. Design tokens (colours, spacing,
radius, font) live in [ledger/static/ledger/theme.css](ledger/static/ledger/theme.css) and component
classes in [ledger/static/ledger/components.css](ledger/static/ledger/components.css). Use those:
never add `style=` attributes or per-page colours, and add a token or a component class instead of an
override. Token values are provisional Ocean Breeze approximations
([context/changes/saver-home-ocean-breeze/ocean-breeze-tokens.md](context/changes/saver-home-ocean-breeze/ocean-breeze-tokens.md)).
Don't pin exact tag markup in tests; assert on text and order so restyling doesn't break them.

Review UI changes on `/ui/kitchen-sink/`, which shows each component in seven states (default, hover,
focus-visible, disabled, error, empty, loading) and returns 404 unless `DEBUG` is on. Screenshots are
desktop width only: the PRD excludes a mobile-optimized interface.

## Where to look next

- [context/foundation/prd.md](context/foundation/prd.md) — requirements, acceptance
  criteria, non-goals.
- [context/foundation/tech-stack.md](context/foundation/tech-stack.md) — why Django/uv,
  deployment target.
- [context/foundation/shape-notes.md](context/foundation/shape-notes.md) — decision log
  behind the PRD.
