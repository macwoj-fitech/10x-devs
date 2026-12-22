---
change_id: form-input-helpers
title: Form input helpers and History summary rules (S-16)
status: implementing
created: 2026-12-17
updated: 2026-12-22
archived_at: null
---

## Notes

— Follow-up to goal-transaction-history, registered as S-16 in milestone M-1. Five tracks:

1. Form helpers in one shared vanilla `forms.js` (no new dependency, server stays authoritative, only
   Baseline-widely-available features): (a) Record money change shows the selected goal's available balance in the
   selected place for a withdrawal (and the place total for a fee) and sets the amount's max; (b) the date/time parts
   auto-advance focus once a part is full; (c) double-submit protection on every POST form, replacing the inline
   onsubmit handlers in money.html. Paste splitting is parked in the roadmap.
2. History summary rules: a goal block or place row is listed only when there is something to list, and `Total` appears
   only over 2 or more rows.
3. "now" labels on the eight History status filter options (mode values unchanged).
4. Removal of the History option "Include earlier history of active places" (the whole history of an active place stays).
5. Docs: roadmap (S-12 done, S-16 added), PRD FR-019 / FR-020, `history-summaries.md`, AGENTS.md UI rule.
