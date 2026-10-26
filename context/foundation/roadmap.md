---
project: "10x money allocation"
version: 1
status: draft
created: 2026-09-29
updated: 2026-10-26
prd_version: 1
main_goal: speed
top_blocker: capacity
milestone_id: first-usable-ledger
milestone_seq: 1
milestone_status: open
---

# Roadmap: 10x money allocation

> Derived from `context/foundation/prd.md` (v1) and `context/changes/deployment/deployment-plan.md`,
> plus an auto-researched codebase baseline (2026-09-29).
> Edit-in-place; archive when superseded.
> Slices below are listed in dependency order. The "At a glance" table is the index.

## Milestone

**M-1: First usable ledger** (`first-usable-ledger`) — Status: open

- **Intent:** A saver handed credentials by the admin can run the entire spreadsheet-replacement
  loop on the live server — sign in, name goals, move money in and out, and record the bank's
  interest and fees so they land on each goal in proportion to its balance. The milestone proves
  the one thing the product exists for: a single pooled account behaving like separate per-goal
  accounts.
- **Source materials:** `context/foundation/prd.md` (v1) — the source of every saver- and
  admin-facing slice; `context/changes/deployment/deployment-plan.md` and
  `context/foundation/infrastructure.md` — constraints, running-runway evidence, and the one
  delivery-automation anchor below.
- **Done when:** every `F-NN` and `S-NN` below is `done`, and the PRD's primary Success Criterion
  runs end-to-end against `https://frog03-20541.wykr.es` in one session.
- **Scope anchors:** FR-001 through FR-013 (all must-have) and US-01, plus one anchor distilled
  from the deployment sources:
  - MS-01: Promote the validated manual SSH deploy to an automated deploy on merge to `main`,
    gated on the CI test and type/lint run — `deployment-plan.md` "Phase 2",
    `infrastructure.md` "Getting Started → Phase 2 — promote to CD".

## Vision recap

A saver keeps every goal's money in one interest-bearing account, so the account shows a single
balance while the money is mentally committed to several goals. Today that allocation lives in a
spreadsheet, and monthly interest capitalization silently invalidates it. Existing budgeting tools
track income and spending, not savings envelopes carved out of one pooled balance — and the part
none of them automates is distributing interest and maintenance fees across goals in proportion to
each goal's balance at the moment the event lands.

## North star

**S-05: Saver records an interest capitalization and sees it split proportionally across goals** —
it is the only behaviour in the PRD that no existing tool provides, so nothing else in this
milestone matters if it does not work.

> "North star" here means the smallest end-to-end slice whose successful delivery would prove the
> core product hypothesis — the single claim the product is betting on, namely that a proportional
> split makes one pooled account behave like separate per-goal accounts. It is placed as early as
> its Prerequisites allow, ahead of slices that could otherwise run first.

## At a glance

| ID   | Change ID                          | Outcome (user can …)                                                           | Prerequisites     | PRD refs                        | Status   |
| ---- | ---------------------------------- | ------------------------------------------------------------------------------ | ----------------- | ------------------------------- | -------- |
| F-01 | `ledger-app-foundation`            | (foundation) ledger app exists with money-as-minor-units and type/lint gates    | —                 | Business Logic, NFR §durability | done        |
| F-02 | `admin-credential-bootstrap`       | (foundation) admin identity comes from operator config or the app refuses to boot | —               | Access Control, NFR §admin-credential | done |
| S-01 | `admin-creates-saver-account`      | Admin creates a saver account with a username and an initial password           | F-02              | FR-001                          | done |
| S-02 | `saver-sign-in-and-password-change`| Saver signs in, signs out, and changes their own password                       | S-01              | FR-002, FR-003                  | done |
| S-03 | `goals-with-balances`              | Saver creates a goal and sees every goal's balance plus the total               | F-01, S-02        | FR-006, FR-008, NFR §privacy    | done |
| S-04 | `deposits-and-withdrawals`         | Saver records a deposit into, or a withdrawal from, one chosen goal             | S-03              | FR-010, FR-011                  | done |
| S-05 | `interest-capitalization-split`    | Saver records an interest capitalization and sees it split across goals         | S-04              | US-01, FR-012                   | done        |
| S-06 | `maintenance-fee-split`            | Saver records a maintenance fee and sees it deducted across goals               | S-05              | FR-013                          | done |
| S-07 | `goal-transaction-history`         | Saver sees one goal's history in order and creates goals from a separate page   | S-04              | FR-009                          | proposed |
| S-08 | `delete-empty-goal`                | Saver deletes a goal whose balance is zero                                      | S-03              | FR-007                          | done        |
| S-09 | `admin-user-list-and-deletion`     | Admin lists usernames and deletes a saver with all their goals and transactions | F-02, S-01, S-04  | FR-004, FR-005                  | done |
| S-10 | `auto-deploy-on-merge`             | Operator merges to `main` and the live server updates without an SSH session    | F-01              | MS-01                           | done |

