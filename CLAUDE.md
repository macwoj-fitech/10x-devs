# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

@AGENTS.md

AGENTS.md above is authoritative for commands, domain rules (money splitting, append-only entries, time rules),
access control, the MariaDB-only rule, deploy and UI conventions. This file adds the cross-file architecture
that takes several modules to piece together.

## Commands worth knowing

- Run everything through `scripts/*.sh`; `scripts/verify.sh` is the single gate and only its `VERDICT:` line
  and exit code count.
- One test module or case: `scripts/test.sh ledger.tests.test_money` or
  `scripts/test.sh ledger.tests.test_fee.<Class>.<test>`. `test.sh` runs `collectstatic` first (static storage is
  manifest-strict under tests) and forwards extra args to `manage.py test`.
- MariaDB 10.5 must be up (`docker compose up -d`); there is no SQLite fallback.

## Architecture

One Django project (`money_allocation/`) and one app (`ledger/`). Money logic lives in service modules, never in views.

**Project package.** `settings.py` reads only `os.environ` and refuses to load without admin credentials.
`test_runner.SafeDiscoverRunner` refuses any non-local DB host and swaps in a fast password hasher. `wsgi.py` calls
`check_admin_in_sync()` after `get_wsgi_application()`, so *serving* fails if the privileged DB row doesn't match
`DJANGO_ADMIN_USERNAME`. `manage.py` commands never import `wsgi.py`, which is why `migrate` can still repair the drift.

**`ledger/` layers:** `models.py` → services → `forms.py` → `views.py` → templates/static.
- Models: `Goal`, `Place`, `Entry` (the journal), `PlaceStatusEvent` (append-only status log), `Transaction`. All FKs
  are `PROTECT`. `Entry` is one row per saver action (deposit, withdrawal, interest, fee, goal opened/closed,
  place opened/retired/reactivated) with the typed time and an optional message of at most 200 characters; a
  `CheckConstraint` ties its `goal` / `place` nullability to `kind`. `Transaction` and `PlaceStatusEvent` are detail
  rows that point at their `Entry`. `Transaction.amount_minor` is signed and a DB `CheckConstraint` ties its sign
  to `kind`.
- Services: `goals.py` (`create_goal`, `apply_movements`, `apply_interest`, `apply_fee`, `close_goal`),
  `places.py` (create/retire/reactivate plus read helpers), `money.py` (pure integer split functions, held to
  mypy `disallow_untyped_defs`; new money arithmetic goes here), `accounts.py` (`delete_saver_account`).
  Every writer takes a `message=''` keyword and creates its `Entry` inside its `atomic()` block, after validation
  and before the detail rows.
- `history.py` is the pure read model behind the History page and the JSON download: `build_history(saver,
  HistoryFilter)` returns days of lines plus end-of-day Goals / Places summaries, and `history_json(days)` writes
  the same days in the `history.json` shape. Page and file both render from that one structure.
- Views are class-based and all go through `access.SaverRequiredMixin` (anonymous → login, the protected admin → 403,
  responses never cached). Services raise typed exceptions (`EntryTimeTooEarly`, `EntryTimeTaken`, `MovementRejected`,
  `InterestRejected`, `FeeRejected`, `PlaceNotEmpty`, ...) and views turn them into form errors.

**Balances are never stored.** Always derive them with `Sum('amount_minor')` over `Transaction`. The rows of one
interest or fee entry share one `Transaction.entry` (an `Entry` of kind interest/fee). Read history as
`(occurred_at, Entry.id)`, then `Transaction.id`: an `Entry` id equals the recording order across all kinds.

**Write protocol (easy to break).** Every writer runs: `transaction.atomic()` → `checked_entry_time()` (locks the
saver row first, then enforces the strict per-goal / per-place time bounds) → lock goals in pk order → lock the
place → validate → create the `Entry` → `bulk_create` the detail rows. Keep this lock order in any new writer; the saver-row lock is what makes the
later reads safe under REPEATABLE-READ, and the consistent order is what avoids deadlocks.

**Time.** The saver types Polish local time (`goals.ENTRY_TIME_ZONE`, Europe/Warsaw); it is stored as UTC
(`TIME_ZONE = 'UTC'`) and cut to the minute. Never default a time to "now".

**Admin identity.** `admin_identity.py` is the single source for "which user is the protected admin". `apps.py`
wires its guards (`post_migrate` sync, `pre_save` / `pre_delete`). `admin.py` routes deletion through
`accounts.delete_saver_account`, which deletes children first because of the `PROTECT` FKs.

## Migrations and tests

- While DATA STATUS in AGENTS.md is DISPOSABLE the whole history is the single `0001_ledger_journal_schema`. Read
  `context/foundation/migrations-and-data.md` before writing or deploying a migration.
- Because entries in one scope must be at least a minute apart, tests should use the helpers in
  `ledger/tests/support.py` (`next_minute()`, `make_place`, `create_goal`, `time_fields`) instead of
  `timezone.now()`.

## Workflow artifacts

`context/` (PRD, plans, change logs, archive) and `.github/skills/10x-*` belong to the 10x course workflow.
Re-read `context/foundation/prd.md` before changing split or account logic.
<!-- BEGIN @przeprogramowani/10x-cli -->

## 10xDevs AI Toolkit - Module 3, Lesson 5 (Debugging)

Turn a failure into a fix the agent can defend: evidence first, then a failing test, then the fix.

```
signal (monitoring | log | flaky E2E | stack trace) -> gather evidence -> reproduce -> failing test -> fix -> verify
```

### Task Router - Where to start

| Skill | Use it when |
| --- | --- |
| `/10x-frame` | The report arrives as "bug + proposed fix". Check that the observed symptom and the stated cause actually match before anyone fixes anything. |
| `/10x-new` -> `/10x-research` -> `/10x-plan` -> `/10x-implement` | The fix is more than a one-liner. Research collects the evidence; the plan starts with the failing regression test. |
| `/10x-tdd` | Writing the regression test that reproduces the bug before the fix. |
| `/10x-e2e` | The bug only shows up in the running app. Reproduce it in the browser and keep that test. |
| `/10x-observability-audit` | Errors are missing, noisy or impossible to diagnose in production. It audits the critical flows for code that hides failures and writes a dated report under `context/audits/observability/`. Use `--verify <report>` to re-check an earlier report after fixes. |

### Hard rules

- **Evidence before a hypothesis.** Use what the error tracker, the logs, a reproduction and the code each show. Never guess a cause from the stack trace alone.
- **The bug becomes a failing test first.** The fix is done when that test goes from red to green and stays in the suite.
- **Never hide the evidence.** No empty `catch`, no ignored promise rejections, no failures turned into redirects or `200`s, no dropped error causes. If the fix needs a `catch`, it logs or reports the error with its cause.
- **Fix the cause, not the test.** Don't edit an assertion to match the new behaviour unless the requirement itself changed.

### Lesson boundaries

- `/10x-observability-audit` reads code and writes a report. It never changes the audited code. Fixing what it finds goes through the change chain.
- Choosing a monitoring vendor is `/10x-infra-research`, not this lesson.

<!-- END @przeprogramowani/10x-cli -->
