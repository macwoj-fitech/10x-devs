# Frame Brief: Admin creates a saver account (S-01)

> Framing step before /10x-plan. This document captures what is *actually*
> at issue, separated from what was initially assumed.

## Reported Observation

Django's built-in admin already serves a page that creates a user from a username
and an initial password — which reads as FR-001 verbatim — yet roadmap slice S-01
(`admin-creates-saver-account`) is still `proposed`.

## Initial Framing (preserved)

- **User's stated cause or approach**: The slice is already complete; the built-in
  Django admin covers it.
- **User's proposed direction**: Confirm that, and close S-01 rather than build anything.
- **Pre-dispatch narrowing**: Both leading concerns at once — "the add-user page already
  does what FR-001 describes, so S-01 may be redundant work" *and* "the admin's user
  screens show far more than FR-001 — staff flags, superuser, groups, permissions".
  Verification status: performed by the owner on FROG, and by an agent locally. A "saver"
  is defined purely by exclusion — any `auth.User` row that is not the configured admin.

## Dimension Map

The observation could originate at any of these dimensions:

1. **Capability** — the built-in add page doesn't actually satisfy FR-001 end to end.
2. **Role surface** — the admin's user screens grant powers FR-001 never asked for. ← initial framing (2)
3. **Saver definition** — "not the admin" stops being a reliable test of saverhood.
4. **Privacy guardrail** — the built-in admin becomes a window into saver data.
5. **Evidence** — nothing in-repo proves or protects the delivered behaviour. ← initial framing (1), inverted

## Hypothesis Investigation

