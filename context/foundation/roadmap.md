---
project: "10x money allocation"
version: 1
status: draft
created: 2026-09-29
updated: 2026-12-22
prd_version: 1
main_goal: speed
top_blocker: capacity
milestone_id: first-usable-ledger
milestone_seq: 1
milestone_status: done
---

# Roadmap: 10x money allocation

> Derived from `context/foundation/prd.md` (v1) and `context/changes/deployment/deployment-plan.md`,
> plus an auto-researched codebase baseline (2026-09-29). Extended on 2026-11-26 from the user's
> description (MS-02 to MS-04).
> Edit-in-place; archive when superseded.
> Slices below are listed in dependency order. The "At a glance" table is the index.

## Milestone

**M-1: First usable ledger** (`first-usable-ledger`) — Status: done

- **Intent:** A saver handed credentials by the admin can run the entire spreadsheet-replacement
  loop on the live server — sign in, name goals, move money in and out, and record the bank's
  interest and fees so they land on each goal in proportion to its balance. The milestone proves
  the one thing the product exists for: a single pooled account behaving like separate per-goal
  accounts.
- **Source materials:** `context/foundation/prd.md` (v1) — the source of every saver- and
  admin-facing slice; `context/changes/deployment/deployment-plan.md` and
  `context/foundation/infrastructure.md` — constraints, running-runway evidence, and the one
  delivery-automation anchor below; the user's 2026-11-26 description, the source of MS-02 to
  MS-05 below.
- **Done when:** every `F-NN` and `S-NN` below is `done`, and the PRD's primary Success Criterion
  runs end-to-end against `https://frog03-20541.wykr.es` in one session. S-16 joined the milestone on
  2026-12-22. Closed 2026-12-22 on the saver's confirmation that the product already runs end to end on the live
  server; S-16 was archived but not yet merged to `main` at that moment.
