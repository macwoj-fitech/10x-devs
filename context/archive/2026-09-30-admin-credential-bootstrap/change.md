---
change_id: admin-credential-bootstrap
title: Admin identity supplied by the operator, or the app refuses to start
status: archived
created: 2026-09-30
updated: 2026-10-01
archived_at: 2026-10-01T12:56:15Z
---

## Notes

Roadmap F-02 (`context/foundation/roadmap.md`, milestone `first-usable-ledger`).

Outcome: the admin username and password arrive from startup configuration, the app refuses to
boot when they are absent, the configured username is reserved so no saver can take it, and the
admin account cannot be deleted.

PRD refs: Access Control (§ "supplied by the operator at startup … the product refuses to start"),
NFR § "never falls back to a default or built-in admin password".

Prerequisites: none. Parallel with F-01. Unlocks S-01 and S-09.

Decided (Open Roadmap Question 4): the admin reuses Django's built-in admin site. Consequence —
`Goal` and `Transaction` must never be registered with the admin site, or the PRD's "admin never
sees saver data" guardrail breaks. That constraint has to hold when those models land in S-03/S-04.
