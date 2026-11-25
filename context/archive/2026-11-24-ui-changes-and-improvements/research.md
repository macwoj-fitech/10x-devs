---
date: 2026-11-24T14:48:13+01:00
researcher: Maciej Wojtyś
git_commit: 2947c4d943fa3ba65e77f571f609db506f835c38
branch: main
repository: https://github.com/macwoj-fitech/10xdevs
topic: "Refine saver UI and separate financial actions"
tags: [research, ui, django, saver]
status: complete
last_updated: 2026-11-24
last_updated_by: Maciej Wojtyś
---

# Research: Refine saver UI and separate financial actions

**Date**: 2026-11-24T14:48:13+01:00  
**Researcher**: Maciej Wojtyś  
**Git Commit**: 2947c4d943fa3ba65e77f571f609db506f835c38  
**Branch**: main  
**Repository**: macwoj-fitech/10xdevs

## Research Question

How should the saver interface be restructured to move account actions to the
bottom, apply the Ocean Breeze contract to sign-in, render deletion as a button,
move goal creation to a dedicated page, and move deposits, withdrawals, interest,
and fees to one dedicated money-change page while preserving current behavior?

## Summary

- The active request is compatible with the settled product requirements. It
  changes presentation, navigation, and form placement; the inspected PRD does
  not require the forms to live on the home page
  ([prd.md:130](../../foundation/prd.md#L130),
  [prd.md:138](../../foundation/prd.md#L138),
  [prd.md:151](../../foundation/prd.md#L151)).
- The current home page combines goal balances with goal creation,
  per-goal deposit/withdrawal entry, and account-level interest/fee entry. Account
  actions currently appear first
  ([home.html:6](../../../ledger/templates/ledger/home.html#L6),
  [home.html:14](../../../ledger/templates/ledger/home.html#L14),
  [home.html:49](../../../ledger/templates/ledger/home.html#L49),
  [home.html:65](../../../ledger/templates/ledger/home.html#L65)).
- The smallest compatible structure is: a read-oriented home page; a dedicated
  goal-creation GET/POST page; one dedicated money-change GET page containing the
  existing movement and interest/fee forms; and existing POST endpoints for the
  two money operations. Error responses must render the new originating page
  rather than the home template
  ([views.py:90](../../../ledger/views.py#L90),
  [views.py:108](../../../ledger/views.py#L108),
  [views.py:134](../../../ledger/views.py#L134)).
- Sign-in already loads the Ocean Breeze stylesheets, but its template does not
  use the shared component classes. The visible result is a bare browser form
  rather than the existing card/button/field language
  ([base.html:7](../../../ledger/templates/ledger/base.html#L7),
  [login.html:6](../../../ledger/templates/ledger/auth/login.html#L6),
  [components.css:40](../../../ledger/static/ledger/components.css#L40)).
- Delete is currently a link to a confirmation page, while the destructive POST
  is already a button. A button-styled link should navigate to confirmation;
  deletion should not become a direct home-page GET or POST
  ([home.html:36](../../../ledger/templates/ledger/home.html#L36),
  [goal_delete.html:8](../../../ledger/templates/ledger/goal_delete.html#L8),
  [views.py:158](../../../ledger/views.py#L158)).

## Detailed Findings

### Home-page responsibility

The current `HomeView` is both a GET dashboard and the goal-creation POST target.
Its context helper also prepares all three forms and a row for each goal
([views.py:48](../../../ledger/views.py#L48),
[views.py:72](../../../ledger/views.py#L72),
[views.py:90](../../../ledger/views.py#L90)). This coupling is why the movement
and entry POST views can re-render `home.html` with their validation errors
([views.py:108](../../../ledger/views.py#L108),
[views.py:134](../../../ledger/views.py#L134)).

The active request can be implemented by narrowing the home context to goal
name, balance, total, delete eligibility, and signed-in identity. Goal creation,
movement entry, and interest/fee entry can each keep their existing forms and
services; they do not need new domain logic
([forms.py:31](../../../ledger/forms.py#L31),
[forms.py:88](../../../ledger/forms.py#L88),
[forms.py:114](../../../ledger/forms.py#L114)).

The zero-goal case must remain a first-class page state. The current home renders
`You have no goals yet.` and `Total: 0.00`, while omitting the movement matrix
([home.html:42](../../../ledger/templates/ledger/home.html#L42)). The money
change page must define how its two forms behave when the saver has no goals,
because account-level interest/fee submission is rejected in that condition
([prd.md:167](../../foundation/prd.md#L167)).

### Goal creation page

The existing creation path validates a saver-scoped, case-insensitively unique
name and an optional nonnegative starting amount. A positive starting amount is
written as the first deposit
([forms.py:88](../../../ledger/forms.py#L88),
[prd.md:130](../../foundation/prd.md#L130)). A dedicated page can therefore
move the GET and POST from `home` to a new route without changing `GoalForm` or
the `create_goal` service.

On a successful create, the existing redirect to home is compatible with the
requested dashboard. On validation errors, the new view should stay on the
creation page and render `GoalForm` errors there rather than returning the
combined home page ([views.py:90](../../../ledger/views.py#L90)).

### Dedicated money-change page

Deposits and withdrawals are goal-level operations: the current form creates
one action/amount pair per goal, allows a batch, and posts to `/movements/`
([forms.py:31](../../../ledger/forms.py#L31),
[ledger/urls.py:16](../../../ledger/urls.py#L16)). Interest and fee are
account-level operations through one type/amount form posted to `/entries/`
([forms.py:114](../../../ledger/forms.py#L114),
[ledger/urls.py:17](../../../ledger/urls.py#L17)).

Keeping both forms on one page satisfies the active request without combining
their server actions. The page can expose two cards:

1. **Deposit or withdraw**, using the current per-goal batch form.
2. **Add interest or fee**, using the current account-level type form.

The existing `/movements/` and `/entries/` views are POST-only, so they can
remain mutation endpoints. A new
GET route supplies the shared page, and each POST view renders that page on
validation or business-rule errors. Successful submissions can continue
redirecting home so the saver sees the resulting balances
([views.py:108](../../../ledger/views.py#L108),
[views.py:134](../../../ledger/views.py#L134)).

This grouping is a UI grouping only. Deposits/withdrawals still target a chosen
goal, while interest/fees still split across the saver’s goals by the existing
rules ([prd.md:151](../../foundation/prd.md#L151),
[prd.md:188](../../foundation/prd.md#L188)).

### Account actions and button semantics

The account controls at the top are a username label, a CSRF-protected sign-out
POST button, and a password-change link
([home.html:6](../../../ledger/templates/ledger/home.html#L6)). Moving them
below the goal summary is template work. The sign-out control must stay a POST;
the password-change control remains a navigation action to a GET form
([ledger/urls.py:21](../../../ledger/urls.py#L21),
[ledger/urls.py:26](../../../ledger/urls.py#L26),
[test_saver_auth.py:193](../../../ledger/tests/test_saver_auth.py#L193)).

For the requested button appearance, the sign-out element should be a real
`button`. Password change should remain a link with `.btn`, because its purpose
is navigation, not mutation. The two can look equivalent without using a POST
form for password-page navigation
([components.css:67](../../../ledger/static/ledger/components.css#L67)).

The same semantics apply to Delete. In the home goal row, use a button-styled
link to the confirmation route for a deletable goal. The confirmation page
performs the actual CSRF-protected deletion and repeats the zero-balance check
server-side ([home.html:36](../../../ledger/templates/ledger/home.html#L36),
[goal_delete.html:8](../../../ledger/templates/ledger/goal_delete.html#L8),
[views.py:158](../../../ledger/views.py#L158)). A funded goal must not gain a
working delete action simply because the home control is restyled
([prd.md:134](../../foundation/prd.md#L134)).

### Ocean Breeze sign-in treatment

Both sign-in and home extend `ledger/base.html`, which loads
`theme.css` before `components.css`
([base.html:1](../../../ledger/templates/ledger/base.html#L1)). The sign-in
template is therefore using the tokens on `body`, but it does not apply the
component structure: it has a bare heading, paragraph-wrapped fields, unclassed
errors, and a bare button
([login.html:6](../../../ledger/templates/ledger/auth/login.html#L6)).

The existing contract supplies `.page-header`, `.card`, `.field`, `.error`, and
`.btn`, with token-only colors and visible focus states
([components.css:2](../../../ledger/static/ledger/components.css#L2),
[components.css:40](../../../ledger/static/ledger/components.css#L40),
[components.css:67](../../../ledger/static/ledger/components.css#L67)).
Applying those classes is the smallest correction. The login route, hidden
`next`, CSRF token, and generic invalid-credential response should not change
([login.html:8](../../../ledger/templates/ledger/auth/login.html#L8),
[forms.py:12](../../../ledger/forms.py#L12),
[test_saver_auth.py:101](../../../ledger/tests/test_saver_auth.py#L101),
[test_saver_auth.py:149](../../../ledger/tests/test_saver_auth.py#L149)).

The prior Ocean Breeze work intentionally restyled the home view and left
individually restyling auth pages out of scope. Its token values were explicitly
provisional, so this change should reuse the existing token contract rather than
invent a second palette ([plan-brief.md:27](../../archive/2026-10-21-saver-home-ocean-breeze/plan-brief.md#L27),
[plan-brief.md:38](../../archive/2026-10-21-saver-home-ocean-breeze/plan-brief.md#L38)).

### Review and test contracts

The DEBUG-only kitchen sink covers the existing components in seven named
states and is the repository’s required UI review surface
([kitchen_sink.html:5](../../../ledger/templates/ledger/kitchen_sink.html#L5),
[test_kitchen_sink.py:21](../../../ledger/tests/test_kitchen_sink.py#L21)).
It currently models the old combined home and renders Delete as a link, so the
implementation should update that page to represent the revised dashboard and
form components while retaining the seven-state coverage.

The inspected tests contain home-layout assumptions that the page split will
deliberately invalidate:

- Goal-creation tests post to `home` and inspect the home page’s bound form
  ([test_home_goals.py:19](../../../ledger/tests/test_home_goals.py#L19)).
- Movement tests assert the home table’s action/amount/delete columns and
  `/movements/` form handler
  ([test_home_movements.py:181](../../../ledger/tests/test_home_movements.py#L181)).
- Interest and fee tests assert that their form is present on home
  ([test_home_interest.py:110](../../../ledger/tests/test_home_interest.py#L110),
  [test_home_fee.py:35](../../../ledger/tests/test_home_fee.py#L35)).
- Auth tests assert the logout POST and home identity behavior
  ([test_saver_auth.py:187](../../../ledger/tests/test_saver_auth.py#L187)).

Those expectations should be rewritten to assert the new route boundaries,
navigation, and originating-page error rendering while preserving the underlying
balance, isolation, CSRF, and validation cases.

## Code References

- [ledger/templates/ledger/home.html:6](../../../ledger/templates/ledger/home.html#L6) - current account controls and combined dashboard
- [ledger/views.py:48](../../../ledger/views.py#L48) - shared context coupling all three forms
- [ledger/views.py:90](../../../ledger/views.py#L90) - goal creation POST on `HomeView`
- [ledger/views.py:108](../../../ledger/views.py#L108) - movement errors re-render home
- [ledger/views.py:134](../../../ledger/views.py#L134) - interest/fee errors re-render home
- [ledger/templates/ledger/auth/login.html:6](../../../ledger/templates/ledger/auth/login.html#L6) - unclassed sign-in markup
- [ledger/static/ledger/components.css:40](../../../ledger/static/ledger/components.css#L40) - shared field styling
- [ledger/static/ledger/components.css:67](../../../ledger/static/ledger/components.css#L67) - shared button and hover styling
- [ledger/templates/ledger/goal_delete.html:8](../../../ledger/templates/ledger/goal_delete.html#L8) - destructive POST confirmation
- [context/foundation/prd.md:130](../../foundation/prd.md#L130) - goal and balance requirements
- [context/foundation/prd.md:167](../../foundation/prd.md#L167) - shared interest/fee entry requirement

## Architecture Insights

- Treat home as a read-oriented dashboard. Keep mutation forms on dedicated
  pages and preserve the existing service-layer boundaries.
- Keep URLs semantically specific: add one GET/POST goal-creation route and one
  GET money-change route while retaining the existing POST mutation endpoints.
- Render errors on the page that owns the form. Successful mutations may retain
  the established redirect to home.
- Distinguish navigation and mutation in HTML: style links as buttons for
  navigation, retain forms and buttons for sign-out and destructive POSTs.
- Extend the existing token/component system. Do not add page-specific colors,
  inline styles, JavaScript dependencies, or a second authentication flow.

## Historical Context (from prior changes)

- The prior Ocean Breeze change was specifically scoped to the home view; its
  brief lists sign-in/delete-page restyling as out of scope
  ([plan-brief.md:38](../../archive/2026-10-21-saver-home-ocean-breeze/plan-brief.md#L38)).
  That historical placement decision is consistent with the current change
  taking sign-in styling forward now.
- The original goals change put goal creation on home as an implementation
  choice; the inspected PRD requirements constrain creation semantics, not its
  route or placement
  ([plan-brief.md:15](../../archive/2026-10-13-goals-with-balances/plan-brief.md#L15)).
- The deposit/withdrawal implementation introduced the current matrix, and the
  interest/fee work subsequently added the adjacent account-level form
  ([plan.md:5](../../archive/2026-10-13-deposits-and-withdrawals/plan.md#L5),
  [plan-brief.md:20](../../archive/2026-10-20-maintenance-fee-split/plan-brief.md#L20)).
  Those historical choices describe the old layout, not a requirement that the
  new combined page must be home.
- The delete-goal change selected a GET link to a confirmation page, not direct
  deletion from the row
  ([plan-brief.md:18](../../archive/2026-10-14-delete-empty-goal/plan-brief.md#L18)).
  Styling that link as a button preserves the established confirmation safety.

## Related Research

- [Saver home in Ocean Breeze](../../archive/2026-10-21-saver-home-ocean-breeze/research.md)
- [Saver sign-in and password change](../../archive/2026-10-09-saver-sign-in-and-password-change/research.md)
- [Goals with balances plan brief](../../archive/2026-10-13-goals-with-balances/plan-brief.md)
- [Deposits and withdrawals plan](../../archive/2026-10-13-deposits-and-withdrawals/plan.md)
- [Maintenance fee split plan brief](../../archive/2026-10-20-maintenance-fee-split/plan-brief.md)

## Open Questions

- **Combined-page label**: the note leaves “Modify allocated money” open. A
  clearer button label for the page containing deposit, withdrawal, interest,
  and fee is “Record money change”; the plan should confirm or replace it.
- **Four home actions versus row actions**: the request names four page-level
  buttons/actions, while also asking for Delete in the goals section. The
  interpreted scope is four page-level actions plus eligible row-level Delete
  controls; the plan should state that explicitly.
- **Zero-goal money page**: decide whether both cards render disabled, with an
  explanation to create a goal first, or whether the page redirects/explains
  without showing the forms. The existing domain rule still requires rejecting
  interest/fee when no balance is available.
- **Authenticated action placement**: confirm whether the bottom account-action
  group is required only on home, or should become a reusable footer on
  authenticated goal-create and money-change pages.