- **Scope anchors:** FR-001 through FR-021 (all must-have) and US-01, plus anchors distilled
  from the deployment sources and the 2026-11-26 description:
  - MS-01: Promote the validated manual SSH deploy to an automated deploy on merge to `main`,
    gated on the CI test and type/lint run — `deployment-plan.md` "Phase 2",
    `infrastructure.md` "Getting Started → Phase 2 — promote to CD".
  - MS-02: Deposits carry a place (a saver-managed list; a place can be retired only when it holds
    no money, and later reactivated) and a saver-supplied date and time; every withdrawal names the
    place it comes from and takes the same date and time; the saver can look up the minimum and maximum amount deposited on a given
    date at any current or past place. Goal deletion becomes closing, so a closed goal's deposits
    and places stay on record. Money recorded before places exist is discarded — a full data reset,
    accepted because the hosted deployment holds only mocked data. (The minimum/maximum lookup and the
    starting amount were reshaped by MS-06 / S-15 on 2026-12-10.)
  - MS-03: The saver can read the history of one goal, or of all goals account-wide, in order —
    including closed goals.
  - MS-04: The saver can attach a message (like a bank transfer title) to every starting amount,
    deposit, withdrawal, fee and interest entry.
  - MS-05: Interest and fees are recorded against one active place and split only across the goals
    holding money in that place, in proportion to each goal's balance in that place — the existing
    rounding and remainder rules apply, but to the place's money instead of the whole account.
  - MS-06: No entry time is ever defaulted: every action that stamps a date and time takes one typed by
    the saver, goals are created with a typed creation time and no starting amount, and places are retired and
    reactivated on confirmation pages — the 2026-12-10 rework of S-07, delivered as S-15.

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
>
> Refined 2026-11-26: once places exist, the proportional split is scoped to the money in one place.
> The claim is unchanged; S-05 still proves it, and S-07 (which absorbed the former S-14 on
> 2026-12-02) re-applies it per place.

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
| S-08 | `delete-empty-goal`                | Saver deletes a goal whose balance is zero                                      | S-03              | FR-007                          | done        |
| S-09 | `admin-user-list-and-deletion`     | Admin lists usernames and deletes a saver with all their goals and transactions | F-02, S-01, S-04  | FR-004, FR-005                  | done |
| S-10 | `auto-deploy-on-merge`             | Operator merges to `main` and the live server updates without an SSH session    | F-01              | MS-01                           | done |
| S-13 | `close-goal-instead-of-delete`     | Saver closes a goal whose balance is zero, and its transactions stay on record  | S-08              | FR-007, MS-02                   | done |
| S-07 | `add-place-and-time-where-money-is-deposited` | Saver manages places, deposits and withdraws per place with a saver-entered deposit and withdrawal time, records interest or a fee against one place, and checks the min and max deposited per place on a date | S-06, S-13 | FR-010 to FR-013, MS-02, MS-05 | done |
| S-15 | `user-defined-refactoring`         | Saver types every entry time (none is defaulted), creates goals and places with a typed creation time, retires and reactivates places on confirmation pages, and checks each place's largest balance and status on a date with an All / Active / Inactive switch | S-07 | FR-006, FR-007, FR-010 to FR-017, MS-02, MS-06 | done |
| S-11 | `goal-transaction-history`         | Saver reads the account history across every action (money changes, goal and place actions) on a filtered History page with end-of-day summaries and a JSON download, and attaches an optional message to every time-stamped action (folds in S-12) | S-15 | FR-009, FR-014, FR-017 to FR-021, MS-03, MS-04 | done |
| S-12 | `transaction-message`              | (folded into `goal-transaction-history` / S-11) Saver attaches an optional message to every time-stamped action | S-11       | FR-018, MS-04       | done |
| S-16 | `form-input-helpers`               | Saver sees "now" in the History status filters (the option that narrowed an active place's earlier history is gone), reads History summaries that list a place row or a Total only when there is something to list and show a `—` / `0.00` placeholder for an open goal with no money, sees the amount available for a withdrawal or fee on Record money change, has date/time parts advance on their own, and cannot submit a POST form twice by clicking again | S-11 | FR-019, FR-020 (removed), FR-021 | done |

## Streams

Navigation aid — groups items that share a Prerequisites chain. Canonical ordering still lives in
the dependency graph below; this table is the proposed reading order across parallel tracks.

| Stream | Theme                             | Chain                                              | Note                                                                                                              |
| ------ | --------------------------------- | -------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| A      | Identity & access                 | `F-02` → `S-01` → `S-02` → `S-09`                  | The only path to a real saver account, so it gates Stream B. `S-09` also waits on `S-04` from Stream B.            |
| B      | Ledger core & the proportional split | `F-01` → `S-03` → `S-04` → `S-05` → `S-06`      | Holds the north star. `F-01` can start immediately, in parallel with all of Stream A; `S-03` joins after `S-02`.   |
| C      | Places, history & messages        | `S-07` → `S-15` → `S-11` → `S-16` (with `S-12` folded into `S-11`) | Joins Stream D at `S-13` (closing comes first). `S-07` also re-scopes the delivered split from Stream B to a place (it absorbed the former `S-14`). `S-15` reshapes what `S-07` delivered (typed times, goal/place creation, place status pages, lookup) and is delivered. `S-11` (`goal-transaction-history`) is delivered and also delivered the messages of `S-12`, which was folded into it on 2026-12-17. `S-16` (`form-input-helpers`) is delivered: the sibling of `S-11` that edits its History code and the money forms. The slices edit the home view and entry forms, so they run in this order, not in parallel. |
| D      | Goal cleanup & closing            | `S-08` → `S-13`                                    | `S-08` branches off `S-03` and is delivered; `S-13` turns its delete into a close. The smallest slice left, and `S-07` waits on it. |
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
    which S-11 then renders. — Owner: user. Block: no.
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

### S-08: Saver deletes a goal whose balance is zero

- **Outcome:** Saver deletes a goal whose balance is zero.
- **Change ID:** `delete-empty-goal`
- **PRD refs:** FR-007
- **Prerequisites:** S-03
- **Parallel with:** S-04, S-05, S-06, S-09
- **Blockers:** —
- **Unknowns:** —
- **Risk:** The smallest independent slice in the milestone and the first candidate to park if the
  three-week budget tightens. Worth stating because it is not obvious: deleting a goal discards
  transaction history that the ledger otherwise never loses, so this is the one sanctioned exception
  to the append-only rule and the zero-balance precondition is what bounds it. Superseded in part by
  S-13, which turns this deletion into closing so the history is kept.
- **Status:** done

### S-09: Admin lists usernames and deletes a saver account

- **Outcome:** Admin views the list of usernames and deletes a user account together with its goals
  and transactions.
- **Change ID:** `admin-user-list-and-deletion`
- **PRD refs:** FR-004, FR-005
- **Prerequisites:** F-02, S-01, S-04
- **Parallel with:** S-05, S-06, S-08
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
- **Parallel with:** F-02, S-01, S-02, S-03, S-04, S-05, S-06, S-07, S-08, S-09, S-11, S-12, S-13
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

### S-13: Saver closes a goal whose balance is zero

- **Outcome:** Saver closes a goal whose balance is zero; the goal leaves the active list, accepts no
  new entries, and its transactions stay on record.
- **Change ID:** `close-goal-instead-of-delete`
- **PRD refs:** FR-007, MS-02
- **Prerequisites:** S-08
- **Parallel with:** S-09, S-10
- **Blockers:** —
- **Unknowns:**
  - Can a closed goal be reopened? — Owner: user. Block: no. Not requested, so assume no.
  - Is a closed goal's name free for a new goal to reuse? — Owner: user. Block: no.
- **Risk:** Replaces the one sanctioned exception to the append-only rule: deletion discarded a
  goal's transactions, closing keeps them. It sits ahead of S-07 because a deposit lookup that also
  covers past places would silently lose a deleted goal's deposits. Closing stays zero-balance only,
  so a closed goal holds no money and takes no share of any later split. The PRD (FR-007) and the
  AGENTS.md domain rule listing the exceptions both change, and the archived `delete-empty-goal`
  behaviour is superseded. Admin account deletion (S-09) still removes closed goals together with the
  saver.
- **Status:** done

### S-07: Saver manages places, records placed deposits and withdrawals, splits interest and fees per place, and looks up min/max deposits by date

- **Outcome:** Saver keeps a list of places; every deposit (including a starting amount) and
  withdrawal names one, every entry carries a saver-entered date and time, and a withdrawal is capped by
  the goal's balance in that place. Interest and fees are recorded against one active place and split
  only across the goals holding money there, in proportion to each goal's balance in that place.
  Saver can check the min and max of money deposited on any day at any current and past place.
  (Absorbs the former S-14, folded in on 2026-12-02.)
- **Change ID:** `add-place-and-time-where-money-is-deposited`
- **PRD refs:** US-01, FR-010, FR-011, FR-012, FR-013, MS-02, MS-05
- **Prerequisites:** S-06, S-13
- **Parallel with:** S-09, S-10
- **Blockers:** —
- **Unknowns:**
  - Decided 2026-11-26: a place of deposit is an entry in a saver-managed list. A place can be
    retired (past) only when it holds no money, and later reactivated (current again).
  - Decided 2026-11-26: the entry's date and time are entered by the saver, not stamped by the server. This
    reverses the PRD's "no saver-supplied or back-dated timestamps" rule for deposits, withdrawals, interest
    and fees. Decided 2026-12-02: typed times are Polish local time (Europe/Warsaw), stored as UTC; an entry
    is refused if its time is in the future, or (refined by the user on 2026-12-03 from a per-place bound; made strict, at least one minute later, on 2026-12-11) not later than the bounds set per goal and place (a deposit or withdrawal
    versus that goal's latest entry in the place and the place's latest interest or fee; an interest or fee versus
    the latest entry of any goal in the place); server time is cut to the minute;
    a per-saver zone is parked.
  - Decided 2026-11-26: every deposit and every withdrawal names a place, and a goal's starting
    amount — its first deposit — takes a place and a date and time too. A withdrawal is capped by
    that goal's balance in that place, not by its total balance.
  - Decided 2026-11-26: money recorded before places exist is discarded; the user accepts a full
    data reset because the hosted deployment holds only mocked data. No built-in "unspecified"
    place is needed. Decided 2026-12-02: the reset also removes saver accounts (the admin stays).
  - Decided 2026-12-02: "min and max" means the smallest and largest single deposit on that date at
    each place, across all goals, including starting amounts and closed goals; interest is excluded.
  - Decided 2026-12-02: S-14 is folded in. The place is required for interest and fee and replaces
    the account-wide split; the fee remainder stays oldest goal first (goal creation date) among the
    goals holding money in that place; the rejection test is the place total only (zero place total
    rejects interest, a fee above the place total is rejected).
- **Risk:** The widest slice in the milestone — places list, per-place balances, saver-entered
  deposit and withdrawal time, a place on every withdrawal, place-scoped interest and fee, the per-date lookup and a
  home goal × place matrix — planned as six phases on one branch. Back-dating is the hazard. Interest
  and fee splits resolve against balances at the instant of recording, so a deposit dated in the past
  still changes the balance only from the moment it is recorded and never rewrites a split already
  made. The split must use only a goal's balance in the chosen place, never its total; reading the
  wrong balance still sums correctly and is wrong silently. The forward-only migration discards all
  goals, transactions and saver accounts, so it is destructive on the live database with no staging
  server to catch it, and a push to `main` auto-deploys it. The PRD (timestamp rule, deposits,
  withdrawals, splits) and the AGENTS.md domain rules change with it.
- **Status:** done
- **Reshaped 2026-12-10 by S-15:** the min/max deposit lookup, the blank-means-now times and the goal starting
  amount described above are replaced there; this entry stays as the record of what S-07 delivered.

### S-15: Saver types every entry time, creates goals and places with a creation time, and reads each place's largest balance and status on a date

- **Outcome:** Every action that stamps a date and time takes one typed by the saver in Polish local time, and a
  blank is refused on the field (deposits, withdrawals, interest, fees, goal and place creation, goal closing,
  place retiring and reactivating). A goal is created with a name and a creation time and starts at zero; its
  entries and its closing are never dated before it. Places are added on the same page with their own creation
  time and retired or reactivated on confirmation pages that require a time. The Places deposit lookup shows, per
  place on a date, its largest balance, its status as of that date and, for today, its current balance, with an
  All / Active / Inactive switch.
- **Change ID:** `user-defined-refactoring`
- **PRD refs:** FR-006, FR-007, FR-010, FR-011, FR-012, FR-013, FR-014, FR-015, FR-016, FR-017, MS-02, MS-06
- **Prerequisites:** S-07
- **Parallel with:** —
- **Blockers:** —
- **Unknowns:** —
- **Risk:** Replaces the former Phases 8–11 of S-07 and is the only slice open to start; S-11 and S-12 wait on
  it. Removing every time default touches every writer and about 32 test modules, and a typed goal creation time
  changes the "oldest goal first" order of the fee remainder and the home list. Local and VPS data are disposable,
  so the migration history is replaced by one regenerated migration and the VPS tables are dropped by hand
  before the merge (`context/foundation/migrations-and-data.md`). The PRD (FR-006, FR-007, FR-010 to FR-017 and the
  Business Logic time rule) and the AGENTS.md domain rules change with it.
- **Status:** done

### S-11: Saver can check the account history across every action, present and past

- **Outcome:** Saver reads the account history, present and past, across every action (money changes,
  goal openings and closings, place openings, retirings and reactivations) on a History page filtered by
  places, goals, date range and action category. Days run newest first, each ending with Goals and Places
  end-of-day summaries, and the same data downloads as a JSON file. Every time-stamped action carries an
  optional message (S-12, folded in on 2026-12-17). The Places deposit lookup shows one balance column and a
  status drop-down, "Record money change" is enabled only when it can succeed, a deposit and a withdrawal
  in one place can no longer share a minute, and every time error names the time that would be accepted.
- **Change ID:** `goal-transaction-history`
- **PRD refs:** FR-009, FR-014, FR-017 to FR-021, MS-03, MS-04
- **Prerequisites:** S-15
- **Parallel with:** —
- **Blockers:** —
- **Unknowns:** resolved in planning; none block.
  - Order: days newest first, lines latest first; a tie in one minute goes to the later recorded entry
    (`Entry.id`, then `Transaction.id`). Decided in planning: the typed time is the sort key and the
    recording order breaks ties, which needs one `Entry` journal across all kinds of action.
  - "Present and past" covers closed goals and retired places: the goal and place filters offer All, All
    active/open, All retired/closed and Select modes by the status now. S-11 also shipped an option that narrowed
    an active place's lines to its latest opening or reactivation; S-16 removed it, so an active place always
    shows its whole history.
- **Risk:** Hangs off S-07 (through S-15, which settles the typed times and goal creation time the history
  orders by) because closed goals and place data only exist after it, and history of a
  closed goal is the reason closing replaced deletion. Expect the all-goals view to read noisier than
  deposits alone would suggest, since interest and fee entries fan out across every goal; the PRD
  accepted that rather than filtering it. Each entry should show its place once S-07 exists. This slice
  regenerates the single migration under a new name (`0001_ledger_journal_schema`), so the VPS app tables must
  be dropped before the merge to `main` (`context/foundation/migrations-and-data.md`). The archived `goals-with-balances` and `delete-empty-goal` records keep describing the home-page
  goal form and stay unchanged. (Goal creation lives on its own page; S-15 turns it into the shared
  Add goal/place page.)
- **Status:** done

### S-12: Saver attaches a message to every ledger entry

- **Outcome:** Folded into `goal-transaction-history` (S-11) on 2026-12-17, which delivers it. Saver
  attaches an optional message, like a bank transfer title, to every time-stamped action (deposit,
  withdrawal, fee, interest, goal and place opening, closing, retiring and reactivating), and sees it in the
  history and in the download.
- **Change ID:** `transaction-message` (planned and built under `goal-transaction-history`)
- **PRD refs:** FR-018, MS-04
- **Prerequisites:** S-11
- **Parallel with:** —
- **Blockers:** —
- **Unknowns:** resolved in planning; none block.
  - The message is optional and at most 200 characters.
  - An interest or fee split across goals keeps one message on its single `Entry`; each per-goal history line
    shows it.
- **Risk:** Promoted from the Parked list; the PRD now carries FR-018 for it. It touches every
  entry form, including the interest and fee forms S-07 reshapes, and was folded into S-11 so the message
  and the history that shows it land in one change. Messages are free text in a ledger whose other columns
  are integers, so they must never reach the split arithmetic.
- **Status:** done

### S-16: Saver reads clearer History filters and summaries and gets help typing amounts and times

- **Outcome:** The History status filters say "now" (`All open now`, `Select retired now`, and so on) and the
  option that narrowed an active place's earlier history is removed. History summaries list a place row or a
  `Total` only when there is something to list; under `Show places: All` an open goal with no money shows one
  `—` / `0.00` placeholder row. Record money change shows the amount available for a withdrawal
  or fee. The date/time parts advance on their own once full, and a second click on a POST form's button does
  nothing.
- **Change ID:** `form-input-helpers`
- **PRD refs:** FR-019, FR-020 (removed), FR-021
- **Prerequisites:** S-11
- **Parallel with:** —
- **Blockers:** —
- **Unknowns:** resolved in planning; none block.
- **Risk:** Rewrites rules that S-11 shipped, so there are visible consequences: a zero-balance goal on its closing
  day with no change drops out of the Goals summary (its close line still shows). Under `All` an open goal with no
  money shows one `—` / `0.00` placeholder row instead of `Total: 0.00`; under every other place mode such a goal
  is left out. Under `All retired` goals with money only in active places disappear. A place is listed in the
  Places summary by whether it exists on that day, not by what it holds. With one goal selected, a place opened that
  day now shows at `0.00`. Removing the earlier-history option leaves the whole history of an active place visible.
  About 68 summary assertions in the History tests are rewritten, so the tests must change with the rules.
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
| S-08       | `delete-empty-goal`                 | Delete a goal whose balance is zero                                 | no                    | Waits on S-03; smallest independent slice             |
| S-09       | `admin-user-list-and-deletion`      | Admin lists usernames and deletes a saver with all their data       | no                    | Waits on F-02, S-01, S-04                             |
| S-10       | `auto-deploy-on-merge`              | Auto-deploy to FROG on merge to main, gated on CI                   | no                    | Waits on F-01; operator-facing, traces to MS-01       |
| S-13       | `close-goal-instead-of-delete`      | Close a zero-balance goal instead of deleting it; keep its transactions | yes               | Run `/10x-plan close-goal-instead-of-delete`; replaces S-08's delete |
| S-07       | `add-place-and-time-where-money-is-deposited` | Places, placed deposits/withdrawals, saver-supplied deposit and withdrawal time, place-scoped interest and fee, per-date min/max lookup (absorbs former S-14) | no | Waits on S-06 and S-13; planned (6 phases); resets existing data incl. saver accounts |
| S-15       | `user-defined-refactoring`          | Typed times everywhere, goal creation time, place status pages, Places deposit lookup | yes   | Planned (6 phases); delivered and archived |
| S-11       | `goal-transaction-history`          | Account history page with filters, day summaries and JSON download, plus an optional message on every action | yes | Planned (6 phases); delivered and merged (PR #1); also delivered S-12 |
| S-12       | `transaction-message`               | (Folded into S-11) Optional message on every time-stamped action    | no                    | Folded into `goal-transaction-history` and delivered by it; FR-018 exists; no separate change |
| S-16       | `form-input-helpers`                | History "now" labels, summary rules and form input helpers          | no                    | Planned (6 phases); delivered and archived; follows S-11 and edits its History code and the money forms |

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
5. **Which PRD and AGENTS.md rules change with MS-02 to MS-05?** — Still open. Deposits and withdrawals get a
   saver-supplied date and time, which contradicts the PRD's no-back-dating rule. Goal deletion
   becomes closing, which changes FR-007 and the append-only exception in AGENTS.md. Every deposit
   and withdrawal names a place, and interest and fees split over one place's money, which changes
   the Business Logic interest and fee rules and the AGENTS.md split rules. Messages on every entry
   and the history of closed and all goals have no FR. These must be written into the PRD before or
   inside the plan for S-13, S-07, S-11 and S-12. Owner: user. Block: none (affects S-13, S-07,
   S-11, S-12). S-14 was folded into S-07 on 2026-12-02.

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
  sections first. **Second thing to pick up if time allows.**
- **Saver local time zone for deposit dates** — Why parked: S-07 reads every typed entry time as Polish local
  time (decided 2026-12-02), so the deposit lookup uses Polish calendar days; a saver in another zone sees
  Polish dates. Picking it up means a per-saver zone setting plus `CONVERT_TZ` (MariaDB time-zone tables on the VPS) for the
  per-date lookup.
- **Mobile-optimized interface** — Why parked: PRD §Non-Goals; the quality target is mainstream
  desktop browsers only.  
- **Permanent deletion of closed goals** Why Parked: PRD §Non-Goals, exceeds the MVP list of features
- **Permanent deletion of retired places** Why Parked: exceeds the MVP list of features
- **"Help" button on the History page** — Why parked: the drop-downs say "now" in their option names
  (`form-input-helpers`, 2026-12-18), but the full explanation needs more room than a filter label. When picked up, a
  Help button opens an explanation of the filters and summaries. It would hold the intro sentence on what
  "status now" means and what it costs: a goal closed today or a place retired today is left out of earlier days too,
  so balances there can be lower than what the bank held. It would also hold worked examples, such as `All open`
  showing place A at 202.00 where the bank held 505.00. Source: `context/foundation/history-summaries.md`.
- **The History download records its filter** — Why parked: `history.json` does not say which filter produced it,
  so a reader can mistake an `All open` place amount for the bank's balance. Picking it up changes the file format
  (FR-021), for example a leading entry listing the filter, so it needs its own decision.
- **Language switch, English ⇄ Polish** — Why parked: asked for on 2026-12-22 while framing `form-input-helpers`, then
  moved out because it is the largest piece of work in that slice (it touches every template, form label, service
  error message and the tests) and independent of the History and form-helper changes. Wanted: a button in the
  top-right corner of every page, the login page included, reading "Polski 🇵🇱" while the page is English and
  "English 🇬🇧" while it is Polish. English stays the default. The saver's answers at framing time:
  - **In scope:** pages and forms (including the error messages the services raise), plus the History line types,
    actions and summary names.
  - **Optional:** the `history.json` keys and values; skip them if they take extra effort (they change the FR-021
    file format).
  - **How long the choice lasts:** whatever is easiest to implement; the expectation is that it stays until changed,
    in that browser, with no per-account setting.
  - **Out of scope** (my assumption, not asked): the Django admin site, and text the saver typed (goal and place
    names, messages).
  - **Facts when it is picked up** (checked 2026-12-22): the PRD has no language requirement, so a new FR is needed.
    `USE_I18N` is on, but there is no locale middleware, no `locale/` folder and no marked string. `msgfmt` and
    `xgettext` are not installed locally, so building translation files touches CI and the VPS deploy, or compiled
    files are committed. `base.html` has no header, so the top bar is new layout. AGENTS.md allows no new
    JavaScript, so the button must work without a script. The ~155 tests that assert English text keep holding if
    English stays the default. Do it after the History changes of `form-input-helpers`, so each string is
    translated once.
- **Paste splitting for date/time inputs** — Why parked: declined for `form-input-helpers` (S-16) on 2026-12-22,
  which ships only auto-advance between the parts. Wanted: pasting `dd-mm-yyyy hh:mm` into any part fills every part.
  The planning notes asked for a lenient parser that splits on any non-digit run and takes exactly 5 numbers (3 for a
  date-only widget).
- **Self-service signup** — Why parked: PRD §Non-Goals; the population is closed and known, so an
  open registration form adds only an abuse surface.
**=========vvv========= Very unlikely to implement (unlike the three above) =========vvv=========**

- **Purpose-built admin console, replacing Django's built-in admin site** — Why parked: F-02 decided
  to reuse the built-in admin for now, which makes the PRD's "admin never sees saver data" guardrail
  depend on remembering not to register the goal and transaction models. A purpose-built console
  would make that boundary structural instead of a convention.
- **Multiple currencies** — Why parked: PRD §Non-Goals; amounts are currency-agnostic minor units.
- **Editing or deleting past deposits and withdrawals** — Why parked: PRD §Non-Goals; history is
  append-only and a mistake is corrected with a new entry.
- **HSTS and HTTPS redirect (`security.W004` / `W008`)** — Why parked: both were consciously accepted
  during deployment — the `wykr.es` domain is shared, and the app is reachable over plaintext on its
  raw port, which makes trusting a forwarded-protocol header unsafe.

## Milestone History

(Append-only.)

- **M-1: First usable ledger** (`first-usable-ledger`) — closed 2026-12-22. A saver handed credentials by the admin runs the whole spreadsheet-replacement loop on the live server: sign-in, goals, places, typed-time deposits and withdrawals, per-place interest and fee splits, filtered History with summaries and a JSON download, and form input helpers (17 items, F-01 to S-16).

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
- **S-13: Saver closes a goal whose balance is zero; the goal leaves the active list, accepts no new entries, and its transactions stay on record.** — Archived 2026-11-30 → `context/archive/2026-11-30-close-goal-instead-of-delete/`. Lesson: —.
- **S-07: Saver keeps a list of places; every deposit (including a starting amount) and withdrawal names one, every entry carries a saver-entered date and time, and a withdrawal is capped by the goal's balance in that place. Interest and fees are recorded against one active place and split only across the goals holding money there, in proportion to each goal's balance in that place. Saver can check the min and max of money deposited on any day at any current and past place. (Absorbs the former S-14, folded in on 2026-12-02.)** — Archived 2026-12-10 → `context/archive/2026-11-30-add-place-and-time-where-money-is-deposited/`. Lesson: —.
- **S-15: Every action that stamps a date and time takes one typed by the saver in Polish local time, and a blank is refused on the field (deposits, withdrawals, interest, fees, goal and place creation, goal closing, place retiring and reactivating). A goal is created with a name and a creation time and starts at zero; its entries and its closing are never dated before it. Places are added on the same page with their own creation time and retired or reactivated on confirmation pages that require a time. The Places deposit lookup shows, per place on a date, its largest balance, its status as of that date and, for today, its current balance, with an All / Active / Inactive switch.** — Archived 2026-12-11 → `context/archive/2026-12-10-user-defined-refactoring/`. Lesson: —.
- **S-11: Saver reads the account history across every action (money changes, goal and place actions) on a filtered History page with end-of-day summaries and a JSON download, and attaches an optional message to every time-stamped action (folds in S-12).** — Archived 2026-12-17 → `context/archive/2026-12-14-goal-transaction-history/`. Lesson: —.
- **S-16: Saver reads clearer History filters ("now" labels, no earlier-history option) and summaries (a place row or `Total` only when there is something to list, a `—` / `0.00` placeholder for an open goal with no money), sees the amount available for a withdrawal or fee on Record money change, has date/time parts advance on their own, and cannot submit a POST form twice.** — Archived 2026-12-22 → `context/archive/2026-12-17-form-input-helpers/`. Lesson: —.
