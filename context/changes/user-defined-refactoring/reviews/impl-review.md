<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Typed Times Everywhere, Goal Creation Time and Place Status Pages

- **Plan**: context/changes/user-defined-refactoring/plan.md
- **Scope**: Full plan (Phases 1–6 of 6)
- **Reviewed phases**: 1, 2, 3, 4, 5, 6
- **Date**: 2026-12-11
- **Verdict**: NEEDS ATTENTION
- **Findings**: 0 critical, 6 warnings, 6 observations (F11 and F12 added by the user on 2026-12-11 after the first pass)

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
- **Decision**: FIXED — `.order_by('created_at', 'id')` added; test `test_places_are_listed_in_creation_order`

### F2 — "You have no places yet." shown for a past date before any place opened

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: ledger/views.py:345-349, ledger/templates/ledger/places_lookup.html:67
- **Detail**: `has_places = bool(on_date)`. The plan reserves "You have no places yet." for savers with no places at all, and "No places match this filter." for filtered-out rows. For a date before the first place was opened, a saver with places gets the "no places" message with a link to Add goal/place. Tests cover only the "no places ever" case (test_places_lookup.py:290).
- **Fix**: Compute `has_places` from the saver's places (any place exists), not from the places open on the selected date; add a test for a date before the first opening.
- **Decision**: FIXED — new `has_places(saver)` in `ledger/places.py`, used by the view; test `test_a_date_before_the_first_opening_is_not_told_there_are_no_places`

### F3 — Small plan drifts on the lookup and money pages

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: ledger/forms.py:294, ledger/templates/ledger/places_lookup.html:41 and :57, ledger/static/ledger/components.css:140
- **Detail**: (a) Interest/Fee time label is `Interest/fee date and time`; plan says `Interest or fee date and time`. (b) Lookup action column header reads `Retire`, plan says `Action`. (c) A non-zero-balance Retire is a `<button disabled>`, plan says a disabled `is-disabled` span. (d) New `.actions.is-spaced` CSS rule, while the plan says "Reuse existing classes only". No test pins any of these.
- **Fix**: Either align the code with the plan (label text, `Action` header, `is-disabled` span, reuse an existing layout class) or record the four deviations as a plan addendum.
- **Decision**: FIXED — recorded as "Addendum 2026-12-11" in plan.md; code unchanged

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
- **Decision**: ACCEPTED (Fix B) — Progress 6.9 stays `[x]`; the written caveat covers the post-deploy check

### F5 — Interest remainder tie-break uses pk, fee uses (created_at, pk)

- **Severity**: 👁 OBSERVATION
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Architecture
- **Location**: ledger/goals.py:221, :299 vs :340
- **Detail**: Interest orders goals by `pk`, so a largest-balance tie goes to the lowest pk. Fee orders by `(created_at, pk)`. Creation times are now typed, so pk order and creation order can differ. AGENTS.md only says "the goal with the largest balance", so no rule is broken, but a test is named `test_tie_for_largest_gives_the_leftover_to_the_first_created_goal`, implying creation order.
- **Fix**: Order interest candidates by `(created_at, pk)` too and add a test with two tied goals whose creation order is the reverse of their pk order; or document pk as the tie-break in AGENTS.md and rename the test.
- **Decision**: ACCEPTED — current behaviour kept, no change

### F6 — Stale wording after the rework

- **Severity**: 👁 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Pattern Consistency
- **Location**: ledger/templates/ledger/kitchen_sink.html:41 and ledger/tests/test_kitchen_sink.py:66 ("Starting amount"); ledger/forms.py:42 ("Blank parts mean no time."); ledger/models.py comments "or the server's now"; AGENTS.md ("the Places page shows Retire disabled"); ledger/tests/test_goal_closing.py:48 ("server-set creation time")
- **Detail**: Leftovers of removed behaviour (starting amount, blank = now, the old Places page). Harmless at runtime, misleading to the next agent.
- **Fix**: Reword each (kitchen sink sample label and its test, docstring/comments, AGENTS.md "Places deposit lookup shows Retire disabled").
- **Decision**: FIXED — kitchen sink label now "Creation date and time" (and its test), `DepositTimeField` docstring, `models.py` comments, `test_goal_closing.py` docstring, AGENTS.md line

