# Repository Guidelines

## Project state

This is a freshly bootstrapped Django project — only `django-admin startproject` has
run (see [context/changes/bootstrap-verification/verification.md](context/changes/bootstrap-verification/verification.md)).
There are **no apps, models, views, or tests yet**. `money_allocation/` currently holds
only the default `settings.py` / `urls.py` / `asgi.py` / `wsgi.py`. Before adding
features, create a Django app (e.g. `uv run python manage.py startapp ledger`) rather
than putting domain code directly in the project package.

Full product spec: [context/foundation/prd.md](context/foundation/prd.md). Stack
rationale: [context/foundation/tech-stack.md](context/foundation/tech-stack.md).

## Domain rules an agent must not re-derive from scratch

These come from Socrates-reviewed decisions in the PRD and are easy to get subtly
wrong — re-check [context/foundation/prd.md](context/foundation/prd.md#business-logic)
before touching money-splitting or account logic:

- **Money is integer minor units** (cents), never floats. Two decimal places of
  presentation only.
- **Interest/fee split**: distribute proportionally to each goal's balance *at the
  instant the entry is recorded*. Round each share **down**, and assign the leftover
  remainder to the goal with the **largest balance**, so shares always sum exactly to
  the entered amount.
- Reject an interest/fee entry if all goal balances are zero, or if a fee exceeds the
  total across all goals — never clamp or approximate.
- Deposits/withdrawals are per-goal only (no proportional split); a goal's starting
  amount is recorded as its first deposit, not a bare opening balance.
- Transactions are **append-only** — no editing/deleting past entries, no
  saver-supplied or back-dated timestamps.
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

## Setup & commands

Package manager is **uv** (`pyproject.toml` + `uv.lock` — don't use bare `pip`/`venv`).

```
uv sync                              # install deps into .venv/
uv run python manage.py migrate      # apply migrations (sqlite, db.sqlite3)
uv run python manage.py createsuperuser
uv run python manage.py runserver
uv run python manage.py test         # once tests exist
```

No CI workflow exists yet. `tech-stack.md` records an intended convention of
**type hints everywhere + mypy in CI**, but neither `mypy` nor `ruff` is configured yet
in `pyproject.toml` — set that up as part of (not after) the first feature app, don't
assume it's already enforced.

## Where to look next

- [context/foundation/prd.md](context/foundation/prd.md) — requirements, acceptance
  criteria, non-goals.
- [context/foundation/tech-stack.md](context/foundation/tech-stack.md) — why Django/uv,
  deployment target.
- [context/foundation/shape-notes.md](context/foundation/shape-notes.md) — decision log
  behind the PRD.
