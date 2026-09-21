---
project: "10x money allocation"
context_type: greenfield
created: 2026-09-21
updated: 2026-09-21
product_type: web-app
target_scale:
  users: small
  qps: low
  data_volume: small
timeline_budget:
  mvp_weeks: 3
  hard_deadline: 2027-01-10
  after_hours_only: true
checkpoint:
  current_phase: 8
  phases_completed: [1, 2, 3, 4, 5, 6, 7]
  gray_areas_resolved:
    - topic: pain category
      decision: workflow friction + missing capability + decision paralysis
    - topic: insight
      decision: budgeting tools track spending not savings envelopes; proportional interest/fee split is unautomated; big apps too heavy; manual entry is deliberate
    - topic: primary persona scope
      decision: single named user (owner) plus a handful of invited savers
    - topic: auth strategy
      decision: unique username + password, self-service signup; no email, no verification, no OAuth
    - topic: admin powers
      decision: list usernames and delete users only; no visibility into goals/balances/transactions
    - topic: MVP first flow
      decision: sign up -> add 2 goals -> deposit -> interest capitalization -> proportional split visible
    - topic: timeline
      decision: 3 weeks after-hours; no scope-cost gate triggered
    - topic: goal deletion semantics
      decision: a goal can only be deleted when its balance is zero
    - topic: interest/fee split when all balances are zero
      decision: reject the entry
    - topic: visible surface
      decision: per-goal balances + total + per-goal chronological transaction history
    - topic: goal count cap
      decision: no enforced cap
    - topic: admin password reset
      decision: dropped after Socrates — too much machinery for a 3-week MVP; forgotten password = unrecoverable account
    - topic: self-service account deletion
      decision: out of MVP scope; admin-only deletion retained
    - topic: goal starting amount
      decision: recorded as an initial deposit transaction, not a bare opening balance
    - topic: forced first goal
      decision: dropped after Socrates; zero-goal empty state handled as first-class instead
    - topic: rounding of proportional splits
      decision: round each share down to the cent; remainder to the goal with the largest balance
    - topic: fee exceeding total balance
      decision: reject the entry
    - topic: currency and precision
      decision: single currency, two decimal places
    - topic: product framing
      decision: web-app, small scale (a few dozen users), after-hours, hard deadline 2027-01-10
    - topic: currency identity
      decision: currency-agnostic — amounts are whole minor units; no currency is named
    - topic: transaction dating
      decision: entries are timestamped automatically at entry; no saver-supplied date, no back-dating
    - topic: admin account origin
      decision: seeded at install time; its username is reserved and cannot be registered
  frs_drafted: 12
  quality_check_status: accepted
---

# Shape notes

Seed idea: `idea-notes-eng.md` (read verbatim at session start).

## Vision & Problem Statement

A saver keeps all their money in a single interest-bearing savings account, because
maintaining one account per goal is impractical — each account carries its own
fee-free or promotional conditions to satisfy. The consequence is that the account
shows one balance while the money is mentally committed to several different goals
(everyday treats, a purchase a few years out, retirement). Three moments expose the
gap: being about to buy the thing and not knowing whether that goal is actually
funded; making a deposit and not remembering which goal it belonged to; and monthly
interest capitalization landing, which silently invalidates whatever manual
allocation existed. Today the allocation lives in a spreadsheet that is hard to keep
current.

The insight: existing tools budget income and spending, not savings envelopes carved
out of one pooled balance — and the part nobody automates is distributing interest
capitalization and account maintenance fees across goals in proportion to each goal's
balance at the moment the event lands. General-purpose budgeting apps are too heavy
for a job this small, and staying manual (no bank integration) is a deliberate
choice, not a limitation.

## User & Persona

Primary persona: a pooled saver — an individual who keeps all savings in one
interest-bearing account and allocates it across a small number of named goals. They
are comfortable entering deposits, withdrawals, interest and fees by hand, and they
currently do exactly that in a spreadsheet. The product serves the owner plus a
handful of invited savers of the same shape (expected population: a dozen to several
dozen).

## Success Criteria

### Primary
- A new saver completes this flow in one session: sign up → add two goals with
  starting amounts → record a deposit against one goal → record an interest
  capitalization → see both goal balances updated, split in proportion to each goal's
  balance at the moment the capitalization was entered.

### Secondary
- The saver stops opening their spreadsheet entirely.

### Guardrails
- No goal balance can ever go negative — not via withdrawal, not via a proportional
  fee deduction.
- Goal balances always reconcile to the account total; the proportional split creates
  or loses no money through rounding.
- No saver ever sees another saver's data, and the admin never sees any saver's goals,
  balances or transactions.

## User Stories

### US-01: Saver records an interest capitalization and sees it split across goals

- **Given** a signed-in saver with two goals holding non-zero balances
- **When** they record an interest capitalization for the amount their bank paid
- **Then** each goal's balance increases in proportion to that goal's balance at the
  moment the entry was recorded, and the sum of the increases equals the amount
  entered

