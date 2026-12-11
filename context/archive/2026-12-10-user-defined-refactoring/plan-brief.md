# Typed Times Everywhere, Goal Creation Time and Place Status Pages — Plan Brief

> Full plan: `context/changes/user-defined-refactoring/plan.md`
> Old plan (Phases 1–7, archived): `context/archive/2026-11-30-add-place-and-time-where-money-is-deposited/plan.md`
> Roadmap item: S-15 (the only open item; S-11 and S-12 wait on it)

## What & Why

The old plan's Phases 8–11 are replaced by this slice, roadmap item S-15. Its one new rule is that no entry
time is ever defaulted: every action that stamps a time needs one typed by the saver. Goals lose their starting amount
and get a typed creation time, places get typed creation, retiring and reactivating times, and the lookup page can be
narrowed to All, Active or Inactive places.

## Starting Point

`blank = now` lives in `occurred_at_field`, `checked_entry_time` and the `occurred_at=None` defaults of every writer. Goals are
created with a name, an optional starting amount and place; `Goal.created_at` is server-stamped. Retire and reactivate are
POST buttons with no time. Places and the deposit lookup are two pages. Goal closing time (old Phase 7) is built with a
blank-means-now default (`checked_entry_time` is the single default and bound).

## Desired End State

Every time field is required and refuses a blank. `Add goal/place` has two forms, each `Name` and `Creation date and
time`; a goal starts at zero and nothing for it can be dated before its creation. Retire and reactivate have
confirmation pages with a required time. One Places deposit lookup page shows each place's largest balance, status and,
for today, balance, with an All / Active / Inactive switch. The money forms are reshaped.

## Key Decisions Made

| Decision | Choice | Why (1 sentence) | Source |
| -------- | ------ | ---------------- | ------ |
| Plan split | Old plan keeps Phases 1–7 and drops manual item 7.3; this slice re-checks closing | Phase 7 is built; the creation bound it lacked arrives here | Plan |
| Defaults | No default or prefilled time anywhere; no "Now" button | User rule 1 | Plan |
| Goal creation | `Name` + `Creation date and time`, no starting amount, no place | User rule 2 | Plan |
| Creation time as a bound | Entries and closing not before the goal's creation time, inclusive | Gives the typed time meaning, like a place's opened time | Plan |
| "Oldest goal first" | Entered creation time, then id (fee remainder and home order) | Matches the date the saver sees | Plan |
| Lookup date | Still defaults to today, with "Set to today" | A read-only query, not an entry | Plan |
| Switch meaning | All / Active / Inactive uses the status as of the selected date | Agrees with the Status column on screen | Plan |
| Retire/reactivate | Confirmation pages with required time; a retire with money shows the refusal and no form | Mirrors the goal closing page | Plan |
| Sequencing | `checked_entry_time` loses its `None` branch only in Phase 4 | Earlier removal breaks the place services | Plan |
| Labels | Plain labels ("Creation date and time", "Retiring date and time" …) and one "Times are Polish local time." hint per page | User wording; consistent | Plan |

## Scope

**In scope:** required times everywhere; goal creation time and the creation bound; migration 0011; goal/place page;
retire/reactivate confirmation pages; Places deposit lookup with the switch; money forms reshape; PRD, AGENTS.md and
roadmap wording check; migration history reset.

**Out of scope:** starting amounts, default or prefilled times, new time bounds beyond the goal creation bound, renames,
per-saver time zone, history view (S-11), messages (S-12), mobile layout.

## Architecture / Approach

Make the time required where views already pass one (Phase 1), then reshape goals (Phase 2), forms (Phase 3), places and
the last `None` default (Phase 4), the lookup page (Phase 5) and the docs (Phase 6). Rules stay in `ledger/goals.py` and
`ledger/places.py`; `checked_entry_time` stays the single bound check and gains the goal creation bound. Each phase leaves
`scripts/verify.sh` green.

## Phases at a Glance

| Phase | What it delivers | Key risk |
| ----- | ---------------- | -------- |
| 1. Required entry times | Required time field; movements, interest, fee, closing refuse a blank | Many tests call these without a time |
| 2. Goal creation time | Entered `created_at`, no starting amount, creation bound, 0011 | 32 test modules use `create_goal`; order now follows typed time |
| 3. Money forms reshape | No blank place, one-row Interest/Fee, styled controls | Shared `place_choices` touches every form |
| 4. Goal/place page and confirmation pages | Two forms, place services without defaults, retire/reactivate pages | Two `name` fields, route rename, last `None` removal |
| 5. Places deposit lookup | Date reader, five/three columns, All/Active/Inactive, home order | Replay ordering, day boundaries, switch semantics |
| 6. Docs, roadmap, verification | PRD, AGENTS.md, roadmap check, migration reset, end-to-end run | Docs contradicting code; VPS tables dropped by hand |

**Prerequisites:** the old plan's Phases 1–7 on the same branch; local MariaDB 10.5 via docker compose.
**Estimated effort:** ~6 sessions, one per phase.

## Open Risks & Assumptions

- Merging to `main` auto-deploys; the migration history is replaced by one regenerated migration, so the VPS app tables (including `django_migrations`) must be dropped by hand first, which deletes saver accounts.
- A back-dated goal becomes "oldest" for the fee remainder and tops the home list, by design.
- Without any default, entering a time on every form is more typing; accepted by the user.
- Legacy goals keep a creation time with seconds; the bound cuts it to the minute.

## Success Criteria (Summary)

- `scripts/verify.sh` ends with `VERDICT: ALL GATES PASSED`.
- Every ledger form refuses a blank time on its field, and no goal entry predates its goal.
- The lookup page narrows to All, Active or Inactive places and retire/reactivate work from confirmation pages.