### F7 — Daylight-saving gaps and repeats are not handled in typed times

- **Severity**: 👁 OBSERVATION
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Safety & Quality
- **Location**: ledger/forms.py:74-86 (`DepositTimeField.compress`)
- **Detail**: A non-existent Warsaw time (2025-03-30 02:30) is silently stored as 03:30 local; an ambiguous time (2025-10-26 02:30) always resolves to the first occurrence, so the second can never be entered. No DST test for entry times or the lookup day length (23 h / 25 h). `polish_day_bounds` itself is correct. Behaviour predates this change but "every time is typed" makes it reachable from every form now.
- **Fix**: Reject non-existent local times with a field error and document the ambiguous-time rule; add day-boundary tests for the 23 h / 25 h days. Or accept and record it as a known limit.
- **Decision**: ACCEPTED — daylight-saving handling stays as is, no change

### F8 — Roadmap edits beyond S-15's own row

- **Severity**: 👁 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Scope Discipline
- **Location**: context/foundation/roadmap.md (MS-02 anchor note, scope FR range, `updated`, S-15 status `in-progress`)
- **Detail**: The plan says roadmap status changes stay with `/10x-implement` and `/10x-archive`, and no restructuring is needed. Pointer notes and the FR range were extended; S-15 shows `in-progress` although all phases are done (expected until archive). Benign.
- **Fix**: Accept; mention the extra roadmap wording in the plan's epilogue or leave it.
- **Decision**: DISMISSED — ignored, no change

### F9 — New tests pin markup and miss a few guards

- **Severity**: 👁 OBSERVATION
- **Impact**: 🏃 LOW — quick decision; fix is obvious and narrowly scoped
- **Dimension**: Pattern Consistency
- **Location**: ledger/tests/test_places_http.py:231, test_kitchen_sink.py:77-79, test_home_interest.py:216 and :224, test_goal_creation.py:152, test_home_goals.py:96
- **Detail**: AGENTS.md says not to pin exact tag markup (`<button type="button" class="btn" disabled>`, `<th>…</th>`, `<form` counts). Also missing: admin gets 403 on `places_lookup`, `place_retire`, `place_reactivate` (only `goal_place_create` is covered, test_goal_isolation.py:98); no `enforce_csrf_checks` test on the new POST routes; no fee-specific back-dating test.
- **Fix**: Assert on text/order or `response.context`; add the admin-403 and CSRF cases next to `test_goal_isolation.py:98` and `test_saver_auth.py:289`.
- **Decision**: FIXED (partly) — the Retire-button assertion in `test_places_http.py` now checks `response.context['rows']`; new admin-403 test for `places_lookup`, `place_retire`, `place_reactivate` in `test_goal_isolation.py`. Skipped by choice: other markup pins, CSRF tests, fee back-dating test

### F10 — Same-minute deposit and withdrawal can overstate the largest balance

