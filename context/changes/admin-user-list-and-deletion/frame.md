# Frame Brief: Admin user list and deletion

> Framing step before /10x-plan. This document captures what is *actually*
> at issue, separated from what was initially assumed.

## Reported Observation

The Django admin already lists saver usernames. Deleting a saver from the admin is blocked
when that saver has any goal, including a zero-balance goal.

## Initial Framing (preserved)

- **User's stated cause or approach**: Not stated. The request describes a dependency
  ("deletion depends on existing goals of the saver"), not a cause.
- **User's proposed direction**: Implied, not stated: make admin deletion work for savers
  who have goals.
- **Pre-dispatch narrowing**:
  - Which savers are blocked: "any saver with at least one goal, even a zero-balance one".
  - Balance outcome: "the account and its money are removed together (FR-005 as written)".
  - Admin visibility: "counts or IDs are acceptable; names and balances are not".

## Dimension Map

The observation could originate at any of these dimensions:

1. **Database guard** — `Goal.saver` and `Transaction.goal` are `on_delete=PROTECT`
   ([models.py](ledger/models.py)). Any goal row blocks the user delete, regardless of balance.
   ← mechanism of the observation
2. **Admin permission layer** — `ProtectedUserAdmin.has_delete_permission` only refuses the
   protected admin ([admin.py](ledger/admin.py)). Ordinary savers are deletable.
3. **Ledger service/policy** — `delete_goal` enforces the zero-balance rule for goals
   ([goals.py](ledger/goals.py)). No admin deletion path uses it or any equivalent rule.
4. **Written rules** — FR-005 requires admin deletion with goals and transactions; the
   append-only rule and FR-007 allow goal history to go only at zero balance.
5. **Admin confirmation page** — Django's delete view lists related objects, which is the
   admin's view of a saver's goals ([Django utils.py](.venv/lib/python3.12/site-packages/django/contrib/admin/utils.py)).

## Hypothesis Investigation

Investigated directly by reading the code and docs. The surface is small and already read, so
no sub-agents were dispatched.

| Hypothesis | Evidence | Verdict |
| --- | --- | --- |
| 1. Database guard blocks deletion | [models.py](ledger/models.py): `Goal.saver` and `Transaction.goal` are `PROTECT`. Explains "any goal, even zero balance" exactly. | STRONG |
| 2. Admin permission layer blocks deletion | [admin.py](ledger/admin.py) allows savers' delete. [test_admin_http.py:122](ledger/tests/test_admin_http.py) deletes a goal-less saver successfully. | NONE (ruled out) |
| 3. Ledger policy is missing on the admin path | [goals.py](ledger/goals.py) `delete_goal` carries the zero-balance rule. The admin path bypasses it, since the built-in admin delete calls the ORM directly. | STRONG as a gap; WEAK as the cause |
| 4. Written rules contradict FR-005 | [prd.md:116](context/foundation/prd.md) (FR-005) vs [AGENTS.md:35-38](AGENTS.md) ("append-only… only then" a zero-balance goal) and [prd.md:134](context/foundation/prd.md) (FR-007). [shape-notes.md](context/foundation/shape-notes.md) "goal deletion semantics": a goal is deleted only at zero balance. | STRONG (direct contradiction) |
| 5. Admin page exposes goal data | Django `get_deleted_objects` ([utils.py:145-174](.venv/lib/python3.12/site-packages/django/contrib/admin/utils.py)) shows unregistered related models as `verbose_name: obj`. `Goal` and `Transaction` have no `__str__`, so the page shows `Goal object (<pk>)` plus counts, with no names or amounts. Source-read, not run in a browser. | PRESENT, acceptable under the "counts OK" answer; becomes a leak if a `__str__` with the name is added |

## Narrowing Signals

- **"Any goal, even zero balance"** rules in the database guard (hypothesis 1) and rules out any
  balance-based explanation. The block is structural, not a balance check.
- **"Money goes with the account"** is the decisive signal. It departs from the ledger's written
  rule (hypothesis 4), so the requested behaviour cannot be planned as a code-only change.
- **"Counts OK"** accepts the current built-in page, which shows only counts and pks. It answers
  [roadmap.md](context/foundation/roadmap.md) S-09 unknown 3 for the built-in page.

## Cross-System Convention

- **Ledger rule** ([AGENTS.md:35-38](AGENTS.md)): transactions are append-only; the one exception
  is a zero-balance goal's history. The leading hypothesis (hypothesis 4) matches this convention
  being in conflict with FR-005. No other source sanctions deleting money-bearing history.
- **Framework-surface lesson** ([lessons.md](context/foundation/lessons.md), "Enumerate what a
  reused framework surface grants"): the built-in admin delete page is the same class of surface.
  It enumerates related objects, so its visibility has to be checked as part of this change.
- **Prior admin change** ([archive, 2026-10-02](context/archive/2026-10-02-admin-creates-saver-account/plan.md)):
  `ProtectedUserAdmin` overrides only what the requirement needs. The same narrowness applies here.

## Reframed (or Confirmed) Problem Statement

> **The actual problem to plan around is**: FR-005 requires admin deletion to remove a saver's
> money-bearing history, but the ledger's written rules allow goal history to be removed only at
> zero balance. No rule yet says which one wins. The database guard is working as the rules were
> written; the open question is the rule, not the foreign key.

Changing the `on_delete` behaviour would make the delete succeed, but it would silently destroy
balances. It would also reach the admin-rotation `.delete()` in
[admin_identity.py:149](ledger/admin_identity.py), which currently relies on the same guard. The
rule decision has to come first.

## Confidence

- **HIGH** — the conflict is in the written sources (PRD FR-005 and FR-007, AGENTS.md, shape-notes)
  and the code confirms the guard. The user's answer is decisive.
- Detail with lower confidence: the built-in delete page content, from Django source reading and
  not a browser run. It does not affect the reframe.

## What Changes for /10x-plan

The plan should start with a rule decision, not with the deletion mechanism. Either FR-005 stands
and the append-only rule, FR-007 and the shape-notes goal-deletion decision are amended to match,
or deletion stays refused until balances are zero. Your answer points to amending the rules. The
plan then covers the admin deletion path, the admin-rotation caller, and the admin visibility limit
(pk and counts only; `Goal` must not gain a name-bearing `__str__` on the admin path).

## References

- Source files: [models.py](ledger/models.py) (`Goal.saver`, `Transaction.goal`),
  [admin.py](ledger/admin.py) (`ProtectedUserAdmin.has_delete_permission`),
  [goals.py](ledger/goals.py) (`delete_goal`),
  [admin_identity.py:149](ledger/admin_identity.py) (`sync_admin_account` `.delete()`),
  [test_admin_http.py:122](ledger/tests/test_admin_http.py)
- Rules: [prd.md:116](context/foundation/prd.md) (FR-005), [prd.md:134](context/foundation/prd.md)
  (FR-007), [AGENTS.md:35-38](AGENTS.md), [shape-notes.md](context/foundation/shape-notes.md)
- Roadmap: [roadmap.md:317-333](context/foundation/roadmap.md) (S-09 and its unknowns)
- Related research: none
- Investigation tasks: none (direct investigation)