#### Acceptance Criteria
- The split uses balances as of entry time, not as of any later state
- The distributed amounts sum exactly to the entered amount — no money created or lost
- The entry is rejected with an explanation if every goal balance is zero
- Each affected goal's transaction history shows the entry

## Functional Requirements

### Accounts & access
- FR-001: Visitor can create an account by choosing a unique username and a password. Priority: must-have
  > Socrates: Counter-argument considered: "a local-only app would need no auth at all."
  > Resolution: kept. Hosted multi-user is deliberate — running a real server is an
  > explicit learning goal of this build, and the data it holds is non-real. A later
  > local single-user mode is anticipated (see `## Forward: tech-stack`).
- FR-002: Saver can sign in with their username and password. Priority: must-have
  > Socrates: Counter-argument considered: "username + password is the weakest option
  > for financial data." Resolution: kept. The stored data is amounts and goal names
  > only — no account numbers, no real balances during the demo phase. The weakness is
  > accepted knowingly for a population of a dozen to several dozen users.
- FR-003: Admin can view the list of usernames. Priority: must-have
  > Socrates: Counter-argument considered: "it leaks membership — savers didn't consent
  > to being enumerable." Resolution: kept, but flagged — the admin role is acknowledged
  > as holding more power than the product strictly needs (see `## Open Questions`).
- FR-004: Admin can delete a user account together with its goals and transactions. Priority: must-have
  > Socrates: Counter-argument considered: "deletion should be self-service — the saver
  > should be able to delete their own account." Resolution: kept as admin-only;
  > self-service deletion is explicitly out of MVP scope.

  > Dropped after Socrates: admin-triggered password reset. Judged more machinery than a
  > 3-week MVP can carry, and inconsistent with the stated "admin can do nothing else"
  > boundary. Consequence: a forgotten password is an unrecoverable account — the only
  > remedy is admin deletion and a fresh signup.

### Goals
- FR-005: Saver can create a goal with a name and an optional starting amount, where a non-zero starting amount is recorded as the goal's first deposit. Priority: must-have
  > Socrates: Counter-argument considered: "a starting amount with no transaction behind
  > it is unexplained money in the ledger." Resolution: revised — the starting amount is
  > recorded as an initial deposit, so every balance is explained by its transactions.
- FR-006: Saver can delete a goal whose balance is zero. Priority: must-have
  > Socrates: Counter-arguments considered (deletion destroys audit history; archive
  > would be safer; the zero-balance precondition pushes work onto the saver).
  > Resolution: stands as written.
