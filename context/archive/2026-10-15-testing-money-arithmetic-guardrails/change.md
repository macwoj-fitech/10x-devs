---
change_id: testing-money-arithmetic-guardrails
title: Money arithmetic guardrails
status: archived
created: 2026-10-15
updated: 2026-10-20
archived_at: 2026-10-20T13:59:02Z
---

## Notes

Open a change folder for rollout Phase 1 of context/foundation/test-plan.md: "Money arithmetic guardrails".
Risks covered: #2 (interest or fee split does not sum exactly, or a share is off by a cent). Test types planned: unit + integration.
Risk response intent: #2 - prove that interest and fee shares always sum exactly to the entered amount, with shares rounded down and the leftover assigned to the largest-balance goal; challenge the assumption that proportional splits are exact in the arithmetic; avoid oracle copied from the implementation.
After creating the folder, follow the downstream continuation rule.
