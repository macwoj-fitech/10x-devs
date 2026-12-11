<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Typed Times Everywhere, Goal Creation Time and Place Status Pages

- **Plan**: context/changes/user-defined-refactoring/plan.md
- **Scope**: Full plan (Phases 1–6 of 6)
- **Reviewed phases**: 1, 2, 3, 4, 5, 6
- **Date**: 2026-12-11
- **Verdict**: NEEDS ATTENTION
- **Findings**: 0 critical, 4 warnings, 6 observations

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| Plan Adherence | WARNING |
| Scope Discipline | WARNING |
| Safety & Quality | WARNING |
| Architecture | PASS |
| Pattern Consistency | WARNING |
| Success Criteria | WARNING |

Automated checks re-run: `scripts/verify.sh` → `VERDICT: ALL GATES PASSED`; `makemigrations --check --dry-run` → no changes; migration grep for `.delete()|DeleteModel|RemoveField|RunSQL|RunPython` → empty; no `style=` in templates.

## Findings

### F1 — Lookup rows have no defined order

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Safety & Quality
- **Location**: ledger/places.py:43 (`places_with_totals`)
- **Detail**: The `Sum` annotation makes Django drop `Meta.ordering` (`GROUP BY ledger_place.id`, no `ORDER BY`), so `places_on_date` and the lookup page list places in an undefined order. Plan Phase 5 requires "creation order". Tests asserting `['Cash','Bank']` pass only because MariaDB happens to return pk order. `goals_with_balances` already sets an explicit `order_by`.
- **Fix**: Add `.order_by('created_at', 'id')` (or the Place ordering field used for creation order) to the queryset in `places_with_totals`.
- **Decision**: PENDING

### F2 — "You have no places yet." shown for a past date before any place opened

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: ledger/views.py:345-349, ledger/templates/ledger/places_lookup.html:67
- **Detail**: `has_places = bool(on_date)`. The plan reserves "You have no places yet." for savers with no places at all, and "No places match this filter." for filtered-out rows. For a date before the first place was opened, a saver with places gets the "no places" message with a link to Add goal/place. Tests cover only the "no places ever" case (test_places_lookup.py:290).
- **Fix**: Compute `has_places` from the saver's places (any place exists), not from the places open on the selected date; add a test for a date before the first opening.
- **Decision**: PENDING

### F3 — Small plan drifts on the lookup and money pages

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: ledger/forms.py:294, ledger/templates/ledger/places_lookup.html:41 and :57, ledger/static/ledger/components.css:140
- **Detail**: (a) Interest/Fee time label is `Interest/fee date and time`; plan says `Interest or fee date and time`. (b) Lookup action column header reads `Retire`, plan says `Action`. (c) A non-zero-balance Retire is a `<button disabled>`, plan says a disabled `is-disabled` span. (d) New `.actions.is-spaced` CSS rule, while the plan says "Reuse existing classes only". No test pins any of these.
- **Fix**: Either align the code with the plan (label text, `Action` header, `is-disabled` span, reuse an existing layout class) or record the four deviations as a plan addendum.
- **Decision**: PENDING

### F4 — Progress 6.9 is checked although its post-deploy part is unverified

- **Severity**: ⚠️ WARNING
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Success Criteria
- **Location**: context/changes/user-defined-refactoring/plan.md (Progress 6.9, 6.5)
- **Detail**: 6.9 reads "tables dropped 2026-12-11 …; post-deploy `/healthz` and admin sign-in cannot be verified before the merge, so check them after the deploy" yet is `[x]`. The criterion text includes "after the deploy `/healthz` returns 200 and the admin signs in". Per the commit message the live login returns 500 until the new code deploys. 6.5 (operator accepts the reset) is `[x]` with no commit or evidence.
- **Fix A ⭐ Recommended**: Split 6.9 into "tables dropped" `[x]` and "post-deploy /healthz 200 + admin sign-in" `[ ]`, to be ticked after the deploy.
  - Strength: Progress stays an honest source of truth; `/10x-archive` will not archive before the live check.
  - Tradeoff: Plan stays not-fully-complete until after the merge and deploy.
  - Confidence: HIGH — the plan's own Progress convention keys on `[ ]`/`[x]`.
  - Blind spot: Progress step titles must not be renamed (see references/progress-format.md); adding a step may need a new number.
- **Fix B**: Leave as is and rely on the written caveat.
  - Strength: No edit needed.
  - Tradeoff: A checked box asserts something not yet observed.
  - Confidence: MEDIUM — depends on whether the caveat is read.
  - Blind spot: Whether anyone runs the post-deploy check at all.
