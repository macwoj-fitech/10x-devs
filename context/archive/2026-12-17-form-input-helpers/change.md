---
change_id: form-input-helpers
title: Form input helpers and History summary rules (S-16)
status: archived
created: 2026-12-17
updated: 2026-12-22
archived_at: 2026-12-22T16:27:39Z
---

## Notes

— Follow-up to goal-transaction-history, registered as S-16 in milestone M-1. Five tracks (six plan phases):

1. Form helpers in one shared vanilla `forms.js` (no new dependency, server stays authoritative, only
   Baseline-widely-available features): (a) Record money change shows the selected goal's available balance in the
   selected place for a withdrawal (and the place total for a fee) and sets the amount's max; (b) the date/time parts
   auto-advance focus once a part is full; (c) double-submit protection on every POST form, replacing the inline
   onsubmit handlers in money.html. Paste splitting is parked in the roadmap.
2. History summary rules: a place row is listed by whether the place exists on that day, a goal block only when it has
   a place row, and `Total` appears only over 2 or more rows. Under `Show places: All` an open goal with no place row
   shows one `—` / `0.00` placeholder row (added in Phase 6, with thin separators between goal blocks).
3. "now" labels on the eight History status filter options (mode values unchanged).
4. Removal of the History option "Include earlier history of active places" (the whole history of an active place stays).
5. Docs: roadmap (S-12 done, S-16 added), PRD FR-019 / FR-020, `history-summaries.md`, AGENTS.md UI rule.
