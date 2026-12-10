<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Add place and time where money is deposited

- **Plan**: context/changes/add-place-and-time-where-money-is-deposited/plan.md
- **Scope**: Full plan
- **Reviewed phases**: 1, 2, 3, 4, 5, 6, 7
- **Date**: 2026-12-10
- **Verdict**: NEEDS ATTENTION
- **Findings**: [0 critical] [8 warnings] [2 observations]
- **Range**: 338adf0..9a66824 (plan commit through the Phase 7 commit)
- **Verification**: `scripts/verify.sh` → `VERDICT: ALL GATES PASSED` (lint, typecheck, check, test with 346 tests, hooks-test); `makemigrations --check` → No changes detected

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| Plan Adherence | WARNING |
| Scope Discipline | WARNING |
| Safety & Quality | WARNING |
| Architecture | WARNING |
| Pattern Consistency | PASS |
| Success Criteria | WARNING |

## Findings

### F1 — Deposit lookup returns 500 for the last representable day

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Safety & Quality
- **Location**: ledger/views.py:311
- **Detail**: `polish_day_bounds` computes `day + timedelta(days=1)`. The date form accepts 31-12-9999, so `/deposits/lookup/?date_0=31&date_1=12&date_2=9999` raises `OverflowError` and returns HTTP 500. Reachable by any saver with a typed date.
- **Fix**: Reject the final representable day with a form error, or treat the end bound as open-ended for that day.
- **Decision**: ACCEPTED — superseded by `user-defined-refactoring` Phase 5. `PlacesLookupForm` refuses any date after today in Polish time, and no transaction can be recorded in the future, so a future lookup date is meaningless. 31-12-9999 is a future date, so the bounds helper is never reached; the view only computes the bounds for a valid form. The year field's minimum of 1900 rules out the mirror underflow. The branch only merges to `main` after that change, so the 500 never ships.

### F2 — Zero-amount starting goal is still checked against the place and time bounds

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: ledger/goals.py:119-121 (and ledger/forms.py:238 for the time field)
- **Detail**: Plan (Phase 3 §1 and Phase 6 §3) says starting amounts go through the same path as deposits. `create_goal` calls `_entry_time` before checking `starting_minor > 0`, so a goal created with no starting amount still refuses a future time, or a time before the chosen place's opening, even though nothing is stored.
- **Fix**: Run `_entry_time` only when `starting_minor > 0`, or reject a typed time that has no amount in the form.
- **Decision**: ACCEPTED — superseded by `user-defined-refactoring` Phase 2. The starting amount and the place field are removed from goal creation, and the typed time becomes the goal's required creation time. The place bound then no longer applies, and the remaining future-time check is valid because the time is stored. The branch only merges to `main` after that change, so the current behaviour never ships.

### F3 — Goal closing has a lower bound the plan says does not exist

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Scope Discipline
- **Location**: ledger/goals.py:211-214
- **Detail**: Phase 7 says a goal with no entries has no lower bound. The code refuses any closing time before `goal.created_at` (floored to the minute), with or without entries. The bound comes from `user-defined-refactoring` Phase 2 and was committed inside 9a66824. `ledger/tests/test_goal_closing.py:111` locks it in.
- **Fix**: Record in the plan that this bound was pulled forward, or amend the Phase 7 text to match the code.
- **Decision**: FIXED via plan amendment — the bound is intended (`user-defined-refactoring` Phase 2: "`close_goal` keeps its creation bound"), so the code stays. The three Phase 7 statements in plan.md (Amendment, Phase 7 intent and tests) now say a goal with no entries is bounded only by its creation time.

