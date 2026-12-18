---
change_id: form-input-helpers
title: Form input helpers: withdrawal limit hint, time-input typing, double-submit guard
status: preparing
created: 2026-12-17
updated: 2026-12-18
archived_at: null
---

## Notes

— Small vanilla-JS helpers on existing forms (no new dependency, server stays authoritative, only Baseline-widely-available features): (1) Record money change shows the selected goal's available balance in the selected place for a withdrawal (and the place total for a fee) and sets the amount's max; (2) the 5-part date/time inputs auto-advance focus and split a pasted "dd-mm-yyyy hh:mm"; (3) one shared forms.js gives double-submit protection to every POST form and replaces the inline onsubmit handlers in money.html. Follow-up to goal-transaction-history.