- **Severity**: 👁 OBSERVATION
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Plan Adherence
- **Location**: ledger/places.py:111-117, ledger/tests/test_places_lookup.py:72
- **Detail**: Rows replay by `(occurred_at, id)` with deposits first, so a same-minute deposit and withdrawal recorded together show a peak that never existed as an instant balance. The plan explicitly specifies "same-minute deposit and withdrawal replay deposit first", so this is as planned; flagged only because "largest balance" can overstate.
- **Fix**: Keep as planned; optionally note the rule in the PRD's lookup requirement.
- **Decision**: FIXED (with the user's rule, not the original Fix) — every time bound is now strict, at least one minute later (`checked_entry_time`, `close_goal`; place status already was), scopes unchanged; ties between unrelated scopes read back in `Transaction.id` order, documented in AGENTS.md, PRD and plan addendum; tests updated and `test_entries_in_one_scope_never_share_a_minute_and_stay_in_entry_order` added. The same-submission case goes away with F11 (one goal per submit).

### F11 — Deposit or withdraw table is inconsistent with the Add interest or fee table

- **Severity**: ⚠️ WARNING
- **Impact**: 🔬 HIGH — architectural stakes; think carefully before deciding
- **Dimension**: Pattern Consistency
- **Location**: ledger/templates/ledger/money.html:9-46, ledger/forms.py:23-30 and :168-245 (`MovementsForm`, `TOGGLE_AMOUNT`), ledger/views.py:87-95 and :238 (`MoneyChangeView`)
- **Detail**: Added by the user. On `/money/`, "Add interest or fee" is a single row (`Interest/Fee`, `Place`, `Amount` selects/inputs), while "Deposit or withdraw" renders one row per goal (`Goal`, `Balance`, `Deposit/Withdraw`, `Place`, `Amount`) with a `-` option and a JS toggle that disables the row's amount and place. The two cards read as different interaction models. The plan (Phase 3) kept the per-goal table and only removed the blank place option, so this is a design change, not drift. A per-goal row with `-` is not needed as an accident guard: an amount and a time must be typed anyway.
- **Fix**: Rebuild the Deposit or withdraw table as one row, like Interest/Fee: columns `Goal` (select of the saver's open goals, one at a time), `Deposit/Withdraw` (select with only `Deposit` and `Withdraw`, no `-`), `Place`, `Amount`, then the time field and Apply. Replace `MovementsForm` per-goal dynamic fields with fixed `goal`, `action`, `place`, `amount`, `occurred_at` fields (goal limited to the saver's open goals), drop `NO_MOVEMENT`, `TOGGLE_AMOUNT` and the `movement_rows` context, and make the movements view/`apply_movements` call take the single movement. Show each goal's balance in the goal option label (e.g. `Holiday — 120.00`) so the `Balance` column is not lost.
  - Strength: One interaction model on the page and a smaller form (no dynamic field names, no JS toggle, no "all rows `-`" error path); the saver-owned goal choice is validated by the same queryset check as places.
  - Tradeoff: A saver can no longer deposit into or withdraw from several goals in one submit with one shared time; `apply_movements` currently takes dicts of deposits and withdrawals for that, so its callers and about 23 assertions in `ledger/tests/test_home_movements.py` plus `test_movements.py` and the kitchen sink table rows need re-aiming. PRD wording for FR-010/FR-011 and AGENTS.md should be re-read for any "several goals in one action" claim.
  - Confidence: MEDIUM — the form and template change is mechanical, but how much of the multi-goal behaviour the service layer and PRD rely on has not been traced.
  - Blind spot: Whether `apply_movements` keeps its multi-goal signature (cheapest: pass one entry) or is narrowed; whether the home matrix or other callers use the multi-goal form fields.
- **Decision**: FIXED — `MovementsForm` is one row (`goal`, `action`, `place`, `amount`, `occurred_at`); the goal dropdown holds only the saver's open goals and shows each balance in its label (`Holiday (balance 12.50)`); `action` offers only Deposit and Withdraw (default Deposit); `NO_MOVEMENT`, `TOGGLE_AMOUNT`, `movement_rows`, the "all rows `-`" error and the amount/place disabling are gone. `apply_movements` keeps its dict signature (the form passes one entry), so the service layer and its tests are unchanged. `money.html`, the kitchen-sink samples, `test_home_movements.py`, `test_goal_isolation.py` and `test_goal_closing.py` were re-aimed; a foreign or missing goal id is now a `goal` field error.

### F12 — FROG VPS hostnames change: `frog03.mikr.us` stops working on 2026-12-14

- **Severity**: ⚠️ WARNING
- **Impact**: 🔎 MEDIUM — real tradeoff; pause to reason through it
- **Dimension**: Safety & Quality
- **Location**: GitHub secrets `DEPLOY_HOST` and `DEPLOY_KNOWN_HOSTS` (read by .github/workflows/deploy.yml:49-65); docs: .github/skills/vps-root-session/SKILL.md:3,12,39,46, context/changes/deployment/CD-setup.md:32,73-74, context/changes/deployment/local-to-vps-deploy-instruction.md:167,293,300-302,369,383, context/foundation/infrastructure.md (`frogNN.mikr.us/pma/`)
- **Detail**: Added by the user. Mikr.us e-mail (2026-12-11): `frog01/02/03.mikr.us` become `frog01/02/03.frogvps.dev`, ports unchanged, old names active until 2026-12-14. Not caused by this change, but it blocks the pending merge and the post-deploy check in Progress 6.9: the deploy job runs `ssh frog@$DEPLOY_HOST` with `StrictHostKeyChecking=yes` and a known_hosts line keyed by the host name from `ssh-keyscan frog03.mikr.us`, so after the old name is retired every auto-deploy fails, and changing only `DEPLOY_HOST` fails with a host-key lookup error until the known_hosts secret is regenerated. Both names currently resolve to the same IP (95.217.107.125, checked 2026-12-11). The public URL `frog03-20541.wykr.es` is a dynamic domain and updates automatically, so the app URL and the `/healthz` check need no change. The repo has no hard-coded host in code, settings or `.env`; `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS` name the public domain, not the SSH host.
- **Fix**: Do this before merging, in order: (1) from the laptop run `ssh-keyscan -p 10541 -t ed25519 frog03.frogvps.dev` and confirm its key matches the line already in `DEPLOY_KNOWN_HOSTS` (same key type and base64 key, only the host name differs), so you trust the same server and not just whatever answers on the new name; (2) set the secrets `gh secret set DEPLOY_HOST --body frog03.frogvps.dev` and replace `DEPLOY_KNOWN_HOSTS` with the new line (`gh secret set DEPLOY_KNOWN_HOSTS < new_known_hosts`; keep the old line too until 2026-12-14 only if you want a rollback window); `DEPLOY_PORT` stays 10541; (3) test with a `workflow_dispatch` redeploy of the current `main` commit and confirm `/healthz` returns 200; (4) update the laptop's `~/.ssh/config`/known_hosts and replace `frog03.mikr.us` with `frog03.frogvps.dev` in the files listed under Location (the skill's `description` front matter included), and `frogNN.mikr.us/pma/` with `frogNN.frogvps.dev/pma/` after checking the new phpMyAdmin URL; (5) leave archived plans and the `wykr.es` references untouched.
  - Strength: Keeps auto-deploy working past the cut-off with one secret change, no code change, and the key comparison keeps host-key pinning intact.
  - Tradeoff: Secrets are repository settings, so the change is outside git and has to be done by the repo owner (agents do not set secrets); between steps 2 and 3 a push to `main` would deploy with the new values, so verify first.
  - Confidence: HIGH — the workflow takes the host only from the two secrets, and both names resolve to the same address.
  - Blind spot: Not checked that the new name serves the same SSH host key on port 10541 or that `frog03.frogvps.dev/pma/` exists; the VPS-side CI key (`authorized_keys` forced command) is not host-name dependent but was not re-read.
- **Decision**: FIXED (docs and skill) on 2026-12-11. `.github/skills/vps-root-session/SKILL.md`, `context/changes/deployment/CD-setup.md`, `context/changes/deployment/local-to-vps-deploy-instruction.md` (plus a note that the known-hosts line is keyed by host name) and `context/foundation/infrastructure.md` now use `frog03.frogvps.dev` / `frogvps.dev`. Archived plans, `deployment-plan.md` history and `wykr.es` references were left alone. Checked with `ssh-keyscan`: `frog03.frogvps.dev:10541` and `frog03.mikr.us:10541` serve the same ed25519 key, so the blind spot is closed. Still for the repo owner before 14 Dec: update the `DEPLOY_HOST` and `DEPLOY_KNOWN_HOSTS` secrets (new line from `ssh-keyscan -p 10541 -t ed25519 frog03.frogvps.dev`), then run a `workflow_dispatch` redeploy and check `/healthz`.
