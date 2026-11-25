# Refine saver UI and separate financial actions Implementation Plan

## Overview

Split the saver interface into three responsibilities: a read-oriented goals home, a dedicated goal-creation page, and one money-change page that holds the existing deposit/withdrawal and interest/fee forms. Account actions move to the bottom of the home page as buttons. Sign-in, password change, password-done and the delete confirmation adopt the Ocean Breeze component classes, and the row-level Delete becomes a button. Domain rules, services and POST endpoints keep their current behaviour.

## Current State Analysis

- [home.html](../../../ledger/templates/ledger/home.html) combines the username line, a sign-out POST button and a text "Change password" link at the top, then the goals matrix, the goal-creation form, and the interest/fee form on one page.
- [views.py:48](../../../ledger/views.py#L48) `home_context` prepares all three forms for every home render. [views.py:89](../../../ledger/views.py#L89) `HomeView.post` creates goals; [views.py:109](../../../ledger/views.py#L109) `MovementsView.post` and [views.py:136](../../../ledger/views.py#L136) `EntryView.post` re-render `home.html` on validation errors.
- Delete on home is a text link to the confirmation page for deletable goals ([home.html:37](../../../ledger/templates/ledger/home.html#L37)); the destructive POST already lives on the confirmation page ([views.py:163](../../../ledger/views.py#L163)).
- Sign-in ([login.html](../../../ledger/templates/ledger/auth/login.html)) loads the Ocean Breeze stylesheets through [base.html](../../../ledger/templates/ledger/base.html) but uses no component classes. Shared classes exist in [components.css](../../../ledger/static/ledger/components.css) (`.page-header`, `.card`, `.field`, `.error`, `.btn`).
- `django.contrib.messages` is already installed and its middleware and context processor are configured ([settings.py:58](../../../money_allocation/settings.py#L58), [settings.py:70](../../../money_allocation/settings.py#L70)), but no template renders messages yet.
- The zero-goal state is first-class: home shows `You have no goals yet.` and `Total: 0.00` ([home.html:47](../../../ledger/templates/ledger/home.html#L47)). The PRD requires rejecting interest/fee entries with no balance ([prd.md:167](../../foundation/prd.md#L167)).
- Kitchen sink ([kitchen_sink.html](../../../ledger/templates/ledger/kitchen_sink.html)) models the old combined home and must show seven states of the revised components.

## Desired End State

- **Home (`/`)**: heading `Goals`, a table of goal name and balance with a `Total`. Each row shows a button-styled **Delete** link to the confirmation page for a zero-balance goal, and a disabled **Delete** button for a funded goal. Below the table, a bottom action group holds four buttons in this order: **Create a goal** (link to the creation page), **Record money change** (link to the money page; disabled when the saver has no goals), **Sign out** (CSRF-protected POST button), and **Change password** (link styled `.btn`). The zero-goal state still shows `You have no goals yet.` and `Total: 0.00`.
- **Create goal (`/goals/new/`)**: the existing `GoalForm`. A valid submit creates the goal, re-renders the empty form with a success notice on the same page. Invalid input re-renders the same page with the form's errors. A `Back to goals` link returns home.
- **Money change (`/money/`)**: heading `Record money change`, with two cards: **Deposit or withdraw** (the existing per-goal batch form, posting to `/movements/`) and **Add interest or fee** (the existing type/amount form, posting to `/entries/`). A successful POST redirects back to `/money/` with a success notice. A failed POST re-renders `/money/` with the bound form and its errors. With no goals, GET and both POSTs redirect home with the notice `Create a goal before recording money changes.` and change nothing.
- **Subpages** (create, money, password change, password done, delete confirmation) carry a `Back to goals` link. Sign-out and Change password appear only on home.
- **Sign-in, password change, password-done and delete confirmation** use `.page-header`, `.card`, `.field`, `.error` and `.btn`. Login behaviour is unchanged: hidden `next`, CSRF, and the generic invalid-credential message.
- **Notices** render through the existing messages framework, styled with a token-based component class.
- Verification: the test suite and `scripts/verify.sh` pass; the kitchen sink shows the revised dashboard and form components in seven states; the desktop screenshot review is accepted.

### Key Discoveries:

- Form validation and business errors already re-render from view code, so a route split only changes which template those error paths render ([views.py:128](../../../ledger/views.py#L128), [views.py:152](../../../ledger/views.py#L152)).
- `MovementsView` and `EntryView` already validate and call services without touching home-specific context, so the money page can reuse their forms unchanged ([forms.py:31](../../../ledger/forms.py#L31), [forms.py:114](../../../ledger/forms.py#L114)).
- The button-styled navigation link must remain a link; sign-out and destructive delete remain POST forms ([test_saver_auth.py:187](../../../ledger/tests/test_saver_auth.py#L187), [goal_delete.html:8](../../../ledger/templates/ledger/goal_delete.html#L8)).
- The messages framework is installed, so no new dependency or flash mechanism is needed.

## What We're NOT Doing

- No change to domain rules, `ledger.money`, the goal or transaction services, or the forms' validation.
- No change to POST endpoints `/movements/`, `/entries/`, `/goals/<pk>/delete/` or the sign-out route.
- No direct delete from the home row: deletion still requires the confirmation page.
- No new authentication flows (signup, password reset, email) and no change to admin behaviour.
- No mobile layout, JavaScript or new CSS dependency; no page-specific colours or inline styles.
- No change to the PRD, the roadmap, or the Ocean Breeze token values.
- No restyling beyond the listed auth pages and delete confirmation, and no change to the kitchen sink's component set beyond the revised dashboard and form components.

## Implementation Approach

Phase by phase, in dependency order. Phase 1 creates the routes and moves the forms, so the views and their error paths are settled before the home template is narrowed. Phase 2 narrows home and adds the bottom action group. Phase 3 restyles the remaining pages against the same components. Phase 4 updates the kitchen sink and runs the full gate. Each phase keeps the existing services and POST endpoints, so the domain tests stay green throughout.

## Critical Implementation Details

- **Post/redirect/get on success**: a successful POST to `/movements/` or `/entries/` redirects to `/money/` and carries the notice through the messages framework. Rendering the page directly on success would leave a resubmit hazard on refresh.
- **Zero-goal POSTs**: the money endpoints must reject with no goals exactly as they do now (no balance change), then redirect home with the same notice instead of re-rendering an empty page.
- **Disabled Delete**: a funded goal's Delete is a disabled `<button>` with no form and no href, so it cannot submit anything.

---

## Phase 1: Route split (goal creation and money change)

### Overview

Add the two dedicated GET routes, move the goal-creation POST off home, and make the money endpoints re-render the money page rather than home. Home stops preparing forms.

### Changes Required:

#### 1. URL routes

**File**: `ledger/urls.py`

**Intent**: Add a goal-creation route and a money-change route beside the existing paths. Keep `movements/`, `entries/` and every other existing path unchanged.

**Contract**: `goals/new/` named `goal_create` (GET and POST) and `money/` named `money_change` (GET). Existing names `home`, `movements`, `entries`, `goal_delete` are preserved.

#### 2. Home view narrowed

**File**: `ledger/views.py`

**Intent**: `HomeView` becomes read-only. Its context carries only goal rows (name, balance, deletable), the total, and the signed-in username. The `home_context` helper stops building the three forms, and `HomeView.post` is removed.

**Contract**: `HomeView` supports GET only. `home_context` no longer takes form arguments.

#### 3. Goal-creation view

**File**: `ledger/views.py`

**Intent**: Add a view that renders `GoalForm` on GET and calls the existing `create_goal` service on POST. Validation errors re-render the same page with the bound form. A successful create re-renders an empty form with a success notice.

**Contract**: Uses `GoalForm` and the existing service unchanged. Template `ledger/goal_create.html`. Success produces a message through the messages framework and a redirect to `goal_create` (post/redirect/get), so the notice shows on the same page.

#### 4. Money-change view and error paths

**File**: `ledger/views.py`

**Intent**: Add a GET view that renders the two forms on the money page. Change `MovementsView` and `EntryView` so that errors re-render `money.html` and successes redirect to `money_change` with a notice. With no goals, the GET and both POSTs redirect home with the zero-goal notice.

**Contract**: `MovementsView` and `EntryView` keep their service calls and form classes. Their `_render_matrix` and `_render_page` helpers render `ledger/money.html` with the bound form. Success redirects to `money_change`.

#### 5. Templates for the new pages

**Files**: `ledger/templates/ledger/goal_create.html`, `ledger/templates/ledger/money.html`

**Intent**: `goal_create.html` holds the creation form and a `Back to goals` link. `money.html` holds the two cards from the Desired End State, each posting to its existing endpoint, plus a `Back to goals` link. Both extend `base.html`.

**Contract**: Each form keeps its existing CSRF token, field names and error rendering. The deposit/withdraw matrix keeps its existing per-goal batch semantics.

### Success Criteria:

#### Automated Verification:

- Route tests pass: `scripts/test.sh` (updated goal-creation and money-change tests)
- Lint passes: `scripts/lint.sh`
- Type checking passes: `scripts/typecheck.sh`

#### Manual Verification:

- From home (once Phase 2 lands) or by URL, the creation page renders the form; a duplicate name keeps the page and shows its error.
- A successful deposit redirects to the money page with a visible notice.

**Implementation Note**: After the automated checks pass, pause for manual confirmation before Phase 2.

---

## Phase 2: Home dashboard and notices

### Overview

Rewrite the home page as the read-oriented goals list with the bottom action group, and render notices on every page.

### Changes Required:

#### 1. Home template

**File**: `ledger/templates/ledger/home.html`

**Intent**: Remove the top account controls and the three forms. Show the goal table (name, balance) and total. In the Delete column, render a button-styled link to the confirmation route for a deletable goal, and a disabled `<button>` for a funded goal. Place the bottom action group after the table.

**Contract**: Buttons in this order: Create a goal (link to `goal_create`), Record money change (link to `money_change`, rendered disabled when there are no goals), Sign out (`<form method="post" action="{% url 'logout' %}">` with a `button.btn`), Change password (link to `password_change` styled `.btn`). Zero-goal copy `You have no goals yet.` and `Total: 0.00` is kept.

#### 2. Notice rendering

**File**: `ledger/templates/ledger/base.html`

**Intent**: Render any queued messages above the page content so success and zero-goal notices appear on every page.

**Contract**: Messages render inside a `.notice` element; add that class to `ledger/static/ledger/components.css` using existing tokens only.

### Success Criteria:

#### Automated Verification:

- Home tests pass: `scripts/test.sh` (updated home-goals, home-movements and goal-deletion tests)
- Home renders no movement or interest/fee forms: asserted by the updated home tests
- Lint passes: `scripts/lint.sh`

#### Manual Verification:

- With a mix of funded and empty goals, the Delete column shows a link for the empty goal and a disabled button for the funded goal.
- With zero goals, Record money change is disabled and the other three actions work.
- Sign-out still signs out, and Change password still opens the password form.

**Implementation Note**: After the automated checks pass, pause for manual confirmation before Phase 3.

---

## Phase 3: Ocean Breeze restyle for auth pages and delete confirmation

### Overview

Apply the existing component classes to the remaining saver-facing pages and add the `Back to goals` link to the password pages.

### Changes Required:

#### 1. Sign-in, password change and password-done

**Files**: `ledger/templates/ledger/auth/login.html`, `ledger/templates/ledger/auth/password_change.html`, `ledger/templates/ledger/auth/password_change_done.html`

**Intent**: Wrap each page in `.page-header` and `.card`, render fields with `.field`, errors with `.error`, and submit with `.btn`. Add a `Back to goals` link on the two password pages.

**Contract**: Login keeps the hidden `next` input, CSRF token and generic invalid-credential message. Password-change form field names are unchanged.

#### 2. Delete confirmation

**File**: `ledger/templates/ledger/goal_delete.html`

**Intent**: Apply the same classes. The confirm action remains a CSRF-protected POST `<button>`. Add a `Back to goals` link.

**Contract**: The POST target and the zero-balance server check in `GoalDeleteView` are unchanged.

### Success Criteria:

#### Automated Verification:

- Auth tests pass: `scripts/test.sh` (updated saver-auth tests asserting login, logout and password-change behaviour)
- Delete tests pass: `scripts/test.sh` (goal-deletion tests)

#### Manual Verification:

- Sign-in at desktop width uses the card, field and button styling of the Ocean Breeze theme.
- The delete confirmation and password pages use the same components, and the confirm button is a real button.

**Implementation Note**: After the automated checks pass, pause for manual confirmation before Phase 4.

---

## Phase 4: Kitchen sink and full verification

### Overview

Bring the component reference up to date and run the full gate.

### Changes Required:

#### 1. Kitchen sink

**File**: `ledger/templates/ledger/kitchen_sink.html`, `ledger/views.py` (`kitchen_sink`)

**Intent**: Replace the old combined-home sample with the revised dashboard: goal rows with a button Delete link and a disabled Delete, the bottom action group, the money-page cards, the create form, and the notice. Keep the seven named states (default, hover, focus-visible, disabled, error, empty, loading).

**Contract**: Still returns 404 unless `DEBUG` is on. Uses only existing components and tokens.

#### 2. Tests

**Files**: `ledger/tests/test_home_goals.py`, `ledger/tests/test_home_movements.py`, `ledger/tests/test_home_interest.py`, `ledger/tests/test_home_fee.py`, `ledger/tests/test_goal_creation.py`, `ledger/tests/test_saver_auth.py`, `ledger/tests/test_kitchen_sink.py`

**Intent**: Rewrite the assertions that bind to the old home layout to the new route boundaries and error rendering. Keep the balance, isolation, CSRF and validation cases. Assert on text and order, not on exact tag markup.

**Contract**: Add cases for: money POST errors re-render the money page; zero-goal money GET and POST redirect home with the notice; funded-goal Delete renders disabled with no form action.

### Success Criteria:

#### Automated Verification:

- Full suite passes: `scripts/test.sh`
- Full gate passes: `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`
- Kitchen sink test passes: `scripts/test.sh ledger.tests.test_kitchen_sink`

#### Manual Verification:

- `/ui/kitchen-sink/` shows each revised component in all seven states.
- Desktop screenshots of home, create goal, record money change, sign-in and the delete confirmation are reviewed and accepted.

**Implementation Note**: After the manual review passes, the change is ready for implementation review.

---

## Testing Strategy

### Unit Tests:

- Goal creation: valid create, duplicate name, negative starting amount, success notice on the same page.
- Money change: deposit, withdrawal over balance, interest and fee errors re-render the money page with bound values.
- Zero goals: money GET and both POSTs redirect home with the notice and no balance change.
- Delete row: deletable goal renders a link; funded goal renders a disabled button with no form.

### Integration Tests:

- Home → create goal → money change → home shows updated balances, end to end.
- Sign-out POST ends the session; password change still works from home.

### Manual Testing Steps:

1. Sign in and confirm the Ocean Breeze card styling.
2. From home, create a goal, then confirm the success notice and the empty form.
3. Record a deposit on the money page, then confirm the redirect and notice.
4. With no goals, confirm Record money change is disabled on home and the money URL redirects home.
5. Confirm a funded goal's Delete is disabled and an empty goal's Delete reaches the confirmation page.

## Performance Considerations

No new queries are introduced. Home runs one goals query, the same as before; the forms no longer load on home.

## Migration Notes

No data or schema migration. Existing bookmarks to `/` still work; the form POST targets on home move to new routes.

## References

- Related research: `context/changes/ui-changes-and-improvements/research.md`
- Plan brief: `context/changes/ui-changes-and-improvements/plan-brief.md`
- Product requirements: `context/foundation/prd.md` (FR-006, FR-007, FR-010 to FR-013)
- Similar implementation: [views.py:48](../../../ledger/views.py#L48) `home_context`, [views.py:109](../../../ledger/views.py#L109) `MovementsView.post`

## Implementation Addenda

Deviations found in implementation review, recorded as intentional:

- `goal_delete.html`: the existing "Cancel" link was dropped. The new `Back to goals` link serves the same purpose.
- `auth/password_change_done.html`: added the confirmation copy "Your password has been changed.".

## Progress

> Convention: `- [ ]` pending, `- [x]` done. Append ` — <commit sha>` when a step lands. Do not rename step titles. See `references/progress-format.md`.

### Phase 1: Route split (goal creation and money change)

#### Automated

- [x] 1.1 Route tests pass for goal creation and money change — 56a20cb
- [x] 1.2 Lint passes — 56a20cb
- [x] 1.3 Type checking passes — 56a20cb

#### Manual

- [x] 1.4 Creation page shows the form and keeps errors on the same page — 56a20cb
- [x] 1.5 Successful deposit redirects to the money page with a notice — 56a20cb

### Phase 2: Home dashboard and notices

#### Automated

- [x] 2.1 Home tests pass (goals, movements and goal-deletion) — 2281ad1
- [x] 2.2 Home renders no movement or interest/fee forms — 2281ad1
- [x] 2.3 Lint passes — 2281ad1

#### Manual

- [x] 2.4 Delete column shows a link for empty goals and a disabled button for funded goals — 2281ad1
- [x] 2.5 With zero goals, Record money change is disabled and the other actions work — 2281ad1

### Phase 3: Ocean Breeze restyle for auth pages and delete confirmation

#### Automated

- [x] 3.1 Auth tests pass — 57eefab
- [x] 3.2 Delete tests pass — 57eefab

#### Manual

- [x] 3.3 Sign-in uses the Ocean Breeze card, field and button styling at desktop width — 57eefab
- [x] 3.4 Delete confirmation and password pages use the same components — 57eefab

### Phase 4: Kitchen sink and full verification

#### Automated

- [x] 4.1 Full suite passes — d8735b2
- [x] 4.2 Full gate passes with `VERDICT: ALL GATES PASSED` — d8735b2
- [x] 4.3 Kitchen sink test passes — d8735b2

#### Manual

- [x] 4.4 Kitchen sink shows each revised component in all seven states — d8735b2
- [x] 4.5 Desktop screenshots are reviewed and accepted — d8735b2
