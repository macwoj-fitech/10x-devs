<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Goal transaction history (S-11 + S-12, extended)

- **Plan**: context/changes/goal-transaction-history/plan.md
- **Scope**: Full plan (Phases 1-6 of 6)
- **Reviewed phases**: 1, 2, 3, 4, 5, 6
- **Date**: 2026-12-17
- **Verdict**: NEEDS ATTENTION
- **Findings**: 0 critical, 3 warnings, 4 observations

Automated verification run during this review: `scripts/verify.sh` → `VERDICT: ALL GATES PASSED`
(lint, typecheck, check, test, hooks-test; 29 s, over the 10 s soft limit). Grep criteria 1.2, 6.2, 6.3 print nothing.
Criterion 1.1 (`docker compose down -v` + migrate) was not re-run: it wipes the shared local DB.

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| Plan Adherence | WARNING |
| Scope Discipline | PASS |
| Safety & Quality | WARNING |
| Architecture | PASS |
| Pattern Consistency | PASS |
| Success Criteria | WARNING |

## Findings

### F1 — Progress 6.5 was retitled and its post-deploy check dropped

- **Severity**: ⚠️ WARNING
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Success Criteria
- **Location**: context/changes/goal-transaction-history/plan.md:901
- **Detail**: Commit 406f921 changed item 6.5 from "VPS app tables dropped before the merge; after deploy `/healthz` answers and the History page works on https://frog03-20541.wykr.es" to just "VPS app tables dropped before the merge", ticked `[x]` with no sha. The Progress convention says not to rename step titles. The deploy has not happened (`git branch --contains 406f921` lists only this branch), so the post-deploy health check and History check are unverified and no longer tracked. The drop itself is operational and cannot be evidenced from the diff. `change.md` says `implemented`.
- **Fix**: Restore the post-deploy check as its own pending item (e.g. `- [ ] 6.6 After deploy, /healthz answers and the History page works on the VPS`), keep 6.5 as the pre-merge drop, and move `change.md` back from `implemented` only if you want the status to reflect the open check.
  - Strength: Matches the lesson "verify the VPS with a real health check" and keeps the one irreversible step (the migration-name safety net) visibly open.
  - Tradeoff: Plan Progress shows 1 open item until the merge and deploy happen.
  - Confidence: HIGH — the original text is in cfb0ba9 and 406f921 diff.
  - Blind spot: Whether the VPS drop was actually done (no evidence in the repo).
- **Decision**: ACCEPTED — user keeps the current Progress state (6.5 as retitled, no pending post-deploy item).

### F2 — No test covers Warsaw DST days in the history builder

- **Severity**: ⚠️ WARNING
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Safety & Quality
- **Location**: ledger/tests/test_history.py:17 (`polish()` helper), ledger/tests/test_history.py:319-366 (`OrderTests`)
- **Detail**: Every history test uses January 2025 dates (UTC+1). Nothing exercises the 23-hour day (2026-03-29) or 25-hour day (2026-10-25), or an entry near local midnight on those days. The code reads as correct (`polish_day_bounds` from local midnight via zoneinfo, half-open `[start, end)` balance pass), but day grouping, the inclusive `date_from`/`date_to` range and carried-in balances are exactly where a hard-coded 24 h day or fixed offset would silently misplace an entry. The only DST-adjacent test is `polish_day_bounds` in test_places_lookup.py:58, also January.
- **Fix**: Add two cases to `test_history.py` using fixed past dates: a deposit at 00:30 and one at 23:30 local on 2026-03-29, then on 2026-10-25, asserting day grouping, range inclusivity and the end-of-day balance.
  - Strength: Pins the one place where day arithmetic can go wrong; no production change expected.
  - Tradeoff: Two more tests; needs care with the one-minute spacing helpers.
  - Confidence: HIGH — reviewers read the day-bound code and found no bug, so these should pass first time.
  - Blind spot: A test could expose a real bug in `_local_day` or the balance pass that reading missed.
- **Decision**: ACCEPTED — user accepts the missing DST tests.

### F3 — Download filename differs from the plan and the plan was not updated

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: ledger/views.py:588-591 (`HistoryDownloadView`)
- **Detail**: Phase 5 item 2 says `filename="history-<dd-mm-yyyy of today>.json"`. The code produces `<ascii-sanitised-username>-history-<dd-mm-yyyy>.json` via `_ascii_file_part` (`[^A-Za-z0-9._-]` → `_`). PRD FR-021 documents the username form and a test pins the non-ASCII case, but plan.md was never updated. The filename stays ASCII and header-injection-safe. Side effects: the username appears in the saved file name, and two usernames differing only in non-ASCII characters give the same name.
- **Fix**: Update the Phase 5 contract in plan.md to the username form (code, PRD and tests already agree).
- **Decision**: FIXED — Phase 5 contract in plan.md now states the `<username>-history-<dd-mm-yyyy>.json` filename.