## Streams

Navigation aid — groups items that share a Prerequisites chain. Canonical ordering still lives in
the dependency graph below; this table is the proposed reading order across parallel tracks.

| Stream | Theme                             | Chain                                              | Note                                                                                                              |
| ------ | --------------------------------- | -------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| A      | Identity & access                 | `F-02` → `S-01` → `S-02` → `S-09`                  | The only path to a real saver account, so it gates Stream B. `S-09` also waits on `S-04` from Stream B.            |
| B      | Ledger core & the proportional split | `F-01` → `S-03` → `S-04` → `S-05` → `S-06`      | Holds the north star. `F-01` can start immediately, in parallel with all of Stream A; `S-03` joins after `S-02`.   |
| C      | Per-goal history                  | `S-07`                                             | Branches off `S-04`. Also moves goal creation off the home page, so it edits the home view and template and is no longer read-only. |
| D      | Goal cleanup                      | `S-08`                                             | Branches off `S-03`; the smallest independent slice and the easiest thing to park if `speed` starts to bite.        |
| E      | Delivery automation               | `S-10`                                             | Branches off `F-01`'s CI gate; touches no ledger code, so it never contends with Streams B–D.                       |

## Baseline

What's already in place in the codebase as of `2026-09-29` (auto-researched + user-confirmed).
Foundations below assume these are present and do NOT re-scaffold them.

- **Frontend:** absent — no templates, no `.html` anywhere, `TEMPLATES['DIRS']` empty, no
  `package.json`. The only UI is `django.contrib.admin`'s own.
- **Backend / API:** partial — Django 5.2 project wired and booting; zero first-party apps in
  `INSTALLED_APPS`; one view total, `money_allocation/views.py::healthz`.
- **Data:** partial — MariaDB 10.5 engine configured with no SQLite branch and migrations applying
  cleanly, but zero domain models and zero first-party migrations.
- **Auth:** partial — `django.contrib.auth` with Session/Auth middleware and password validators
  active; no login/logout/password-change URLs wired, no custom `User`, no ownership-check code,
  no admin-role concept beyond `is_superuser`.
- **Deploy / infra:** present — live at `https://frog03-20541.wykr.es` under OpenRC
  `supervise-daemon` + gunicorn + WhiteNoise, TLS terminated by the shared proxy;
  `.github/workflows/tests.yml` runs `migrate`, `test` and `check --deploy` against a
  `mariadb:10.5` service container. Deploys are still manual over SSH by deliberate choice.
- **Observability:** partial — `/healthz` performs a real `SELECT 1` and returns 200/503; no
  `LOGGING` dict, no error tracking, no metrics.

Gap worth naming: `tech-stack.md` records "type hints everywhere + mypy in CI" as a project
convention, but `pyproject.toml` configures no mypy, ruff or formatter. F-01 closes this.

## Foundations

### F-01: Ledger app with money-as-minor-units and enforced type/lint gates

- **Outcome:** (foundation) a first-party Django app exists and is installed, amounts are
  represented as integer minor units with a single shared conversion boundary, and mypy plus a
  linter run in CI beside the existing MariaDB test job.