- **Decision**: PENDING

### F5 — Interest remainder tie-break uses pk, fee uses (created_at, pk)

- **Severity**: 👁 OBSERVATION
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Architecture
- **Location**: ledger/goals.py:221, :299 vs :340
- **Detail**: Interest orders goals by `pk`, so a largest-balance tie goes to the lowest pk. Fee orders by `(created_at, pk)`. Creation times are now typed, so pk order and creation order can differ. AGENTS.md only says "the goal with the largest balance", so no rule is broken, but a test is named `test_tie_for_largest_gives_the_leftover_to_the_first_created_goal`, implying creation order.
- **Fix**: Order interest candidates by `(created_at, pk)` too and add a test with two tied goals whose creation order is the reverse of their pk order; or document pk as the tie-break in AGENTS.md and rename the test.
- **Decision**: PENDING

### F6 — Stale wording after the rework

- **Severity**: 👁 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Pattern Consistency
- **Location**: ledger/templates/ledger/kitchen_sink.html:41 and ledger/tests/test_kitchen_sink.py:66 ("Starting amount"); ledger/forms.py:42 ("Blank parts mean no time."); ledger/models.py comments "or the server's now"; AGENTS.md ("the Places page shows Retire disabled"); ledger/tests/test_goal_closing.py:48 ("server-set creation time")
- **Detail**: Leftovers of removed behaviour (starting amount, blank = now, the old Places page). Harmless at runtime, misleading to the next agent.
- **Fix**: Reword each (kitchen sink sample label and its test, docstring/comments, AGENTS.md "Places deposit lookup shows Retire disabled").
- **Decision**: PENDING

### F7 — Daylight-saving gaps and repeats are not handled in typed times

- **Severity**: 👁 OBSERVATION
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Safety & Quality
- **Location**: ledger/forms.py:74-86 (`DepositTimeField.compress`)
- **Detail**: A non-existent Warsaw time (2025-03-30 02:30) is silently stored as 03:30 local; an ambiguous time (2025-10-26 02:30) always resolves to the first occurrence, so the second can never be entered. No DST test for entry times or the lookup day length (23 h / 25 h). `polish_day_bounds` itself is correct. Behaviour predates this change but "every time is typed" makes it reachable from every form now.
- **Fix**: Reject non-existent local times with a field error and document the ambiguous-time rule; add day-boundary tests for the 23 h / 25 h days. Or accept and record it as a known limit.
- **Decision**: PENDING

### F8 — Roadmap edits beyond S-15's own row

- **Severity**: 👁 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Scope Discipline
- **Location**: context/foundation/roadmap.md (MS-02 anchor note, scope FR range, `updated`, S-15 status `in-progress`)
- **Detail**: The plan says roadmap status changes stay with `/10x-implement` and `/10x-archive`, and no restructuring is needed. Pointer notes and the FR range were extended; S-15 shows `in-progress` although all phases are done (expected until archive). Benign.
- **Fix**: Accept; mention the extra roadmap wording in the plan's epilogue or leave it.
- **Decision**: PENDING

### F9 — New tests pin markup and miss a few guards

- **Severity**: 👁 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Pattern Consistency
- **Location**: ledger/tests/test_places_http.py:231, test_kitchen_sink.py:77-79, test_home_interest.py:216 and :224, test_goal_creation.py:152, test_home_goals.py:96
- **Detail**: AGENTS.md says not to pin exact tag markup (`<button type="button" class="btn" disabled>`, `<th>…</th>`, `<form` counts). Also missing: admin gets 403 on `places_lookup`, `place_retire`, `place_reactivate` (only `goal_place_create` is covered, test_goal_isolation.py:98); no `enforce_csrf_checks` test on the new POST routes; no fee-specific back-dating test.
- **Fix**: Assert on text/order or `response.context`; add the admin-403 and CSRF cases next to `test_goal_isolation.py:98` and `test_saver_auth.py:289`.
- **Decision**: PENDING

### F10 — Same-minute deposit and withdrawal can overstate the largest balance

- **Severity**: 👁 OBSERVATION
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Plan Adherence
- **Location**: ledger/places.py:111-117, ledger/tests/test_places_lookup.py:72
- **Detail**: Rows replay by `(occurred_at, id)` with deposits first, so a same-minute deposit and withdrawal recorded together show a peak that never existed as an instant balance. The plan explicitly specifies "same-minute deposit and withdrawal replay deposit first", so this is as planned; flagged only because "largest balance" can overstate.
- **Fix**: Keep as planned; optionally note the rule in the PRD's lookup requirement.
- **Decision**: PENDING