### F4 — Plan text is stale in three places

- **Severity**: 👁 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: plan.md Phase 3 item 1; plan.md Phase 2 items 1 and 3; ledger/places.py:93-136, ledger/goals.py:128-141, ledger/views.py:147-158
- **Detail**: (a) Phase 3 says `places_on_date` is "unchanged", but its `largest_minor` default is now `largest.get(place.pk, carried_in.get(place.pk, 0))` and the dash is gone. This is intended: Phase 6 item 1 and PRD FR-017 say "carried in, not a dash". (b) The "taken" message gained a direction word ("A deposit into <place> …"). (c) `EntryTimeTaken` is narrower than the plan wording: a same-goal clash at the same minute surfaces as `EntryTimeTooEarly` (documented in the docstring, pinned by `test_the_same_goal_at_its_own_minute_is_too_early_not_taken`), and the same-goal-both-kinds-in-one-request case has its own raise at goals.py:263-269. All benign.
- **Fix**: Add a short addendum to plan.md recording (a)-(c) so the plan matches the code.
- **Decision**: FIXED — Phase 3 item 1 in plan.md now says `places_on_date` reports the carried-in balance instead of a dash. The "taken" wording and `EntryTimeTaken` narrowness are already documented in the code docstring and tests.

### F5 — Roadmap text is stale after Phase 6

- **Severity**: 👁 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: context/foundation/roadmap.md:464, :535
- **Detail**: The S-11 heading (line 464) still says "one goal's or all goals' history". The Backlog Handoff row (line 535) still reads "in progress, phases 1 to 5 built, Phase 6 is docs and the VPS data reset". The plan says only Status fields move through the lifecycle skills, so the `in-progress` / `proposed` Status values at lines 104-105 are left alone on purpose.
- **Fix**: Reword the heading and the handoff row text only; leave the Status fields to the lifecycle skills.
- **Decision**: FIXED — S-11 heading and the Backlog Handoff row reworded; Status fields untouched.

### F6 — A place or goal named "Total" or "—" is indistinguishable from the synthetic row

- **Severity**: 👁 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Safety & Quality
- **Location**: ledger/history.py:423-430, ledger/views.py:520-546
- **Detail**: Summaries are lists of single-key dicts, so there is no key collision or data loss. In both the page and the JSON a place named "Total" looks like the Total row, and "—" (`NOT_APPLICABLE`) looks like the placeholder. Presentation ambiguity only.
- **Fix**: Accept; no change needed unless names like these are expected.
- **Decision**: ACCEPTED — user accepts the "Total" / "—" name ambiguity.

### F7 — Download test compares the body with the same serializer it calls

- **Severity**: 👁 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Safety & Quality
- **Location**: ledger/tests/test_history_http.py (`test_the_body_parses_and_equals_the_serialized_history`)
- **Detail**: The equality half is near-tautological because it uses `history_json(build_history(...))`. The separate `HistoryJsonTests` shape tests compensate, so the plan's contract is still met.
- **Fix**: Optionally also assert one literal key from the parsed body (e.g. a time key and a `"100.00"` amount key) in the HTTP test.
- **Decision**: FIXED — the download test now also asserts the literal path 02-01-2025 → 10-00 → Money change → Holiday → Bank → deposit → {"100.50": "Wypłata Łódź"}.

## Notes (not findings)

- Scalability: `build_history` has a constant query count and no per-day aggregates, but renders every matching day with no pagination, `_place_states` rescans events per day, and the balance pass always starts at the beginning of time. Fine at personal-ledger scale.
- `ledger/admin.py` `get_deleted_objects` still lists only goals, transactions and places, not entries. Cosmetic; deletion itself is correct.
- EXTRA, benign and not in the plan: `format_minor()` in ledger/money.py (typed, not split arithmetic), `includes/time_message.html`, `ModeSelect` / `StatusSelect` widgets, `.check-field.filter-extra` placement of the fourth box inside the grid element.
- Checked and clean: XSS (no `|safe`, no `innerHTML`), saver scoping of every history query, access control and cache headers on the new views, no float in money output, lock order and Entry creation order in every writer, account deletion order, no `style=`, no hard-coded colours, no destructive migration ops, no admin registration of `Entry`.
