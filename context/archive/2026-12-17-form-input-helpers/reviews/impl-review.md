<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Form input helpers + History summary rules (S-16)

- **Plan**: context/changes/form-input-helpers/plan.md
- **Scope**: Full plan (Phases 1–6 of 6)
- **Reviewed phases**: 1, 2, 3, 4, 5, 6
- **Date**: 2026-12-22
- **Verdict**: APPROVED
- **Findings**: 0 critical, 2 warnings, 5 observations

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| Plan Adherence | WARNING |
| Scope Discipline | WARNING |
| Safety & Quality | PASS |
| Architecture | PASS |
| Pattern Consistency | PASS |
| Success Criteria | PASS |

Evidence: `scripts/verify.sh` → `VERDICT: ALL GATES PASSED` (lint, typecheck, check, test, hooks-test). All plan grep
criteria pass (`include_earlier`, `onsubmit`, stale foundation wording, dead history.json link, `single_place` etc.,
S-12 `proposed`, `form-input-helpers` count 8). All Progress boxes are `[x]` and carry commit SHAs; manual items are
backed by the diff (kitchen-sink sample, tests, docs), no rubber-stamping found.

## Findings

### F1 — Roadmap S-16 text is stale after Phase 6

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: context/foundation/roadmap.md:107, :520-545 (S-16 Outcome and Risk), Backlog Handoff row (~:561)
- **Detail**: Risk says "a just-created goal with no money … drop out of the Goals summary". Phase 6 superseded that: under `Show places: All` an open goal with no place row now shows a `—` / `0.00` placeholder. Only the closed-goal case still drops out, and all non-`All` modes. The Handoff row still says "Planned (5 phases)" (the plan has 6). `Status: in-progress` while every step is done is probably intended until archive.
- **Fix**: Reword the Risk bullet (and Outcome if wanted) to mention the placeholder and its limits; change the Handoff note to "6 phases".
- **Decision**: FIXED — roadmap S-16 Outcome, Risk, At-a-glance row and Handoff note (6 phases) now describe the placeholder

### F2 — change.md note 2 omits the placeholder

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: context/changes/form-input-helpers/change.md (Notes, track 2)
- **Detail**: "a goal block or place row is listed only when there is something to list" is no longer exact: Phase 6 adds the placeholder row, and places are listed by existence, not by what they hold.
- **Fix**: Add the placeholder row (and the existence rule for places) to track 2.
- **Decision**: FIXED — change.md track 2 describes the placeholder and the existence rule

### F3 — Unrecorded extras: filter-grid reorder and unrelated Parked edits

- **Severity**: 💡 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Scope Discipline
- **Location**: ledger/templates/ledger/history.html, kitchen_sink.html (filter samples), components.css (~:165); context/foundation/roadmap.md `## Parked`
- **Detail**: The History filter grid order changed (goals before places, From/To pairs, then the three action filters). Not in the plan or frame and not pinned by tests; likely a request during a manual check. Roadmap Parked also gained "Permanent deletion of retired places", "Language switch", "Help button", "History download records its filter" and moved "Self-service signup" below the "very unlikely" divider; the plan only asked for "Paste splitting". Behaviour is harmless.
- **Fix**: Add a short addendum to plan.md recording both so the plan stays the source of truth.
- **Decision**: FIXED — recorded as an addendum in plan.md (also "six phases" in the Overview)

### F4 — Duplicate "—" constant

- **Severity**: 💡 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Pattern Consistency
- **Location**: ledger/history.py:43 (`NO_PLACE`) vs ledger/views.py (`NOT_APPLICABLE`)
- **Detail**: Same character, two constants; history.py cannot import views. They could drift.
- **Fix**: Have views.py import `NO_PLACE` from history (or keep both; the plan said "the page's NOT_APPLICABLE").
- **Decision**: FIXED — views.NOT_APPLICABLE = history.NO_PLACE

### F5 — Placeholder name `—` can collide with a real place in the JSON

- **Severity**: 💡 OBSERVATION
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Safety & Quality
- **Location**: ledger/history.py:254-258, `_day_json`
- **Detail**: The file writes `{"—": 0.00}` for the placeholder; a saver may name a real place `—`, and the file cannot tell them apart (same as the existing "Total" collision). Corner case.
- **Fix**: Note the ambiguity in history-summaries.md (no code change).
  - Strength: Zero code risk; matches how `Total` is already handled.
  - Tradeoff: Consumers of the file still cannot distinguish the cases.
  - Confidence: MED — depends on whether anything parses the file.
  - Blind spot: Whether place names are validated against `—`.
- **Decision**: ACCEPTED — ignored by the user (corner case, same as the existing "Total" collision)

### F6 — Two tests pin tag markup

- **Severity**: 💡 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Pattern Consistency
- **Location**: ledger/tests/test_home_movements.py (`_embedded_limits` regex on `<script id="money-limits" …>`), ledger/tests/test_history_http.py (`test_the_status_options_say_now_and_keep_their_values`, option regex)
- **Detail**: AGENTS.md says not to pin exact tag markup. Both are mild; a restyle that reorders attributes would break them.
- **Fix**: Parse the element by id with an HTML parser, and assert on `form.fields[...].choices` for the labels.
- **Decision**: FIXED — limits JSON is read with an HTML parser; status labels asserted on the form field choices

### F7 — forms.js has no automated coverage

- **Severity**: 💡 OBSERVATION
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Success Criteria
- **Location**: ledger/static/ledger/forms.js
- **Detail**: By decision (plan: server assertions plus a manual checklist) auto-advance, the guard and the hint logic have no automated test, so a regression would not fail `verify.sh`. Also, the guard leaves a form disabled after Stop or a failed request until reload or `pageshow`; no POST form returns a download today.
- **Fix**: Accept, and revisit with `/10x-e2e` if forms.js grows.
  - Strength: Matches the recorded decision; no new tooling.
  - Tradeoff: Regressions found only by hand.
  - Confidence: HIGH — decision is explicit in the plan.
  - Blind spot: How often forms.js changes.
- **Decision**: ACCEPTED — no code change (plan decision: server assertions plus a manual checklist; the no-timer guard stays)
