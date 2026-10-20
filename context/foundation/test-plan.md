# Test Plan

> Phased test rollout for this project. Strategy is frozen at the top
> (§1–§5); cookbook patterns at the bottom (§6) fill in as phases ship.
> Read before writing any new test.
>
> Refresh: re-run `/10x-test-plan --refresh` when stale (see §8).
>
> Last updated: 2026-10-15

## 1. Strategy

Tests follow three non-negotiable principles for this project:

1. **Cost × signal.** The cheapest test that gives a real signal for the
   risk wins. Do not promote to e2e because e2e "feels safer." Do not put a
   vision model on top of a deterministic visual diff that already catches
   the regression.
2. **User concerns are first-class evidence.** Risks anchored in "<the
   team is worried about X, and the failure would surface somewhere in
   <area>>" carry the same weight as PRD lines or hot-spot data.
3. **Risks are scenarios, not code locations.** This plan documents *what
   could fail* and *why we believe it's likely* — drawn from documents,
   interview, and codebase *signal* (churn, structure, test base). It does
   NOT claim to know which line owns the failure. That knowledge is
   produced by `/10x-research` during each rollout phase. If the plan and
   research disagree about where the failure lives, research is the
   ground truth.

Hot-spot scope used for likelihood weighting: `ledger/`, `money_allocation/`
(migrations, `context/`, `.github/`, `scripts/` excluded).

## 2. Risk Map

