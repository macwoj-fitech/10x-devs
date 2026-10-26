---
change_id: saver-home-ocean-breeze
title: Saver home page in Ocean Breeze theme
status: archived
created: 2026-10-21
updated: 2026-10-26
archived_at: 2026-10-26T15:27:25Z
---

## Notes

- **View:** `/` — [home.html](../../../ledger/templates/ledger/home.html) (saver goals page). One view plus global tokens. Login, password-change and goal-delete pages inherit via `base.html`; they are not audited separately.
- **Motif:** Ocean Breeze. Reference screenshot (current, unstyled state): `ui-screenshoots/Zrzut ekranu z 2026-10-21 15-30-13.png`.
- **Contract variant:** no design system (no CSS, tokens or components exist). Introducing the contract is the change:
  1. No new dependency — plain CSS variables (`ledger/static/ledger/theme.css`) and a few CSS classes (`components.css`); Django templates, no Tailwind/Node.
  2. Scoped to a token block (primary, surface, border, muted, destructive, radius, spacing, fonts) plus the components this view uses (button, card, field, table, header).
  3. Loses to anything the repo already has (nothing today).
- **Token values:** deposit the raw Ocean Breeze values in `ocean-breeze-tokens.md` in this folder, naming their source. Preset is rendered client-side on tweakcn, so the values could not be read; approximation marked as such until the user pastes the real ones.
- **Pre-audit (2026-10-21):** hardcoded-value scan 0 hits (misses `color: gray` at home.html:36), 7 `style=` attributes on 3 lines (home.html:18, :20, :36), 0 classes, no UI rules in AGENTS.md.
- **Must end with:** a UI rule block in AGENTS.md (outside the 10x-cli block), a kitchen-sink page with the 7-state matrix, desktop screenshot only. No mobile screenshot: the PRD non-goal "No mobile-optimized interface" stands.