- **Change ID:** `ledger-app-foundation`
- **PRD refs:** Business Logic (§ "currency-agnostic whole minor units with two decimal places of
  presentation"), NFR § "No recorded transaction is lost once the saver has seen it confirmed"
- **Unlocks:** S-03, S-04, S-05, S-06, S-07, S-08 — every slice that writes money. Also creates the
  verification path (type + lint gate on money code) that S-05's exact-sum guarantee relies on, and
  that S-10 gates the automated deploy on.
- **Prerequisites:** —
- **Parallel with:** F-02, S-01, S-02
- **Blockers:** —
- **Unknowns:**
  - Does the type/lint gate cover only the new app, or the whole repo including the existing
    project package? — Answered: whole repo at default strictness, strict only on `ledger.money`.
- **Risk:** Sequenced first because every later slice writes money, and retrofitting the integer
  representation after the first model exists means rewriting the arithmetic the split depends on.
  The risk is the opposite direction: a repo-wide type/lint gate turns into a scope sink under a
  three-week budget — keep the enforcement scoped to the new app.
- **Status:** done

### F-02: Admin identity supplied by the operator, or the app refuses to start

- **Outcome:** (foundation) the admin username and password arrive from startup configuration, the
  app refuses to boot when they are absent, the configured username is reserved so no saver can
  take it, and the admin account cannot be deleted.
- **Change ID:** `admin-credential-bootstrap`
- **PRD refs:** Access Control (§ "supplied by the operator at startup … the product refuses to
  start"), NFR § "never falls back to a default or built-in admin password"
- **Unlocks:** S-01 and S-09 — there is no other route to a first account, since the PRD removes
  self-service signup entirely. Also reduces the unknown "where does the first credential come
  from", which would otherwise block every saver-facing slice.
- **Prerequisites:** —
- **Parallel with:** F-01
- **Blockers:** —
- **Unknowns:** —
- **Risk:** Small, independent and env-shaped, so it can run alongside F-01 — the existing settings
  module already reads `os.environ` and nothing else, so this follows an established pattern.
  **Decided: the admin reuses Django's built-in admin site.** That turns the PRD's privacy
  guardrail into an active obligation rather than a default, because the built-in admin exposes any
  model registered with it — so `Goal` and `Transaction` must never be registered, and that
  constraint has to hold when those models are written in S-03 and S-04, not only here.
- **Status:** done

## Slices

### S-01: Admin creates a saver account

- **Outcome:** Admin creates a saver account by supplying a unique username and an initial password.
- **Change ID:** `admin-creates-saver-account`
- **PRD refs:** FR-001
- **Prerequisites:** F-02
- **Parallel with:** F-01
- **Blockers:** —
- **Unknowns:**
  - Is the reserved-admin-username rule enforced at creation time, at sign-in, or both? — Owner:
    user. Block: no.
- **Risk:** The first slice that produces a real account, so everything saver-facing waits on it.
  What makes it unforgiving rather than routine: the PRD has no password-reset path at all, so an
  account whose initial password is set wrong is unrecoverable by design and must be deleted and
  recreated.
- **Status:** done

### S-02: Saver signs in, signs out, and changes their own password

- **Outcome:** Saver signs in with their username and password, signs out, and changes their own
  password.
- **Change ID:** `saver-sign-in-and-password-change`
- **PRD refs:** FR-002, FR-003
- **Prerequisites:** S-01
- **Parallel with:** F-01
- **Blockers:** —
- **Unknowns:** —
- **Risk:** Placed before any ledger work because every later slice's ownership check is meaningless
  without a session to check against. Password change ships with sign-in rather than later because
  it is the only thing that stops the admin-issued initial password from staying a permanent route
  into the saver's ledger. The real work is not the auth logic — Django supplies it — but the first
  HTML layout in a repository that currently has none.
- **Status:** done

### S-03: Saver creates a goal and sees balances and the total

- **Outcome:** Saver creates a goal with a name and an optional starting amount, and sees every
  goal's current balance plus the total across all goals.
- **Change ID:** `goals-with-balances`
- **PRD refs:** FR-006, FR-008, NFR § "never visible to any other account, including the admin"
- **Prerequisites:** F-01, S-02
- **Parallel with:** —
- **Blockers:** —
- **Unknowns:**
  - Is a goal's balance stored on the row and updated on each write, or recomputed from its
    transactions on read? Shape-notes says that at a hundred times the expected scale "only the cost
    of recomputing balances from the full transaction log grows", which reads as recompute. —
    Owner: user. Block: no.
- **Risk:** Introduces the goal and the transaction record together, because FR-006 requires a
  non-zero starting amount to be recorded as the goal's first deposit — a bare opening balance would
  be money the ledger cannot explain. Two things are easy to defer and shouldn't be: the zero-goal
  empty state is first-class here (the PRD dropped the forced-first-goal requirement), and this is
  the first slice where cross-saver isolation is enforceable, so the ownership check belongs in this
  slice rather than being bolted on once several read surfaces exist. One consequence follows from
  F-02's decision to reuse Django's built-in admin site: the goal and transaction models must not be
  registered there, or the admin gains precisely the visibility the PRD forbids.
- **Status:** done

### S-04: Saver records a deposit or a withdrawal

- **Outcome:** Saver records a deposit against a chosen goal, or a withdrawal from a chosen goal up
  to that goal's current balance.
- **Change ID:** `deposits-and-withdrawals`
- **PRD refs:** FR-010, FR-011
- **Prerequisites:** S-03
- **Parallel with:** S-08
- **Blockers:** —
- **Unknowns:** —
- **Risk:** The first slice that enforces the non-negative guardrail, and the first place it can be
  broken: reading a goal's balance and writing the withdrawal in separate transactions lets two
  concurrent entries both pass the cap. This has to be correct on MariaDB under `REPEATABLE-READ`,
  which is the engine local, CI and production all run — there is no SQLite path where it would
  behave differently and hide the defect.
- **Status:** done

### S-05: Saver records an interest capitalization split across goals ★ north star

- **Outcome:** Saver records an interest capitalization for the amount their bank paid, and each
  goal's balance increases in proportion to that goal's balance at the moment the entry was recorded.
- **Change ID:** `interest-capitalization-split`
- **PRD refs:** US-01, FR-012
- **Prerequisites:** S-04
- **Parallel with:** S-07, S-08
- **Blockers:** —
- **Unknowns:**
  - Does the entry produce one ledger row per affected goal, or one account-level row with per-goal
    children? FR-012's acceptance criterion requires each affected goal's history to show the entry,
    which S-07 then renders. — Owner: user. Block: no.
- **Risk:** Sequenced immediately after S-04 — as early as its Prerequisites allow — because it is
  the behaviour the whole product exists for, and a product that gets this wrong is worth less than
  the spreadsheet it replaces. Three details carry the risk: each share rounds down with the
  remainder going to the largest balance so the shares sum exactly to the amount entered, the entry
  is rejected outright when every goal balance is zero, and the split resolves against balances at
  entry time rather than any later state. A floating-point value anywhere in this path corrupts
  balances silently rather than failing loudly.
- **Status:** done

### S-06: Saver records a maintenance fee deducted across goals

- **Outcome:** Saver records an account maintenance fee, deducted from all goals in proportion to
  each goal's balance at the moment of entry.
- **Change ID:** `maintenance-fee-split`
- **PRD refs:** FR-013
- **Prerequisites:** S-05
- **Parallel with:** S-07, S-08, S-09
- **Blockers:** —
- **Unknowns:** —
- **Risk:** Deliberately sequenced after S-05 rather than merged into it: the PRD keeps them as two
  user-facing actions over one shared rule, so building the rule once and exercising it twice is the
  cheaper order under a `speed` bias. What S-05 does not teach, and is therefore easy to miss here,
  is the extra rejection case — a fee larger than the total across all goals must be refused, never
  clamped, because clamping would drive a goal below zero.
- **Status:** done

### S-07: Saver sees a goal's history and creates goals from a separate page

- **Outcome:** Saver sees a goal's transactions in chronological order, and creates new goals from a
  dedicated create-goal page instead of the home page.
- **Change ID:** `goal-transaction-history`
- **PRD refs:** FR-009
- **Prerequisites:** S-04
- **Parallel with:** S-08, S-09; S-06 only with a conflict plan for the home page (see Risk)
- **Blockers:** —
- **Unknowns:** —
- **Risk:** Branches off S-04 and touches nothing the fee split writes, so it is a safe slice to hand
  to a second agent run alongside S-08 and S-09 — which is the main lever against the recorded
  capacity blocker. Expect the history to read noisier than deposits alone would suggest, since
  interest and fee entries fan out across every goal; the PRD accepted that explicitly rather than
  filtering it. The create-goal move is the coupling: `HomeView` loses its POST handler and
  `home.html` swaps the inline form for an "Add goal" link to a new page. That edits the same view
  and template that S-06 changes, so do not run S-06 concurrently without agreeing which slice
  merges first. The archived `goals-with-balances` and `delete-empty-goal` records keep describing
  the home-page form and stay unchanged.
- **Status:** proposed

### S-08: Saver deletes a goal whose balance is zero

- **Outcome:** Saver deletes a goal whose balance is zero.
- **Change ID:** `delete-empty-goal`
- **PRD refs:** FR-007
- **Prerequisites:** S-03
- **Parallel with:** S-04, S-05, S-06, S-07, S-09
- **Blockers:** —
- **Unknowns:** —
- **Risk:** The smallest independent slice in the milestone and the first candidate to park if the
  three-week budget tightens. Worth stating because it is not obvious: deleting a goal discards
  transaction history that the ledger otherwise never loses, so this is the one sanctioned exception
  to the append-only rule and the zero-balance precondition is what bounds it.
- **Status:** done

### S-09: Admin lists usernames and deletes a saver account

- **Outcome:** Admin views the list of usernames and deletes a user account together with its goals
  and transactions.
- **Change ID:** `admin-user-list-and-deletion`
- **PRD refs:** FR-004, FR-005
- **Prerequisites:** F-02, S-01, S-04
- **Parallel with:** S-05, S-06, S-07, S-08
- **Blockers:** —
- **Unknowns:** resolved in planning; none block.
  - Deletion is hard, not soft: one database transaction, final, no undo and no audit record.
  - Admin-name rotation is unchanged: the privileged admin row never owns goals, so the
    `ProtectedError` path in `sync_admin_account` is not reached. If that ever changes, it
    fails loudly, which is accepted.
  - The admin delete confirmation is pk-only: goal counts and goal primary keys, no names,
    balances or transaction details.
- **Risk:** Sequenced after the ledger models exist because FR-005 deletes a saver together with
  their goals and transactions, so there is nothing to cascade before S-04. The action is
  irreversible with no export and no undo — the PRD flags this as the widest part of the admin role
  and accepts it — so the cascade must be chosen deliberately rather than inherited from a default,
  and the listing must expose usernames only, never a route into a saver's ledger.
- **Status:** done

### S-10: Merging to `main` deploys to the live server

- **Outcome:** Operator merges to `main` and the change reaches `https://frog03-20541.wykr.es`
  without an SSH session, gated on the test and type/lint run; re-running the same workflow against
  an older commit is the rollback.
- **Change ID:** `auto-deploy-on-merge`
- **PRD refs:** MS-01 (charter anchor distilled from `deployment-plan.md` "Phase 2" and
  `infrastructure.md` "Getting Started → Phase 2")
- **Prerequisites:** F-01
- **Parallel with:** F-02, S-01, S-02, S-03, S-04, S-05, S-06, S-07, S-08, S-09
- **Blockers:** —
- **Unknowns:**
  - Does the workflow keep the `workflow_dispatch` `ref` input that `infrastructure.md` specifies as
    the rollback mechanism, or is rollback left manual? — Owner: user. Block: no.
- **Risk:** The only operator-facing slice in the milestone rather than a saver-facing one, and the
  only item tracing to `MS-01` instead of an FR — kept as a slice, not a Foundation, because nothing
  downstream waits on it. It depends on F-01 because `infrastructure.md` specifies the deploy step be
  gated on tests plus mypy/ruff, and those gates do not exist until F-01 lands. Sequenced last
  deliberately: under a `capacity` blocker, automating a deploy path that already works by hand
  competes directly with the slices that prove the product. The real hazard is the one
  `infrastructure.md` already names — the pipeline only ever migrates forward and must never attempt
  to auto-reverse a migration, since there is no staging server to catch a destructive one.
- **Status:** done

## Backlog Handoff

| Roadmap ID | Change ID                           | Suggested issue title                                              | Ready for `/10x-plan` | Notes                                                |
| ---------- | ----------------------------------- | ------------------------------------------------------------------ | --------------------- | ---------------------------------------------------- |
| F-01       | `ledger-app-foundation`             | Create ledger app with integer-minor-unit money and CI type/lint gates | yes                | Run `/10x-plan ledger-app-foundation`                |
| F-02       | `admin-credential-bootstrap`        | Admin credential from startup config; refuse to boot without it     | yes                   | Run `/10x-plan admin-credential-bootstrap`; parallel with F-01 |
| S-01       | `admin-creates-saver-account`       | Admin creates a saver account with username and initial password    | no                    | Waits on F-02                                         |
| S-02       | `saver-sign-in-and-password-change` | Saver sign-in, sign-out and self-service password change            | no                    | Waits on S-01; brings the first HTML layout           |
| S-03       | `goals-with-balances`               | Saver creates goals and sees balances plus total                    | no                    | Waits on F-01 and S-02                                |
| S-04       | `deposits-and-withdrawals`          | Saver records deposits and withdrawals against a goal               | no                    | Waits on S-03                                         |
| S-05       | `interest-capitalization-split`     | Interest capitalization split proportionally across goals           | no                    | North star; waits on S-04                             |
| S-06       | `maintenance-fee-split`             | Maintenance fee deducted proportionally across goals                | no                    | Waits on S-05                                         |
| S-07       | `goal-transaction-history`          | Chronological transaction history for one goal; create-goal page    | no                    | Waits on S-04; conflicts with S-06 on the home page    |
| S-08       | `delete-empty-goal`                 | Delete a goal whose balance is zero                                 | no                    | Waits on S-03; smallest independent slice             |
| S-09       | `admin-user-list-and-deletion`      | Admin lists usernames and deletes a saver with all their data       | no                    | Waits on F-02, S-01, S-04                             |
| S-10       | `auto-deploy-on-merge`              | Auto-deploy to FROG on merge to main, gated on CI                   | no                    | Waits on F-01; operator-facing, traces to MS-01       |

## Open Roadmap Questions

1. **Is the admin role larger than the product needs?** — Resolved during shaping and carried here
   unchanged: yes, and accepted, because the hosted deployment holds mocked demo data. Owner: user.
   Block: none.
2. **What is the account-recovery story?** — Resolved during shaping: there is none. A forgotten
   password leaves the ledger unrecoverable; the only remedy is admin deletion and re-creation.
   Owner: user. Block: none.
3. **Which user stories cover the remaining functional requirements?** — Still open. Only US-01 has
   a Given/When/Then; FR-001 through FR-011 and FR-013 have no story and therefore no stated
   acceptance bar. Each slice can still be planned from its FR text, so nothing is gated, but the
   acceptance criteria for account creation, sign-in, goal lifecycle, deposits, withdrawals and fees
   will be written at plan time rather than read from the PRD. Owner: user. Block: none (affects
   S-01 through S-04 and S-06 through S-09).
4. **Does the admin's interface reuse Django's built-in admin site?** — **Resolved 2026-09-29: yes,
   reuse it.** The consequence is recorded in F-02 and propagated to S-03: the built-in admin exposes
   any model registered with it, so the goal and transaction models must stay unregistered for the
   PRD's privacy guardrail to hold. Replacing it with a purpose-built console is parked (see
   Parked) as the next thing to pick up after the two saver-side items. Owner: user. Block: none.

## Parked

Ordered: the first entries are the ones to pick up if the budget turns out to allow more than the
milestone requires. Most entries are PRD non-goals or deliberate deployment decisions; unparking a
PRD non-goal means revising the PRD first.

- **Saver deletes their own account, without an admin** — Why parked: PRD FR-005 keeps account
  deletion admin-only and calls self-service deletion out of MVP scope. When picked up, it would
  remove the saver together with all their goals and transactions regardless of balance, the same
  cascade as admin deletion (S-09), behind its own confirmation step because the deletion is final.
  **First thing to pick up if time allows.**
- **Reset a forgotten password by email** — Why parked: PRD §Non-Goals rules out any password reset
  and any email, and AGENTS.md tells agents not to add either. Unparking it means revising those PRD
  sections first. The "Password reset or recovery" and "Email of any kind" entries below are the same
  non-goal and would be unparked together with this one. **Second thing to pick up if time allows.**
- **Purpose-built admin console, replacing Django's built-in admin site** — Why parked: F-02 decided
  to reuse the built-in admin for now, which makes the PRD's "admin never sees saver data" guardrail
  depend on remembering not to register the goal and transaction models. A purpose-built console
  would make that boundary structural instead of a convention. **Next to pick up after the two above.**
- **Self-service signup** — Why parked: PRD §Non-Goals; the population is closed and known, so an
  open registration form adds only an abuse surface.
- **Password reset or recovery, self-service or admin-triggered** — Why parked: PRD §Non-Goals;
  dropped during shaping and re-confirmed when account creation moved to the admin.
- **Editing or deleting past deposits and withdrawals** — Why parked: PRD §Non-Goals; history is
  append-only and a mistake is corrected with a new entry.
- **Saver-supplied or back-dated transaction dates** — Why parked: PRD §Non-Goals; back-dating could
  retroactively change a split that already happened.
- **Charts, summaries, reports and exports** — Why parked: PRD §Non-Goals.
- **Email of any kind** — Why parked: PRD §Non-Goals; consistent with having no password-reset path.
- **Interest computed from a rate** — Why parked: PRD §Non-Goals; the saver types the amount the bank
  actually paid.
- **Multiple currencies** — Why parked: PRD §Non-Goals; amounts are currency-agnostic minor units.
- **Shared or joint goals between savers** — Why parked: PRD §Non-Goals.
- **Goal target amounts, deadlines and on-track projections** — Why parked: PRD §Non-Goals; a goal
  is a name and a balance, not a plan.
- **Mobile-optimized interface** — Why parked: PRD §Non-Goals; the quality target is mainstream
  desktop browsers only.
- **HSTS and HTTPS redirect (`security.W004` / `W008`)** — Why parked: both were consciously accepted
  during deployment — the `wykr.es` domain is shared, and the app is reachable over plaintext on its
  raw port, which makes trusting a forwarded-protocol header unsafe.
- **Single-user local mode with no accounts and no admin** — Why parked: anticipated in shape-notes
  as the intended real-world shape, but it removes the access-control model this milestone builds.

## Milestone History

(Append-only. Empty on the first milestone.)

## Done

- **F-02: (foundation) admin identity comes from operator config or the app refuses to boot** — Archived 2026-10-01 → `context/archive/2026-09-30-admin-credential-bootstrap/`. Lesson: —.
- **F-01: (foundation) ledger app exists with money-as-minor-units and type/lint gates** — Archived 2026-10-01 → `context/archive/2026-10-01-ledger-app-foundation/`. Lesson: —.
- **S-01: Admin creates a saver account by supplying a unique username and an initial password.** — Archived 2026-10-02 → `context/archive/2026-10-02-admin-creates-saver-account/`. Lesson: —.
- **S-10: Operator merges to `main` and the change reaches `https://frog03-20541.wykr.es` without an SSH session, gated on the test and type/lint run; re-running the same workflow against an older commit is the rollback.** — Archived 2026-10-09 → `context/archive/2026-10-07-auto-deploy-on-merge/`. Lesson: —.
- **S-02: Saver signs in with their username and password, signs out, and changes their own password.** — Archived 2026-10-13 → `context/archive/2026-10-09-saver-sign-in-and-password-change/`. Lesson: —.
- **S-03: Saver creates a goal with a name and an optional starting amount, and sees every goal's current balance plus the total across all goals.** — Archived 2026-10-13 → `context/archive/2026-10-13-goals-with-balances/`. Lesson: —.
- **S-04: Saver records a deposit against a chosen goal, or a withdrawal from a chosen goal up to that goal's current balance.** — Archived 2026-10-14 → `context/archive/2026-10-13-deposits-and-withdrawals/`. Lesson: —.
- **S-05: Saver records an interest capitalization for the amount their bank paid, and each goal's balance increases in proportion to that goal's balance at the moment the entry was recorded.** — Archived 2026-10-14 → `context/archive/2026-10-14-interest-capitalization-split/`. Lesson: —.
- **S-08: Saver deletes a goal whose balance is zero.** — Archived 2026-10-14 → `context/archive/2026-10-14-delete-empty-goal/`. Lesson: —.
- **S-06: Saver records an account maintenance fee, deducted from all goals in proportion to each goal's balance at the moment of entry.** — Archived 2026-10-20 → `context/archive/2026-10-20-maintenance-fee-split/`. Lesson: —.
- **S-09: Admin lists usernames and deletes a saver account together with its goals and transactions.** — Archived 2026-10-26 → `context/archive/2026-10-21-admin-user-list-and-deletion/`. Lesson: —.