The top failure scenarios this project must protect against, ordered by
risk = impact × likelihood. Risks are failure scenarios in user / business
terms, not test names. The Source column cites the *evidence that surfaced
this risk* — never a specific file as "where the failure lives" (that is
research's job, see §1 principle #3).

| # | Risk (failure scenario)                                                                                             | Impact | Likelihood | Source (evidence — not anchor)                                                                                                             |
|---|----------------------------------------------------------------------------------------------------------------------|--------|------------|---------------------------------------------------------------------------------------------------------------------------------------------|
| 1 | A withdrawal or fee drives a goal balance negative, or a goal holding money is deleted                          | High   | High       | PRD Business Logic (withdrawals and fee splits never drive a goal negative); PRD FR-007 (only a zero-balance goal is deletable); interview Q3, Q4; hot-spot dir `ledger/` (47 commits/30d); hot-spot dir `ledger/tests/` (41 commits/30d) |
| 2 | An interest or fee split does not sum exactly to the entered amount, or a goal's share is off by a cent, so balances drift | High | Medium | PRD Business Logic (round down, remainder to largest balance); interview Q1; roadmap S-05 (north star, archived); archive `interest-capitalization-split` review F1; hot-spot dir `ledger/` (47 commits/30d) |
| 3 | A saver reads or changes another saver's goals or transactions by guessing an identifier or forging a form field   | High   | Medium     | PRD Access Control and NFR privacy; archive `goals-with-balances` review F5; hot-spot dir `ledger/` (47 commits/30d)                         |
| 4 | Admin can read saver balances or transactions, or a rotated admin account leaves an earlier privileged row active    | High   | Low        | PRD Access Control; archive `admin-credential-bootstrap` reviews F1, F5                                                                      |
| 5 | After a rejected submission the page shows pre-attempt balances, and the saver resubmits believing the first attempt went through | Medium | Medium | archive `deposits-and-withdrawals` review F2 (observed behaviour); hot-spot dir `ledger/` (47 commits/30d)                                    |
| 6 | A signed-out saver's back navigation shows the prior saver's pages                                                   | Medium | Low        | archive `saver-sign-in-and-password-change` review F6 (fixed; kept as a regression guard)                                                     |

Risk numbers are stable across refreshes: append new risks at the bottom;
never renumber.

### Risk Response Guidance

| Risk | What would prove protection | Must challenge | Context `/10x-research` must ground | Likely cheapest layer | Anti-pattern to avoid |
|------|-----------------------------|----------------|--------------------------------------|-----------------------|-----------------------|
| #1 | A withdrawal or fee that would take a goal below zero is refused, and every balance is unchanged afterwards. Deleting a goal with a non-zero balance is refused. Deleting a goal whose balance is zero succeeds, removes that goal's transactions, and leaves every other goal untouched. | "The happy-path withdrawal works, so the boundary works." "A zero balance is a refusal case for every money action, including deletion." | Every entry point that records a withdrawal or fee; how balances are read and locked inside the write; order of the refusal checks against the write; the delete-goal path and its transaction cascade; existing withdrawal-limit and deletion tests and what they leave uncovered. | unit for the pure rule; integration against MariaDB for the persisted outcome and the deletion cascade | Happy-path-only tests. Testing deletion only on a goal with no transactions, so the cascade is never exercised. Expected values recomputed with the same arithmetic under test. A run against SQLite. |
| #2 | For any entered amount and any set of goal balances, the shares sum exactly to the entered amount, each share rounds down, and the remainder goes to the goal with the largest balance at the moment of entry. | "Proportional splits make rounding negligible." "One goal proves the multi-goal case." | The split rule as implemented; how balances at entry time are read; tie-breaking when two goals share the largest balance (the PRD does not state a tie rule, so research must confirm the intended behaviour); the rejection rules for all-zero balances and fees above the total. | unit (pure money arithmetic; cheapest layer) | Implementation mirror: re-deriving expected shares with the same formula. Asserting only the sum and never the per-goal shares. Float arithmetic in expected values. |
| #3 | A signed-in saver who requests or submits another saver's goal or transaction, by guessing an identifier or altering a hidden form field, is refused and no data is disclosed or changed. | "Login required implies ownership checked." "The field is safe because the UI never shows it." | How the saver is bound to each read and write path; which views accept a client-supplied identifier; whether any form carries a field the server does not re-check; existing coverage of forged fields. | integration over HTTP with two savers | Testing only the owner's own path. Mocking the ownership check itself. Asserting a status code without checking that nothing changed. |
| #4 | The admin session cannot reach any saver's goals, balances, or transactions by any route. Rotating the admin credentials leaves no earlier privileged row active. | "Admin pages are restricted, so admin cannot see money." "The configured admin is the only admin." | Which routes the admin role can reach; how the admin account is created and reconciled from configuration at startup; the refusal to start without admin configuration. | integration over HTTP (admin session against saver data routes); startup check as integration | Checking only the saver-facing UI. Using an account that is both admin and saver. Testing rotation with a fresh database that never had a previous admin. |
| #5 | After a rejected deposit, withdrawal, or fee, the rendered balances equal the stored balances after the attempt, and the rejection message states that nothing was recorded. | "A rejected submission leaves balances unchanged, so the old page is accurate." "The saver will notice the error message." | The response path after a rejection; which values the rendered page reads and from where; whether the rejected write is fully rolled back before the page renders. | integration over HTTP: submit a rejected action, then render the page and read the balances from the response | Asserting only the form error. Asserting from an in-memory object instead of the rendered response. A test that passes because the page was never re-read. |
| #6 | After sign-out, going back to any saver page does not show the previous saver's data, and saver responses are not cacheable. | "A logged-out user is redirected, so no page can leak." "The browser always refetches." | Which saver responses set caching headers; how sign-out ends the session; which view or middleware applies the caching rule to each saver page. | integration over HTTP: response headers and the post-sign-out redirect | Testing the redirect only. Checking one saver page when several exist. Relying on a manual browser check. |

Challenger findings (dropped or reframed before writing):

- Deploy ordering across near-simultaneous merges: dropped from the risk map.
  It is an accepted archive risk and an observability concern, not a test
  risk. Listed in §7.
- Resource abuse (rate limits, costly loops): no PRD or archive evidence, so
  no row. Revisit at `--refresh` if evidence appears.
- Cross-engine parity (MariaDB, not SQLite): a stack constraint in §4, not a
  risk row.

## 3. Phased Rollout

Each row is a discrete rollout phase that will open its own change folder
via `/10x-new`. Status moves left-to-right through the values below; the
orchestrator updates Status as artifacts appear on disk.

| # | Phase name                 | Goal (one line)                                                                                                    | Risks covered | Test types        | Status      | Change folder |
|---|----------------------------|--------------------------------------------------------------------------------------------------------------------|---------------|-------------------|-------------|---------------|
| 1 | Money arithmetic guardrails | Prove interest shares always sum exactly to the entered amount under the rounding and tie rules; fee-path tests belong to S-06 `maintenance-fee-split` | #2            | unit + integration | implementing | context/changes/testing-money-arithmetic-guardrails/ |
| 2 | Balance boundaries         | Prove no balance goes negative, a goal holding money cannot be deleted while a zero-balance goal deletes cleanly, and a rejected action leaves stored and displayed balances consistent              | #1, #5        | integration       | not started | —             |
| 3 | Access boundaries          | Prove no saver reaches another saver's money, admin cannot read saver money, and signed-out pages are not cached   | #3, #4, #6    | integration       | not started | —             |

**Status vocabulary** (fixed — parser literals):

| Value          | Meaning                                                                          |
|----------------|----------------------------------------------------------------------------------|
| `not started`  | No change folder for this rollout phase yet.                                     |
| `change opened` | `context/changes/<id>/` exists with `change.md`; research not done.            |
| `researched`   | `research.md` exists in the change folder.                                       |
| `planned`      | `plan.md` exists with a `## Progress` section.                                   |
| `implementing` | Progress section has at least one `[x]` and at least one `[ ]`.                  |
| `complete`     | Progress section is fully `[x]`.                                                 |

Phase order: Phase 1 is the cheapest layer and covers the highest-impact
arithmetic rule, and it fixes the money fixtures that Phase 2 reuses. Phase 2
covers the High × High balance risk and the stale-page risk. Phase 3 covers
access, where the failure lives in the request-to-owner binding, so it needs
two real savers over HTTP. The AI-native layer is excluded: the money and
access rules are deterministic and cheap to test classically.

## 4. Stack

Test base: **sparse**. A custom test runner is configured
(`money_allocation/test_runner.py`), with about 14 test files, all in
`ledger/tests/`. Nothing exists under `money_allocation/`.

The classic test base for this project. AI-native tools (if any) carry a
`checked:` date so future readers can see which lines need re-verification.

| Layer              | Tool                                  | Version      | Notes                                                                                   |
|--------------------|---------------------------------------|--------------|-----------------------------------------------------------------------------------------|
| unit + integration | Django test runner (`manage.py test`) | Django 5.2.x (`>=5.2,<6.0`) | Custom runner uses a fast password hasher; keep it. Integration runs against MariaDB 10.5 only. |
| database           | MariaDB                               | 10.5.29      | Same engine and minor version as production. Never SQLite. Pinned in the compose file and CI. |
| lint + types       | ruff, mypy                            | per `pyproject.toml` | Already in CI. Not test tools, but they are the required floor.                  |
| e2e                | none yet                              | n/a          | Not planned in this rollout. See §6.3 and §7.                                            |
| API mocking        | none                                  | n/a          | Phase 3 uses the in-process HTTP client; there is no external HTTP edge in scope.       |
| (optional) AI-native | none                                | n/a          | Excluded (see §3). Re-evaluate only if a deterministic test cannot cover a risk.        |

**Stack grounding tools (current session):**
- Docs: none — no docs MCP (Context7 or similar) is exposed in this session; local manifests and configs used instead; checked: 2026-10-15
- Search: none — no search MCP (Exa.ai or similar) is exposed in this session; checked: 2026-10-15
- Runtime/browser: browser tools are exposed but not used — the access and cache rules are testable at the HTTP layer more cheaply; checked: 2026-10-15
- Provider/platform: GitHub (read-only tools) — could read CI run results for gate status; not used in this rollout; checked: 2026-10-15

Use docs MCPs for current framework/library APIs and setup details. Use
search MCPs for discovery or current status only, then prefer official docs
as the evidence. Do not use MCP docs/search to infer code failure anchors;
those belong in per-phase `/10x-research`.

## 5. Quality Gates

The full set of gates that must pass before a change reaches production.
"Required for §3 Phase <N>" means the gate is enforced once that rollout
phase lands; before that, the gate is `planned`.

| Gate                     | Where              | Required?                 | Catches                          |
|--------------------------|--------------------|---------------------------|----------------------------------|
| lint + typecheck         | local + CI         | required (wired today)    | syntactic / type drift           |
| unit + integration       | local + CI         | required after §3 Phase 1 | logic regressions                |
| access + balance boundary integration | local + CI | required after §3 Phase 3 | cross-saver access, stale balances, caching |

Every row corresponds to a gate that either **is** wired or **will be wired by a named rollout phase**.

## 6. Cookbook Patterns

How to add new tests in this project. Each sub-section is filled in once
the relevant rollout phase ships; before that, the sub-section reads
"TBD — see §3 Phase <N>."

### 6.1 Adding a unit test

- **Test location:** pure functions go in `ledger/tests/test_money.py` as `SimpleTestCase` (no database). DB-backed rules go in the matching service test file (e.g. `ledger/tests/test_interest.py`) as `TestCase`, which runs against MariaDB.
- **Naming:** `*Tests` classes with `test_` methods, one behaviour per method.
- **Reference test:** `SplitProportionallyTests.test_shares_sum_exactly_to_the_amount` in `ledger/tests/test_money.py`.
- **Run:** `scripts/test.sh <dotted.path>`, e.g. `scripts/test.sh ledger.tests.test_money`.

### 6.2 Adding an integration test

TBD — see §3 Phase 2.

### 6.3 Adding an e2e test

Not planned in this rollout (see §7). Revisit at `--refresh`.

### 6.4 Adding a test for a new saver or admin HTTP route

TBD — see §3 Phase 3.

### 6.5 Per-rollout-phase notes

(Optional. After each phase lands, `/10x-implement` appends a 2-3 line note
here capturing anything surprising the rollout phase taught.)

## 7. What We Deliberately Don't Test

Exclusions agreed during the rollout (Phase 2 interview, Q5). Future
contributors should respect these unless the underlying assumption changes.

- **Django admin built-in list pages (appearance and layout)** — the team
  barely uses them. Re-evaluate if admin list pages become a saver-facing or
  reporting surface. (Source: Phase 2 interview Q5.) This exclusion does not
  cover the admin access boundary in risk #4.
- **Deploy ordering across near-simultaneous merges** — an accepted archive
  risk, handled through observability, not a test. Re-evaluate if deploys
  start running unattended from multiple merges. (Source: archive
  `auto-deploy-on-merge` review F3, accepted; challenger pass.)
- **Static templates without logic** — no branching or data transformation
  to test. Re-evaluate once a template contains conditional money or access
  rendering. (Source: challenger pass; no interview answer.)

## 8. Freshness Ledger

- Strategy (§1–§5) last reviewed: 2026-10-15
- Stack versions last verified: 2026-10-15
- AI-native tool references last verified: n/a (no AI-native layer in this rollout)

Refresh (`/10x-test-plan --refresh`) when:

- a new top-3 risk surfaces from the roadmap or archive,
- a recommended tool's `checked:` date is older than three months,
- the project's tech stack changes (new framework, new test runner),
- §7 negative-space no longer matches what the team believes.