### F4 — Migrations split from the plan and carry unplanned data steps

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: ledger/migrations/0008_delete_unplaced_entries.py:4-8, ledger/migrations/0009_require_place_and_time.py:6-10
- **Detail**: Phase 4 §3 plans one `0008_require_place.py` that only sets NOT NULL. The code uses two migrations. 0008 deletes `Transaction` rows where `place` is NULL, and 0009 backfills `occurred_at = created_at`. Both are no-ops on production (0006 resets data first), but the plan does not mention them.
- **Fix**: Update the plan's migration names and notes to match the shipped migrations.
- **Decision**: ACCEPTED — migrations stay as they are for now; data on local and the VPS is disposable, so hand-written data steps (0006 reset, 0008 delete, 0009/0010 backfills) are not worth maintaining. Plan: do a full reset once, before merging `user-defined-refactoring` (when the schema has settled). Delete 0001–0011, regenerate one migration with no data steps, run `docker compose down -v` locally, and drop all of the app's tables on the VPS (including `django_migrations`; no backups exist there, so only this app's tables) as a required runbook step before the merge. The admin is recreated by the `post_migrate` sync from env. Safety net: name the new migration differently from `0001_initial` (e.g. `0001_ledger_schema`) so a forgotten VPS wipe fails loudly on "table already exists" instead of silently skipping; verify this on a copy first. Once real data exists, no migration may be deleted or squashed again; flag that loudly in AGENTS.md ("Data status") on that day. No plan text change now, since the migration descriptions will be rewritten anyway.

### F5 — Lock order in account deletion can deadlock against entry writers

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Safety & Quality
- **Location**: ledger/accounts.py:10 and ledger/accounts.py:19, against ledger/goals.py:56
- **Detail**: Every entry writer locks the saver's `auth_user` row first, then goals. `delete_saver_account` locks goals first (line 10) and deletes the user row last (line 19). A concurrent entry and an admin deletion can wait on each other, and InnoDB then aborts one with error 1213, which surfaces as a 500. Analysed from the code, not reproduced.
- **Fix**: Lock the user row first in `delete_saver_account`, before the goals lock, to match the writers.
- **Decision**: FIXED — `delete_saver_account` now locks the saver row before the goals, the order every entry writer uses via `_entry_time`. `scripts/verify.sh` passes. No test added: the deadlock needs two concurrent connections.

### F6 — Day-window rule sits in the view, and two cross-module shortcuts

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Architecture
- **Location**: ledger/views.py:308-312 and ledger/views.py:319; ledger/places.py:8; ledger/goals.py:126-130
- **Detail**: AGENTS.md says business rules live in `goals.py` / `places.py`, and views only translate exceptions. `polish_day_bounds` and the "today" computation are in the view, while `deposit_extremes` is already in `places.py`. `places.py` imports the private `_entry_time` from `goals.py`. `create_goal` (goals.py:126-130) repeats the place check that `_entry_place` (goals.py:91-97) already does, and the two can drift.
- **Fix**: Move the day-bounds helper and "today" into `places.py`, make `_entry_time` public, and reuse `_entry_place` in `create_goal`.
- **Decision**: FIXED — `polish_day_bounds` and `polish_today` moved to `places.py`, and the view imports them. `_entry_time` is now `checked_entry_time`, public, because a plain `entry_time` name would shadow the local variables in every writer. `create_goal` reuses `_entry_place`. The rename is applied to `AGENTS.md`, `models.py`, `accounts.py` and this change's `plan.md`. `scripts/verify.sh` passes. The `user-defined-refactoring` plan still names `_entry_time`; update it when that change lands.

### F7 — Unplanned runtime dependency `tzdata`

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Scope Discipline
- **Location**: pyproject.toml:14 (also uv.lock), used at ledger/goals.py:17
- **Detail**: No plan item adds `tzdata>=2026.4`, which `ZoneInfo('Europe/Warsaw')` uses. The likely reason is that the Alpine VPS may lack system zoneinfo, but the plan does not say so.
- **Fix**: Record the rationale in the plan, or drop the dependency if system tzdata is sufficient on the VPS.
- **Decision**: FIXED via plan — the rationale is recorded in `plan.md` (Overview, time zone data). The dependency stays: I did not check whether the Alpine VPS has system zoneinfo, and dropping `tzdata` without that check could break entry times in production.