| Hypothesis | Evidence | Verdict |
| --- | --- | --- |
| **1. Capability** — the add page doesn't satisfy FR-001 | Django 5.2's `add_fieldsets` is exactly `username, usable_password, password1, password2` (`.venv/.../django/contrib/auth/admin.py:64-71`) — unique username + initial password, i.e. FR-001 verbatim. `ProtectedAdminUserCreationForm` attaches the reserved-name rule (`ledger/admin.py:11-16`). Confirmed working live on FROG by the owner. **One real hazard**: the `usable_password` radio calls `set_unusable_password()` (`.venv/.../django/contrib/auth/forms.py:194-224`), minting an account that can never sign in — and the PRD has no reset path (`context/foundation/prd.md:228-235`), so that account is unrecoverable at birth. | **WEAK** (capability present; one create-time trap) |
| **2a. Role surface — impersonation via password overwrite** (leading instance) | Django's `UserAdmin.get_urls()` registers `<id>/password/` → `user_change_password` (`.venv/.../django/contrib/auth/admin.py:100-107`), gated only by `has_change_permission` (`:152-155`), which a superuser always passes. `ProtectedUserAdmin` (`ledger/admin.py:19-26`) does not touch it. The admin can set any saver's password, then sign in as that saver and read their goals, balances and history. **Invisible to every existing check**: the privileged-row count is unchanged, so `check_admin_in_sync` (`ledger/admin_identity.py:66-83`) and `sync_admin_account` both see a correct single admin and the app starts cleanly. Voids the PRD's own stated rationale for FR-003 — the admin must not be "holding working credentials for every saver's ledger indefinitely" (`context/foundation/prd.md:104-109`) — and the guardrail at `:228-235`. Same shape, same invisibility: renaming a saver (locks them out; no reset path exists) and `is_active=False`. | **STRONG** |
| **2b. Role surface — privilege promotion** (demoted after owner objection) | Stock `UserAdmin.fieldsets` renders `is_active, is_staff, is_superuser, groups, user_permissions` on the **change** form (`.venv/.../django/contrib/auth/admin.py:47-63`); `fieldsets` is not overridden. `guard_admin_integrity`'s three branches are each gated on `was_protected` or `becomes_reserved_name` (`ledger/admin_identity.py:50-62`), so a saver keeping their own username trips none and the save succeeds. **But the one-admin invariant contains the security consequence** (see Narrowing Signals): the next bare restart finds two privileged rows and the app refuses to start; the next `migrate` deletes the promoted row outright (`ledger/admin_identity.py:126-134`, `ledger/apps.py:20`). Not a silent escalation — a self-inflicted outage or a silently deleted saver, whose ledger will cascade once S-03/S-04 add the FKs. No test exercises a promotion performed this way. | **WEAK as a security hole; STRONG as an availability/data-loss footgun** |
| **3. Saver definition** — "not the admin" is unreliable | Only predicate is `is_protected_admin()`, comparing against the *configured* name, not actual privilege (`ledger/admin_identity.py:14-15`). The owner has deliberately chosen definition-by-exclusion, and `check_admin_in_sync()` (`ledger/admin_identity.py:60-83`) already guards the rotation-drift case F-02 found live. Adequate as decided — **except** that dimension 2 lets a row be both "a saver" and `is_superuser`. | **WEAK** (sound as decided; only dimension 2 undermines it) |
| **4. Privacy guardrail** — admin sees saver data | `ledger/models.py` is empty; only `User` is registered (`ledger/admin.py:28-29`), so there is nothing to leak today. No test, lint rule or CI step would fail if `Goal` were registered later — searched `ledger/tests/`, `pyproject.toml`, `.github/workflows/tests.yml`. The roadmap already assigns this obligation to S-03 (`context/foundation/roadmap.md`, S-03 Risk). | **WEAK** (real, but not S-01's; already owned by S-03) |
| **5. Evidence** — nothing proves the behaviour | Zero tests create a *saver*. `ProtectedAdminUserCreationFormTests` asserts rejection of the reserved name only, never a successful `save()` (`ledger/tests/test_admin_identity.py:138-160`). No test asserts a created row lands `is_staff=False`. No runbook step covers `/admin/auth/user/add/` — `local-to-vps-deploy-instruction.md:64-65` covers only the admin's own account. | **STRONG** |

## Narrowing Signals

- **The owner has already run the thing.** Account creation was exercised on FROG and
  locally. Capability is not in question — which removes the only reading under which
  "build the saver-creation form" would be real work.
- **F-02 deferred this surface to S-01 in writing.** `plan-brief.md:50-51` lists "the
  saver-creation form (S-01)" as out of scope; `plan.md:96-97` leaves the user form
  untrimmed because "removing them is cosmetic and belongs with S-01's account-creation
  UI"; `reviews/impl-review.md:41` records the open blind spot: "Haven't checked whether a
  planned future feature (S-01/S-09) expects to edit this row via the admin UI." S-01 is
  therefore not an empty slice — it is the slice F-02 hung its leftovers on.
- **"Saver = not the admin" is a decision, not a gap.** This ruled dimension 3 out as a
  problem in its own right, and simultaneously raised the stakes on dimension 2: if the
  admin can set `is_superuser` on a saver, the exclusion definition no longer describes
  what that account can do.
- **A blind cross-check reached "test coverage only."** An independent agent, given the
  observation with no hypothesis named, reported verdict (ii) "mostly satisfied, add a
  test" and did **not** surface the change-form surface — even when asked for risky or
  inconsistent findings. Treated as a miss rather than a contradiction: its claim rests on
  a reading of `add_fieldsets` that I verified directly, and the fields it overlooked are
  on `fieldsets`, a different attribute it never quoted.
- **Owner objection (2026-10-02), verified and partially upheld.** The owner challenged
  dimension 2 on the grounds that exactly one admin account is a hard, start-time-enforced
  requirement. Re-investigated; all of it holds: the single-admin invariant
  (`ledger/admin_identity.py:126-134`), the boot gate `check_admin_in_sync()` called from
  `money_allocation/wsgi.py:17-19` and from `manage.py check_admin_sync` in the VPS
  `start_pre()`, the F7 refusal to promote a config collision
  (`ledger/admin_identity.py:114-120`), and tests for all of it —
  `CheckAdminInSyncTests`, `test_refuses_to_promote_an_existing_saver_when_an_admin_already_exists`,
  `test_raises_when_the_configured_username_was_rotated_without_a_migrate`,
  `test_sync_runs_on_post_migrate_after_forced_gc`. **Effect on the frame**: the promotion
  example is demoted (2b) — it is detected, not silent. **What survives is 2a**, which the
  invariant cannot observe at all, because overwriting a saver's password leaves the
  privileged-row count at exactly one. The objection sharpened the finding rather than
  dissolving it: the boundary that is unenforced is *impersonation*, not *escalation*.
- **A sub-agent claim was rejected against source.** One report stated a promoted saver
  "remains `is_superuser=True`, no error raised" at the next `migrate`. Refuted by reading
  `ledger/admin_identity.py:126-134` — `.exclude(pk=user.pk).delete()` removes it. The
  source was taken over the report.
- **Decision taken by the owner, 2026-10-02 — the lockout is a product property.** The
  handover flow is: admin creates the account with a known password, hands the credentials
  over, the saver signs in and changes the password. **"Once handed over, the admin cannot
  get back into the account — only delete it"** is hereby a requirement of this product, not
  an aspiration. Two factual corrections established en route, both verified against
  installed source, and both of which the plan must respect:
  1. `AdminPasswordChangeForm` has only `password1`/`password2` — **no `old_password` field
     and no `clean_old_password`** (`.venv/.../django/contrib/auth/forms.py:567-580`). The
     old-password check belongs to `PasswordChangeForm` (`:543-564`), which is the
     *self-service* form S-02 will wire. The admin route never asks for the current
     password, so today the lockout does not hold.
  2. The admin's password-reset view is the **only** way an admin can set a saver's
     password — the change form's `password` field is a `ReadOnlyPasswordHashField` with
     `disabled=True` (`.venv/.../django/contrib/auth/forms.py:69-78,293-299`).

  Consequence for S-02: its implementer will wire `PasswordChangeForm` and may reasonably
  assume the old-password check closes the door. It does not; the admin route bypasses it.
- **Second decision, 2026-10-02 — promoting a saver to staff/superuser is prohibited.**
  Not "detected", not "self-healing at the next migrate" — prohibited. This re-promotes 2b
  from a footgun back to in-scope work, and rules out the narrowest option that was on the
  table (removing only the `<id>/password/` route), since that leaves `is_staff` /
  `is_superuser` editable on the change form.

  **Layer question the plan must answer**: `has_change_permission` is consulted by
  `ModelAdmin` views only, so an object-scoped override prohibits promotion *in the admin
  UI* but is not an invariant — a shell session, data migration or any later
  `saver.is_superuser = True; saver.save()` passes straight through. This project already
  draws that distinction deliberately for deletion: `has_delete_permission`
  (`ledger/admin.py:22-25`) is the UI layer, `guard_admin_deletion` (`pre_delete`,
  `ledger/admin_identity.py:27-31`) is the rule that holds "from any code path". The
  equivalent home for a promotion prohibition is a fourth branch in `guard_admin_integrity`
  (`pre_save`), with the permission override layered on top.

  **Compatibility point to verify, not assume**: such a branch must not break
  `sync_admin_account`'s legitimate bootstrap promotion. Reasoning says it won't — that path
  adopts a row found by `get_or_create(username__iexact=ADMIN_USERNAME, ...)`
  (`ledger/admin_identity.py:88-91`), so `is_protected_admin(old)` is already `True` before
  the flags are flipped and a "non-protected row may not gain privilege" branch never fires.
  `test_still_adopts_a_non_staff_row_at_first_boot` is the existing test that would catch it
  if that reasoning is wrong.

## Cross-System Convention

Django's own convention is that `UserAdmin` is an *operator* console for staff-managed
sites, so it exposes the full permission model by default; projects that use `auth.User`
for end users normally override `fieldsets`/`get_fieldsets` to cut the permissions block.
This project's PRD defines a strict two-role model with no permission system at all
(`context/foundation/prd.md:228-235`), and the roadmap already names the structural fix —
"a purpose-built console would make that boundary structural instead of a convention" —
parking it as the **first candidate to unpark** (`context/foundation/roadmap.md`, Parked).
The leading hypothesis matches the convention: reuse is fine, unnarrowed reuse is not.

## Reframed (or Confirmed) Problem Statement

> **The actual problem to plan around is**: F-02 already delivered FR-001 by reusing
> Django's user admin, so S-01's real work is not building a creation form — it is
> narrowing the reused surface to the PRD's role boundary and pinning the already-working
> behaviour with a regression test.

The initial framing is **half right, and right about the half that matters most**: there is
no creation form to build, and planning one would be redundant work. But "therefore close
S-01" doesn't follow. Closing it would strand four things no other slice owns:

1. **The admin password-change view** (`<id>/password/`), which lets the admin take working
   credentials for any saver and read the ledger the PRD says they never see. This is the
   load-bearing finding — it is the one item that the single-admin invariant, by
   construction, cannot detect.
2. **Username and `is_active` edits on a saver's row**, which lock a saver out permanently
   in a product with no reset path — likewise invisible to the invariant.
3. **The permissions block on the change form** — the owner has since ruled that promoting
   a saver to staff/superuser is **prohibited**, so this is a requirement, not merely the
   footgun it was downgraded to mid-investigation (one checkbox otherwise refuses the next
   boot or deletes a saver at the next `migrate`).
4. **The absent test**, which is why none of the above was noticed.

S-01 is the only slice positioned to take them — F-02 explicitly said so — and S-09 will
inherit the same reused surface for FR-004/FR-005, so the narrowing decision made here sets
the pattern for that one too.

### How this scope was found (worth knowing before trusting the brief)

The opening question — "isn't this already done?" — turned out to be **correct about the
creation form**, which was never the work. But neither party had the rest of it at the
start: the investigation first led with privilege promotion, which the owner's single-admin
invariant largely contains, and only reached the impersonation route (2a) after that
objection forced a re-run. The second requirement (promotion prohibited outright) came from
the owner too, not from the evidence.

So both of this slice's actual requirements were produced by challenge, not by the initial
sweep. The practical warning for whoever plans or reviews this: the brief's confidence is
high on *verified facts* — every claim here carries a `file:line` that was read, and three
sub-agent claims were overruled against source — but its *scope* was arrived at
adversarially. If a further assumption gets challenged and breaks, that would be consistent
with how the rest of this document was built, not a surprise.

## Confidence

**HIGH**, and raised rather than lowered by the owner's challenge. The decisive claims were
verified directly against installed source rather than taken from a sub-agent:
`add_fieldsets` vs `fieldsets` (`.venv/.../django/contrib/auth/admin.py:47-71`), the
`<id>/password/` route and its permission gate (`:100-107,152-155`), the unguarded path
through every branch of `guard_admin_integrity` (`ledger/admin_identity.py:50-62`), and the
unconditional delete in `sync_admin_account` (`ledger/admin_identity.py:126-134`). Two
sub-agents independently found the evidence gap. Two challenges were run down to specific
artifacts rather than left open: a blind agent that missed the role surface (it never read
`fieldsets`), and a sub-agent claim about `migrate` that the source refutes. The owner's
objection was upheld on its own terms and narrowed the finding — the surviving item (2a) is
orthogonal to the invariant it was raised against, not in tension with it.

## What Changes for /10x-plan

Plan a **narrowing-and-pinning** change, not a build.

The owner has resolved both open product questions (see Narrowing Signals, 2026-10-02):
**"once handed over, the admin cannot get back into a saver's account — only delete it"**
and **"promoting a saver to staff/superuser is prohibited"** are properties of this
product. That converts 2a and 2b from risks into requirements, so the plan's job is to make
both true. Priority order:

1. Enforce both rules. Note the Django trap: a blanket `has_change_permission = False`
   **breaks account creation**, because `_add_view` refuses to add when it returns False
   (`.venv/.../django/contrib/auth/admin.py:126-144`) — that call passes no object, so the
   override must be object-scoped to keep FR-001 working. Removing only the `<id>/password/`
   route is **ruled out** by the second decision. Open for the plan: whether the promotion
   prohibition lives at the model layer (`guard_admin_integrity`, holds on every code path,
   matches the `guard_admin_deletion` precedent) or at the admin-permission layer alone
   (UI only). Side effects to handle: `response_add` forces `_continue` (`:242-256`),
   landing the admin on a read-only page after creating a saver, and any surviving
   `password` field leaves a "Reset password" button that 404s once the route is gone
   (relative URL in `auth/widgets/read_only_password_hash.html`, so no `NoReverseMatch`).
2. Decide what happens to the `usable_password` escape hatch on the add form.
3. Add the regression tests that pin all of it — starting with the one that proves a saver
   can be created at all, one that proves the admin cannot reset a saver's password, and
   one that proves a saver cannot be promoted. Keep
   `test_still_adopts_a_non_staff_row_at_first_boot` green.
4. Amend FR-003's rationale in the PRD only if the enforcement lands short of the stated
   property.

Do **not** plan a bespoke saver-creation form — that work is already delivered. Do **not**
re-litigate the single-admin invariant: it is enforced and tested, and the plan must
preserve it. Dimension 4 (never registering `Goal`/`Transaction`) stays with S-03; note it
as inherited context, not scope. S-09 inherits this narrowing decision for FR-004/FR-005.

## References

- Source files: `ledger/admin.py:11-29`, `ledger/admin_identity.py:14-15,50-62,126-134`,
  `ledger/apps.py:20`, `ledger/models.py` (empty), `money_allocation/urls.py:22-25`,
  `ledger/tests/test_admin_identity.py:138-160`
- Django source verified: `.venv/lib/python3.12/site-packages/django/contrib/auth/admin.py:44-75`
  (fieldsets vs add_fieldsets), `:100-107` (`<id>/password/` route), `:152-155`
  (`user_change_password` permission gate),
  `.venv/lib/python3.12/site-packages/django/contrib/auth/forms.py:187-224,609-611`
- Single-admin invariant (verified, must be preserved): `ledger/admin_identity.py:114-120,126-134`,
  `money_allocation/wsgi.py:17-19`, `ledger/management/commands/check_admin_sync.py`,
  tests `CheckAdminInSyncTests`, `test_refuses_to_promote_an_existing_saver_when_an_admin_already_exists`,
  `test_raises_when_the_configured_username_was_rotated_without_a_migrate`,
  `test_sync_runs_on_post_migrate_after_forced_gc`
- Product/plan sources: `context/foundation/prd.md:89-120,228-235`,
  `context/foundation/roadmap.md` (F-02, S-01, S-03, S-09, Parked)
- Prior decisions: `context/archive/2026-09-30-admin-credential-bootstrap/plan-brief.md:50-51`,
  `.../plan.md:96-99,314-316`, `.../reviews/impl-review.md:41`, `.../reviews/impl-review_v2.md:106-125`
- Investigation tasks: capability+evidence probe; role-surface probe; saver-definition +
  privacy probe; blind independent cross-check (Step 5)
