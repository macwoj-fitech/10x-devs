---
project: "10x money allocation"
version: 1
status: draft
created: 2026-09-22
context_type: greenfield
product_type: web-app
target_scale:
  users: small
  qps: low
  data_volume: small
timeline_budget:
  mvp_weeks: 3
  hard_deadline: 2027-01-10
  after_hours_only: true
---

# 10x money allocation — Product Requirements Document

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
- A saver, handed a username and initial password by the admin, completes this flow in
  one session: sign in → add a place and two goals, each with a typed creation time → record deposits
  into the goals at that place → record an interest capitalization at the place → see both goal balances updated, split
  in proportion to each goal's balance in that place at the moment the capitalization was entered.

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

# TODO: user stories for account creation, sign-in, password change, goal creation and closing, deposits, withdrawals and maintenance fees — see Open Questions

## Functional Requirements

### Accounts & access
- FR-001: Admin can create a saver account by supplying a unique username and an initial password. Priority: must-have
  > Socrates: Counter-arguments considered: "self-service signup is strictly less work
  > than an admin-only creation form" and "admin-only creation makes the product
  > unusable the moment the operator is unavailable." Resolution: revised from
  > self-service signup to admin-only creation. The population is closed and tiny (a
  > dozen to several dozen known people), so an open registration form only adds an
  > abuse surface and unwanted accounts. The operator-availability cost is accepted.
  > Multi-user access remains deliberate, and the data the product holds during the demo
  > phase is non-real. A later single-user mode with no accounts is anticipated (routed
  > forward to the tech-stack step).
- FR-002: Saver can sign in with their username and password. Priority: must-have
  > Socrates: Counter-argument considered: "username + password is the weakest option
  > for financial data." Resolution: kept. The stored data is amounts and goal names
  > only — no account numbers, no real balances during the demo phase. The weakness is
  > accepted knowingly for a population of a dozen to several dozen users.
- FR-003: Saver can change their own password. Priority: must-have
  > Socrates: Counter-argument considered: "one more form the 3-week MVP doesn't need —
  > the admin-issued password works fine forever." Resolution: kept. Because the admin
  > now issues the initial password, omitting this would leave the admin holding working
  > credentials for every saver's ledger indefinitely, which directly contradicts the
  > guardrail that the admin never sees a saver's goals, balances or transactions.
- FR-004: Admin can view the list of usernames. Priority: must-have
  > Socrates: Counter-argument considered: "it leaks membership — savers didn't consent
  > to being enumerable." Resolution: kept, but flagged — the admin role is acknowledged
  > as holding more power than the product strictly needs (see `## Open Questions`).
  > The admin creates the accounts in the first place, so the membership list is not new
  > knowledge to them.
- FR-005: Admin can delete a user account together with its goals, places (and their status log) and transactions, regardless of goal balance. This is the admin-only exception to the append-only and zero-balance rules. Priority: must-have
  > Socrates: Counter-argument considered: "deletion should be self-service — the saver
  > should be able to delete their own account." Resolution: kept as admin-only;
  > self-service deletion is explicitly out of MVP scope, consistent with admin-only
  > creation.

  > Dropped after Socrates, and re-confirmed when account creation moved to the admin:
  > admin-triggered password reset. The admin now has a set-a-password form at creation
  > time, so the marginal cost is small — but adding reset would re-expand a role whose
  > stated boundary is "create, list, delete, nothing else," and would hand the admin a
  > standing route into any ledger. Consequence: a forgotten password is an unrecoverable
  > account — the only remedy is admin deletion and re-creation.

### Goals
- FR-006: Saver can create a goal with a name and a creation date and time the saver types. A goal starts at zero and has no starting amount; money enters through a deposit. The creation time is the earliest time an entry for the goal or its closing can carry. Priority: must-have
  > Socrates: Counter-argument considered: "a starting amount with no transaction behind
  > it is unexplained money in the ledger." Resolution: revised — the starting amount was first
  > recorded as an initial deposit, so every balance is explained by its transactions. Revised again
  > 2026-12-10: the starting amount is removed altogether. A goal is a name and a typed creation
  > time, and every cent in it arrives through a deposit that names a place and a time.