### F8 — Phase 7 was committed under the plan commit and its checkboxes carry no SHA

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Success Criteria
- **Location**: commit 9a66824; plan.md `## Progress` → `### Phase 7`
- **Detail**: Phase 7 code (ledger/goals.py, views.py, forms.py, test_goal_closing.py) landed in `9a66824` "plan user defined changes", not in a `(p7)` phase commit. Progress rows 7.1 and 7.2 are `[x]` with no ` — <sha>` suffix, which the Progress convention reserves for a closed phase. Its automated checks do pass (scripts/test.sh and verify.sh were green during this review).
- **Fix**: Record the closing commit SHA on rows 7.1–7.2 and note in the plan that this commit mixes planning and Phase 7 code.
- **Decision**: FIXED — rows 7.1 and 7.2 carry `9a66824`, and a note under the Phase 7 heading says the code landed with the `user-defined-refactoring` plan.

### F9 — Time typed on a DST gap or overlap is stored silently shifted

- **Severity**: 👁️ OBSERVATION
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Safety & Quality
- **Location**: ledger/forms.py:83
- **Detail**: `datetime(..., tzinfo=ZoneInfo)` uses `fold=0`. A typed 02:30 on 2026-03-29 (a non-existent local time) is stored as 01:30 UTC, which displays as 03:30 CEST, and the saver is not told. A typed 02:30 on 2026-10-25 (ambiguous) is stored as the first occurrence. Only two days a year are affected, and the plan's time rule does not cover DST.
- **Fix A ⭐ Recommended**: Round-trip the typed time through `astimezone` and refuse non-existent or ambiguous local times with a form error.
  - Strength: Saver always sees the instant that was stored; matches the "never clamp or approximate" spirit in AGENTS.md.
  - Tradeoff: Adds a form error path and a small amount of code in one field.
  - Confidence: HIGH — the zoneinfo behaviour was checked for both transitions.
  - Blind spot: No UI test yet for these exact times.
- **Fix B**: Accept the current behaviour and document it in the plan's time rule.
  - Strength: No code change; the bounds check still holds for the stored instant.
  - Tradeoff: The saver's typed time and the displayed time can differ by an hour on two days a year.
  - Confidence: MEDIUM — depends on whether the user cares about the hour shift.
  - Blind spot: Not checked with the saver's expectations.
- **Decision**: FIXED via plan (Fix B) — the DST behaviour is documented in the Time rule in `plan.md`: a skipped-hour time is stored one hour earlier, a repeated-hour time takes its first occurrence, and the saver is not warned. No code change. — Coverage gaps and latent items with no action in this slice

- **Severity**: 👁️ OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Success Criteria
- **Location**: ledger/tests/test_interest.py (no retired-place case); ledger/views.py:370; ledger/static/ledger/components.css:73-80; ledger/migrations/0010_place_status_events.py:21
- **Detail**:
  - Phase 4 §4 asks for a "retired place refused" test. Fee has one (test_fee.py:140); interest does not, although the path exists at goals.py:91-100.
  - `PlacesView.post` catches only `IntegrityError`. It is fine for Phase 6, but once the time field lands, a future or too-early time would escape as 500.
  - `.date-parts` was added to components.css but `kitchen_sink.html` was not updated, against the component rule.
  - The backfilled `retired` event (0010:21) is not minute-floored, while `opened` is, so a place created and retired in one minute can get `opened == retired`. Production is empty, so this is local-only.
  - Manual checks (1.5, 2.3, 3.6–3.8, 4.6–4.7, 5.5, 6.5) are attested only by user-confirmation commits such as `2154bac` and `35ef0a8`. The Phase 5 screenshot (5.5) is not in the repo.
  - Expected from the plan: the min/max lookup, blank place option, and `goals/new/` and `deposits/lookup/` routes still exist. The plan's Phase 5 supersession note assigns them to `user-defined-refactoring`.
- **Fix**: Add the interest retired-place test; catch the time errors in `PlacesView.post` when the time field is added; add a date-parts row to the kitchen sink; accept the rest as recorded.
- **Decision**: PENDING