- FR-007: Saver can see the current balance of every goal and the total across all goals. Priority: must-have
  > Socrates: Counter-arguments considered (the total invites a reconciliation the app
  > can't perform; a total exceeds "extremely simple"). Resolution: stands as written.
- FR-008: Saver can see a goal's transactions in chronological order. Priority: must-have
  > Socrates: Counter-arguments considered (interest splits make per-goal history noisy;
  > history is a report by another name; account-wide would be the more useful axis).
  > Resolution: stands as written.

  > Dropped after Socrates: the requirement that a saver create at least one goal before
  > using the product. It doesn't remove the zero-goal empty state — goal deletion can
  > return a saver to it — so the forced onboarding step buys nothing. Consequence: the
  > product must handle the zero-goal state as a first-class empty state.

### Money movements
- FR-009: Saver can record a deposit against a chosen goal. Priority: must-have
  > Socrates: Counter-arguments considered (one deposit often funds several goals;
  > manual entry keeps the spreadsheet burden; no transaction date blocks bank
  > reconciliation). Resolution: stands as written — every entry is timestamped at the
  > moment it is recorded and the saver cannot supply or change a date, so back-dating
  > cannot retroactively alter a split that already happened.
- FR-010: Saver can record a withdrawal from a chosen goal, up to that goal's current balance. Priority: must-have
  > Socrates: Counter-arguments considered (the per-goal cap blocks withdrawals spanning
  > goals; rejecting is unhelpful; blocking negatives is paternalistic). Resolution:
  > stands as written — the non-negative guardrail wins.
- FR-011: Saver can record an interest capitalization, distributed across all goals in proportion to each goal's balance at the moment of entry. Priority: must-have
  > Socrates: Counter-argument considered: "rounding is undefined — splitting an amount
  > across goals leaves a fractional cent." Resolution: revised — each share rounds down
  > to the cent and the remainder goes to the goal with the largest balance, so the
  > split sums exactly to the amount entered.
- FR-012: Saver can record an account maintenance fee, deducted from all goals in proportion to each goal's balance at the moment of entry. Priority: must-have
  > Socrates: Counter-argument considered: "this is FR-011 with a sign flip and shouldn't
  > be a separate FR." Resolution: kept separate — two distinct user-facing actions over
  > one shared business rule. A fee larger than the total across all goals is rejected.

## Non-Functional Requirements

- Any action the saver takes is visibly acknowledged in under a second over a home
  internet connection.
- A saver's goals, balances and transactions are never visible to any other account,
  including the admin.
- No recorded transaction is lost once the saver has seen it confirmed.
- The product remains usable on the latest two major versions of the mainstream desktop
  browsers.

## Business Logic

When account-level money arrives or is taken — interest or fees — the app splits it
across the saver's goals in proportion to each goal's balance at that moment, so a
single pooled account behaves like separate per-goal accounts.

The rule consumes two things the saver supplies: the amount of the account-level event
(the interest the bank paid, or the fee it charged) and the set of goal balances as they
stand at the instant the entry is recorded. Its output is a per-goal adjustment for
every goal, positive for interest and negative for a fee. Goal-level movements —
deposits and withdrawals — bypass the rule entirely: the saver names the goal and the
full amount lands there.

Amounts are currency-agnostic whole minor units with two decimal places of
presentation; no currency is named by the product. Each goal's share is rounded down to
the smallest unit and the leftover remainder is assigned to the goal holding the largest
balance, so the distributed shares sum exactly to the amount entered and no money is
created or destroyed. Two entries are refused rather than approximated: an interest or
fee entry made while every goal balance is zero (there is no proportion to split by),
and a fee larger than the total across all goals (it would drive a goal below zero).

Every entry is timestamped at the moment it is recorded; the saver cannot supply or
change a date. Ordering is therefore entry order, which is what "balance at that moment"
resolves against.

The saver encounters the rule as a single entry — they type the amount the bank gave or
took and choose the entry type — after which every goal balance updates and the entry
appears in each affected goal's history.

Scale note: at a hundred times the expected user count the rule itself does not change;
only the cost of recomputing balances from the full transaction log grows.

## Access Control

Two roles: **saver** (ordinary user) and **admin** (a single permanent account). The
admin account is seeded when the product is installed and its username is reserved — no
visitor can register it, and it cannot be deleted.

Sign-up and sign-in are self-service with a unique username and a password. No email
address, no verification, no OAuth, no passwordless flow.

A saver sees and acts on their own goals, balances and transactions only. There is no
sharing between savers.

The admin can: list users (usernames only) and delete a user. The admin cannot see any
user's goals, balances or transactions, and cannot perform any other action on another
account. There is no password reset — it was dropped during the Socrates round — so a
forgotten password leaves the account unrecoverable; the only remedy is deletion by the
admin and a fresh signup.

## Non-Goals

- **No bank integration or automatic transaction import** — manual entry is the
  deliberate design; it keeps the product tiny and avoids the hardest part.
- **No editing or deleting past deposits and withdrawals** — recorded history is
  append-only; a mistake is corrected with a new entry.
- **No saver-supplied or back-dated transaction dates** — entries are timestamped when
  recorded, so a late entry cannot retroactively change a past interest split.
- **No charts, summaries, reports or exports** — the interface shows goal balances, the
  total, and a plain chronological history.
- **No email of any kind** — no verification, no recovery, no notifications; consistent
  with the absence of a password-reset path.
- **No interest computed from a rate** — the saver types the amount the bank actually
  paid; the product never predicts or projects.
- **No multiple currencies** — amounts are currency-agnostic minor units; the product
  never names or converts a currency.
- **No shared or joint goals between savers** — each saver's ledger is entirely their
  own.
- **No goal target amounts, deadlines or "am I on track" projections** — a goal is a
  name and a balance, not a plan.
- **No mobile-optimized interface** — the quality target is the mainstream desktop
  browsers only.

## Open Questions

Both questions raised during the Socrates round were resolved before hand-off; neither
blocks the PRD.

1. **Is the admin role larger than the product needs?** — Resolved: yes, and accepted.
   The admin can enumerate usernames and irreversibly destroy any account's history with
   no export and no undo. This is acceptable because the hosted deployment is a
   learning project / demo holding mocked data; the intended real-world use has no
   accounts and no admin at all (see `## Forward: tech-stack`).
2. **What is the account-recovery story?** — Resolved: there is none, and that is
   accepted. With no email and no password reset, a forgotten password leaves the ledger
   unrecoverable. Same rationale: demo data, and the eventual single-user local mode
   removes authentication entirely.

## Forward: tech-stack

*Informational — not part of the PRD schema. For the downstream stack-selection step.*

- Intended host for the demo: mikr.us "frog" (https://frog.mikr.us/). Running a real
  server is an explicit learning goal of this project.
- The data entered during the demo phase is mocked, not real financial data.
- The authentication and multi-user layer should be **modular / removable**: after the
  demo, the same app is intended to run locally for a single user with no accounts,
  no admin, and no sign-in.

## Quality cross-check

Run at phase 7. All six greenfield elements present:

- Access Control — present (two roles; admin boundary stated explicitly)
- Business Logic — present (single declarative sentence; not empty CRUD)
- Project artifacts — present
- Timeline-cost acknowledged — present (`mvp_weeks: 3`; no scope-cost gate triggered)
- Non-Goals — present (9 entries, functional and non-functional)
- Preserved behavior — n/a (greenfield)

No gaps. Status: `accepted`.

Post-hand-off audit (same day): body section order corrected to match the schema's
greenfield section list; `target_scale.qps` and `target_scale.data_volume` filled;
currency identity, transaction dating and admin-account origin pinned. Status unchanged.

