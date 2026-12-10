<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Places, Saver-Entered Deposit Time and Place-Scoped Splits (S-07 + S-14)

- **Plan**: context/changes/add-place-and-time-where-money-is-deposited/plan.md
- **Scope**: Phase 6 of 11
- **Reviewed phases**: 6
- **Date**: 2026-12-09
- **Verdict**: NEEDS ATTENTION
- **Findings**: [0 critical] [2 warnings] [2 observations]

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| Plan Adherence | WARNING |
| Scope Discipline | WARNING |
| Safety & Quality | PASS |
| Architecture | PASS |
| Pattern Consistency | PASS |
| Success Criteria | PASS |

## Findings

### F1 — Reactivation bound also closes the place's earlier active window

- **Severity**: ⚠️ WARNING
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Plan Adherence
- **Location**: ledger/goals.py:62
- **Detail**: `_entry_time` refuses any entry earlier than the place's latest `opened` or `reactivated` event. The plan's Time rule and Amendment 2026-12-08 state that rule literally, and the code matches it. Its stated purpose is "so no money lands … while it was retired". Literal application also refuses back-dating into the window before a retirement once the place is reactivated. Example: opened 01.01, retired 05.01, reactivated 10.01. A deposit dated 02.01, when the place was active, is refused. The subagent raised the same point as an uncertainty and no decision has been recorded.
- **Fix A ⭐ Recommended**: Keep the literal "latest opened or reactivated" rule as implemented, and record in the plan that back-dating before a reactivation is refused.
  - Strength: Matches the plan text the user decided and the current code. Conservative for an append-only ledger: no entry crosses a status change.
  - Tradeoff: A saver cannot record a forgotten deposit dated in an earlier active window once the place was reactivated.
  - Confidence: HIGH — the code and the plan text agree.
  - Blind spot: I have not confirmed the user intends this side effect.
- **Fix B**: Refuse only entries that fall inside a retired window (any `[retired, reactivated)` interval), plus entries before `opened`.
  - Strength: Matches the stated reason and keeps the earlier active history open to back-dating.
  - Tradeoff: A plan change, and a slightly more involved check over the status events in `_entry_time`.
  - Confidence: MEDIUM — the check is small, but it has not been tested against the Phase 7 bounds.
  - Blind spot: Retired windows that ended before migration 0010 are unknown and not protected (already accepted in the plan).
- **Decision**: ACCEPTED — Fix A: keep the literal "latest opened or reactivated" rule and document it in the plan's Time rule (user decision 2026-12-09).

### F2 — Retire and reactivate views map a new exception outside the declared scope

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Scope Discipline
- **Location**: ledger/views.py:388, ledger/views.py:403
- **Detail**: Phase 6 is described as backend only, but `views.py` now catches `EntryTimeTooEarly` in `PlaceRetireView` and `PlaceReactivateView` and shows it as a message. Without this, a retire or reactivate in the same minute as the previous status event raises a 500. The change is minimal and benign, but it is outside the phase's declared file list.
- **Fix**: Keep the change, and note it as an adaptation in the Phase 6 block of the plan.
- **Decision**: FIXED — Fix now: change kept; adaptation recorded in the plan's Phase 6 Overview.

### F3 — Same-minute status events are refused when the time is left blank

- **Severity**: 🔍 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Safety & Quality
- **Location**: ledger/places.py:22
- **Detail**: With a blank time, `create_place`, `retire_place` and `reactivate_place` stamp the current minute. `_require_after_last_event` then refuses a status event in the same minute as the place's previous one, which is what the plan requires (strictly later). A saver who creates a place and retires it within one minute sees "The time must be later than the last status change of …".
- **Fix**: None now. The plan's strict rule is intended, and the Phase 10 time field lets the saver pick a later minute.
- **Decision**: SKIPPED — keep the plan's strict rule (user decision 2026-12-09).

### F4 — Pre-migration reactivations are not protected by the new bound

- **Severity**: 🔍 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Architecture
- **Location**: ledger/migrations/0010_place_status_events.py:9
- **Detail**: A place retired and then reactivated before 0010 gets only an `opened` event. Its earlier retired window is therefore not protected by the new bound. The migration comment and the plan's Migration Notes already say earlier reactivations are "unknown and not invented". The migration is correct for the plan as written. This note only records the gap.
- **Fix**: None. The limitation is already documented in the plan.
- **Decision**: SKIPPED — no fix needed. Production is safe too: migration 0006 wipes all ledger data before 0010, so no pre-0010 place history can exist there. The local mock data was pruned (user decision 2026-12-09); the protected admin account was kept.

- Automated gates at phase close, run in this session: 6.1 (18 tests) PASS, 6.2 (51 tests) PASS, 6.3 `makemigrations --check` no changes, break-check PASS (weakened bound → 3 failures, restored from index), 6.4 `scripts/verify.sh` `VERDICT: ALL GATES PASSED`.
- Manual 6.5: `migrate` applied 0010 on local MariaDB. The retired place stayed retired, and its status log holds `opened` and `retired`, confirmed by the user.
- Touched files match `git show --stat 5ce04d3`. `admin.py` is unchanged and `PlaceStatusEvent` is not admin-registered. The deletion order is transactions → goals → place events → places → user.