- FR-007: Saver can close a goal whose balance is zero, at a closing date and time the saver types (never in the future, later than the goal's creation and its latest entry). A closed goal leaves the active list, accepts no further entries and cannot be reopened; its transactions stay on record, and the goal is renamed `<name> (closed on <date>)` so its original name can be reused. Admin account deletion (FR-005) is the only route that removes goals. Priority: must-have
  > Socrates: Counter-arguments considered (deletion destroys audit history; archive
  > would be safer; the zero-balance precondition pushes work onto the saver).
  > Resolution: superseded by closing. The goal is kept on record rather than removed, so
  > the audit history survives and the zero-balance precondition stays. Revised 2026-12-10: the
  > closing time is typed like every other entry time, so it cannot rewrite history before the
  > goal's last entry.
- FR-008: Saver can see the current balance of every goal and the total across all goals. Priority: must-have
  > Socrates: Counter-arguments considered (the total invites a reconciliation the app
  > can't perform; a total exceeds "extremely simple"). Resolution: stands as written.
- FR-009: Saver can open a History page that shows the account's history across every action — money changes (deposit, withdrawal, interest, fee), goal actions (opening, closing) and place actions (opening, retiring, reactivating) — and filter it by places, goals, a date range and three action categories (place actions, goal actions, money changes; at least one must be ticked). The places filter is All, All active, All retired, Select active or Select retired, and the goals filter is All, All open, All closed, Select open or Select closed; a "Select" mode names exactly one place or goal. The filters are independent axes: goal actions follow only the goals filter, place actions only the places filter, and money changes follow both, so a goal's opening is never hidden by a place filter. Status modes use the status now. The dates are inclusive Polish-local days. The history is grouped by day, days newest first, and lines inside a day latest first; lines of the same minute are ordered by the order they were recorded, the later recorded on top. An interest or fee appears once per receiving goal with that goal's share and the entry's one message; under a goal filter only that goal's line appears. Only days with at least one shown line are listed. Priority: must-have
  > Socrates: Counter-arguments considered (interest splits make per-goal history noisy;
  > history is a report by another name; account-wide would be the more useful axis).
  > Resolution: stands as written for the noise and the report objection; revised 2026-12-17 to the
  > account-wide axis the last objection asked for. The per-goal transaction list is replaced by one History
  > page over every action, because the saver wants goal and place actions in the same order as the money.

  > Dropped after Socrates: the requirement that a saver create at least one goal before
  > using the product. It doesn't remove the zero-goal empty state — closing a goal can
  > return a saver to it — so the forced onboarding step buys nothing. Consequence: the
  > product must handle the zero-goal state as a first-class empty state.

### Money movements
- FR-010: Saver can record a deposit against a chosen goal and place, at a date and time the saver types in Polish local time; the time is required and never defaulted. Priority: must-have
  > Socrates: Counter-arguments considered (one deposit often funds several goals;
  > manual entry keeps the spreadsheet burden; no transaction date blocks bank
  > reconciliation). Resolution: revised 2026-12-02 — the saver enters the time, but it
  > cannot be in the future, and back-dating is bounded per goal and place (see Business logic; per-place on
  > 2026-12-02, refined to goal-and-place by the user on 2026-12-03), so it
  > cannot retroactively alter a split that already happened. Revised 2026-12-10: "blank = now" is
  > removed; a blank time is refused on the field, so no entry carries a time the saver did not choose.
- FR-011: Saver can record a withdrawal from a chosen goal and place, up to that goal's balance in that place, at a date and time the saver types (required, never defaulted). Priority: must-have
  > Socrates: Counter-arguments considered (the per-goal cap blocks withdrawals spanning
  > goals; rejecting is unhelpful; blocking negatives is paternalistic). Resolution:
  > stands as written — the non-negative guardrail wins.
- FR-012: Saver can record an interest capitalization against one active place at a date and time the saver types (required, never defaulted), distributed across the goals holding money in that place, in proportion to each goal's balance there. Priority: must-have
  > Socrates: Counter-argument considered: "rounding is undefined — splitting an amount
  > across goals leaves a fractional cent." Resolution: revised — each share rounds down
  > to the cent and the remainder goes to the goal with the largest balance, so the
  > split sums exactly to the amount entered.
- FR-013: Saver can record an account maintenance fee against one active place through the same "Add interest/fee" entry as interest, choosing the type and typing the date and time (required, never defaulted), deducted from the goals holding money in that place in proportion to each goal's balance there, with the remainder taken oldest goal first (by goal creation time, then id) and spilling into the next goal when a goal has no room. Priority: must-have
  > Socrates: Counter-argument considered: "this is FR-012 with a sign flip and shouldn't
  > be a separate FR." Resolution: kept as a separate FR, but recorded through one
  > "Add interest/fee" entry with a type choice (interest or fee), since both share one
  > proportional rule. A fee larger than the total across all goals is rejected, and a fee
  > is never clamped to what a goal holds.

### Places and times
- FR-014: Every date and time the product stamps on an action — a deposit, a withdrawal, an interest or fee entry, a goal's creation and closing, a place's creation, retiring and reactivating — is typed by the saver in Polish local time (Europe/Warsaw). No such time is ever defaulted or prefilled: a blank time is refused with a message on the field, and the only comparison with server time is that a typed time cannot be in the future. A refused time is never a bare "no": the error names the time that would be accepted (taken from the binding, that is the latest, bound; a future time names the current time, a future lookup date names today). Within one place a deposit and a withdrawal also cannot share a minute, so the mixed-kind order never depends on which was recorded first. Priority: must-have
  > Socrates: Counter-argument considered: "blank = now is a convenience the saver will miss on
  > every deposit made the same minute." Resolution: kept as required. A defaulted time silently
  > decides where an entry falls among the bounds below, and a saver who types the time sees why an
  > entry is refused. The extra typing is accepted for a ledger entered by hand a few times a week.
- FR-015: Saver can add a place with a name and a creation date and time the saver types, from the same "Add goal/place" page that creates goals. A deposit, withdrawal, interest or fee names a place, and an entry is never dated before its place was opened or last reactivated. Priority: must-have
  > Socrates: Counter-argument considered: "places are just a label on a deposit and a name field
  > is enough." Resolution: kept with a creation time, because a place has a status over time (FR-016)
  > and the lookup (FR-017) must know whether it existed on a given date.
- FR-016: Saver can retire a place that holds no money and later reactivate it, each on its own confirmation page that requires a typed date and time. The time must be later than the place's last status change; a retiring time must also be later than the place's latest entry. Every change is kept as a status log, so a place's status on any past date can be read back. A retired place takes no entries. Priority: must-have
  > Socrates: Counter-argument considered: "a retired flag is enough; a log is more than the
  > product needs." Resolution: kept as a log. The lookup (FR-017) reports a place's status as of a
  > chosen date, which a single flag cannot answer once a place has been retired and reactivated.
- FR-017: Saver can open a Places deposit lookup for a date (Polish time, not in the future, today by default) and see each place that existed on that date with its status (Active or Inactive) as of that date and one balance column picked by the date: for a past date its largest balance that day, and for today its current balance together with Retire or Reactivate (today's largest balance is only final the next day). A status drop-down next to the date narrows the rows to All, Active or Inactive places, by status as of the selected date. The largest balance is the highest running balance of the place across that day's entries, counting the balance carried in from before the day; a place with no entry on the chosen day shows the balance it carried in (0.00 when it held nothing), not a dash. Priority: must-have
  > Socrates: Counter-argument considered: "the earlier minimum and maximum single deposit per
  > place is the more natural question." Resolution: replaced on 2026-12-10. The largest balance the
  > place held on the day answers what the saver actually wants to know — how much sat at that place —
  > and counts interest, fees and withdrawals as well as deposits. Revised 2026-12-17: the lookup shows one
  > balance column picked by the date, and the All / Active / Inactive link row became a drop-down.

### History and messages
- FR-018: Every action that stamps a time (FR-014) carries an optional message of at most 200 characters, typed next to the time, like a bank transfer title. The message is shown on the action's History line and in the download. An interest or fee entry has one message, shown on each of its per-goal lines. Messages are free text and never reach the split arithmetic. Priority: must-have
  > Folded in from the roadmap item S-12 (`transaction-message`) on 2026-12-17: optional, 200 characters, one
  > message per interest or fee entry.
- FR-019: Each day of the History (FR-009) ends with two end-of-day summaries that ignore the three category boxes. The **Goals summary** for day D has a block for each filtered goal that has a place row, and a place row is shown where the goal's balance in that place at the end of D is not zero or where the goal had a money change there on D, so the day a balance drops to 0.00 the place still shows as 0.00, and from the next day it is gone (a goal closed on D with a change that day still shows). Under Show places: All only, an open goal with no place row (created before the end of D and not closed by then, for example a new goal or one emptied on an earlier day) shows one placeholder row, place — with 0.00 and no `Total`; under every other place mode a goal with no place row is left out, and so is a goal closed on D with no change that day. A `Total` line, the sum of the block's place rows, follows only when the block lists 2 or more rows, whatever the filter and even when every row is 0.00. The **Places summary** for day D lists every filtered place that exists on D, whatever it holds, each with the sum of the filtered goals' balances in it at the end of D: a place exists from the day it was opened, is still listed on the day it is retired, and is not listed after that (a place retired before D and reactivated by the end of D is listed again); a `Total` line follows only when it lists 2 or more rows. A summary with no rows is empty. An active place always shows its whole history. The status filters judge goals and places by their status now, on every day shown, so a goal closed now is left out of the days before it closed and a place retired now is left out of the days when it was still active; balances there can therefore be lower than what the bank held (under All open, a goal closed now is left out, so a place shows only the open goals' share). Priority: must-have
- FR-020: Removed 2026-12-22 (S-16). The History option that narrowed an active place to its latest opening or reactivation no longer exists; an active place always shows its whole history (see FR-019). The number is not reused.
- FR-021: Saver can download the filtered History as a JSON file with the same data and order as the page. The file is an attachment named `<username>-history-<dd-mm-yyyy>.json` (today's Polish date), a list of days keyed by `dd-mm-yyyy` holding the lines keyed by `hh-mm` (money change, goal action or place action, with its goal, place, action, amount and message) followed by the Goals and Places summaries. Amounts are exact two-decimal values, never floats. Priority: must-have

## Non-Functional Requirements

- Any action the saver takes is visibly acknowledged in under a second over a home
  internet connection.
- A saver's goals, balances and transactions are never visible to any other account,
  including the admin.
- The product refuses to start unless an admin credential has been supplied by the
  operator; it never falls back to a default or built-in admin password.
- No recorded transaction is lost once the saver has seen it confirmed.
- The product remains usable on the latest two major versions of the mainstream desktop
  browsers.

## Business Logic

When account-level money arrives or is taken — interest or fees — the app splits it
across the goals holding money in the chosen place, in proportion to each goal's balance
in that place at that moment, so a single pooled account behaves like separate per-goal
accounts.

The rule consumes two things the saver supplies: the amount of the account-level event
(the interest the bank paid, or the fee it charged) and the chosen active place, whose goal balances
are read as they stand at the instant the entry is recorded. Its output is a per-goal adjustment for
every goal holding money in that place, positive for interest and negative for a fee. Goal-level movements —
deposits and withdrawals — bypass the rule entirely: the saver names the goal and the place and the
full amount lands there; a withdrawal is capped by the goal's balance in that place.

Amounts are currency-agnostic whole minor units with two decimal places of
presentation; no currency is named by the product. The two account-level entries share the
proportional idea but round differently:

- **Interest** (a positive amount): each share is proportional to the balance the goal holds in the
  chosen place, rounded down to the smallest unit, and the leftover remainder is assigned to the goal
  holding the largest balance in that place, so the shares sum exactly to the amount entered and no
  money is created.
- **Fee** (a negative adjustment): each share is proportional to the balance the goal holds in the
  chosen place and its floor is rounded down to the smallest unit, and the leftover remainder is taken
  oldest goal first (by goal creation time, then id), each goal giving up no more than its balance in
  that place after its floor share. When an older goal cannot absorb its full room, the rest spills to
  the next goal. The fee shares sum exactly to the fee entered, and no goal goes negative.

Two entries are refused rather than approximated: an interest or
fee entry made while every goal balance in the place is zero (there is no proportion to split by),
and a fee larger than the place's total across its goals (it would drive a goal below zero). A retired
place takes no entries.

The saver encounters the rule as a single entry — they type the amount
the bank gave or took, choose the entry type and the place, and type the time — after which every
affected goal's balance in that place updates and the entry appears in each affected goal's history.

Every action that stamps a time — an entry, a goal's creation or closing, a place's creation, retiring or
reactivating — takes a time the saver types in Polish local time. None is defaulted, and a blank is refused.
A time is never in the future. Back-dating is bounded by what the action changes, and every bound is strict:
the time must be at least one minute later than the bound, so two actions in one scope never share a minute.
Entries of unrelated scopes can share a minute; they read back in the order they were entered (`Entry.id`, then
`Transaction.id`). Every error names the time that would be accepted: the latest of the bounds that apply to the
action (not merely the first one that fails), and for a future time the current time.

- A goal's creation time bounds everything for that goal: no entry for it and not its closing can be
  dated at or before it (cut to the minute).
- A deposit or withdrawal changes one goal in one place. Its time must be later than that goal's latest
  entry in that place, and later than the latest interest or fee in that place (those reshaped every goal
  there). Other goals in the same place, and the same goal in other places, are not constrained by it, with
  one exception: within one place a deposit and a withdrawal never share a minute, whichever goals they belong
  to and whichever was recorded first, because their order would otherwise change the place's largest balance
  for the day. Two deposits, or two withdrawals, in one place can still share a minute.
- An interest or fee changes a place as a whole. Its time must be later than the latest entry of any
  goal, of any kind, in that place. Once one exists, nothing at that place can be dated before it; other
  places are unaffected.
- A place's status changes bound the entries at it: no entry can be dated at or before the place's latest opening
  or reactivation. A retiring or reactivating time must be later than the place's last status change, and a
  retiring time must be later than the place's latest entry.
- A goal's closing time must be later than its latest entry.

Closed goals count toward these bounds. No interest or fee split can therefore be invalidated by a later
back-dated entry: every goal's balance at the time of a place-wide entry equals the balance it was split on.

## Access Control

Two roles: **saver** (ordinary user) and **admin** (a single permanent account).

There is no self-service signup. Accounts exist only because the admin created them: the
admin supplies a unique username and an initial password and hands those credentials to
the saver out of band. An unauthenticated visitor can reach the sign-in screen and
nothing else — there is no registration route to reach.

Sign-in is by username and password. No email address, no verification, no third-party
or federated sign-in, no passwordless flow. A saver can change their own password, which
is what stops the admin-issued initial password from remaining a permanent back door
into the saver's ledger.

The admin's own username and password are supplied by the operator at startup rather
than set inside the product. The configured admin username is reserved — the admin
cannot create a saver under it — and the admin account cannot be deleted. If no admin
credential is supplied, the product refuses to start; there is no default or built-in
admin password.

A saver sees and acts on their own goals, balances and transactions only. There is no
sharing between savers.

The admin can: create a user, list users (usernames only) and delete a user. The admin
cannot see any user's goals, balances or transactions, and cannot perform any other
action on another account. There is no password reset — dropped during the Socrates
round and re-confirmed when creation moved to the admin — so a forgotten password leaves
the account unrecoverable; the only remedy is deletion by the admin and re-creation.

## Non-Goals

- **No self-service signup** — accounts exist only because the admin created them; the
  population is closed and known, so an open registration form adds only an abuse
  surface.
- **No password reset or recovery path** — neither self-service nor admin-triggered; a
  forgotten password is remedied by deleting the account and re-creating it.
- **No bank integration or automatic transaction import** — manual entry is the
  deliberate design; it keeps the product tiny and avoids the hardest part.
- **No editing or deleting past deposits and withdrawals** — recorded history is
  append-only; a mistake is corrected with a new entry. Exception: admin account deletion
  (FR-005) removes a saver with all their goals, places, place status log and transactions regardless of balance;
  closing a zero-balance goal (FR-007) keeps its transactions on record.
- **No unbounded back-dating** — the saver types every entry time (no default), but it is never in the
  future and never at or before the goal's creation time. A deposit or withdrawal must be later than the
  latest entry of the same goal in the same place, and than the latest interest or fee in that place; an
  interest or fee must be later than the latest entry of any goal in its place; a deposit and a withdrawal in one place never share a minute; no entry can be at or before
  its place's latest opening or reactivation; a place is retired or reactivated only later than its last
  status change (and a retiring only after its latest entry); a goal is closed only later than its latest
  entry. A late entry therefore cannot retroactively change a past split, while other goals and other
  places stay open to back-dated entries.
- **No charts** — the interface shows goal balances, the total, and the History with its end-of-day
  summaries (FR-019) and JSON download (FR-021); there are no graphs, and no other report or export format.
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

1. **Is the admin role larger than the product needs?** — Resolved during shaping: yes,
   and accepted. The admin creates every account (and therefore knows each saver's
   initial password), can enumerate usernames, and can irreversibly destroy any
   account's history with no undo (the saver's own History download, FR-021, is the only export). Two things bound it: the saver can
   change their own password, and the admin has no reset path to re-take it. This is
   acceptable because the multi-user deployment is a learning project / demo holding
   mocked data; the intended real-world use has no accounts and no admin at all. Owner:
   user. Block: no.
2. **What is the account-recovery story?** — Resolved during shaping: there is none, and
   that is accepted. With no email and no password reset, a forgotten password leaves
   the ledger unrecoverable; the remedy is admin deletion and re-creation. Same
   rationale: demo data, and the eventual single-user mode removes authentication
   entirely. Owner: user. Block: no.
3. **Which user stories cover the remaining functional requirements?** — The input
   carried a single Given/When/Then story (US-01, the proportional interest split).
   FR-001 through FR-011 and FR-013 to FR-017 have no story and therefore no acceptance criteria.
   Owner: user. Block: no (FRs are testable on their own, but the acceptance bar for
   account creation, sign-in, password change, goal lifecycle, deposits, withdrawals and
   fees is unstated).
