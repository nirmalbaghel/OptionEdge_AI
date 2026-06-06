# OptionEdge_AI v11.28.47 — Options Intelligence Desk-Grade Rebuild

## Scope
This patch rebuilds the Options Intelligence / Option Chain Pro phase on top of v11.28.46 with the approved mockup-style design as the source of truth, while preserving the existing dashboard flow and styles.

## Implemented
- Isolated Option Chain Pro visual system with scoped CSS and `.oe-chain-*` aliases.
- Existing dashboard global classes (`table`, `card`, `grid`, `sidebar`, `toolbar`) are not modified.
- Full-width professional page behavior inside the current dashboard under **Options Intelligence**.
- Responsive Option Chain Pro layout:
  - CALLS / STRIKE / PUTS table.
  - Right-side OptionEdge_AI Intelligence panel.
  - Bottom metrics cards.
  - OI / Greeks toggle.
  - ATM strike highlight.
  - Honest data-quality warnings for partial live chains.
- Expanded live option-chain input categories:
  - `option_chain`
  - `option_chain_snapshot`
  - `option_chain_snapshots`
  - `option_chain_ticks`
  - `option_quotes`
  - `live_option_chain`
  - `kite_option_chain`
  - `broker_option_chain`
  - `kite_quotes`
  - `option_quote_snapshot`
- Builder supports combined CE/PE rows and leg-style records.
- No fake/dummy strike rows are inserted.
- Data statuses:
  - `LIVE_FULL`
  - `LIVE_PARTIAL`
  - `NO_CHAIN_DATA`
- Added Option Data Quality export sheet.
- PAPER/LIVE behavior remains observe-only pending explicit promotion.

## Important data note
The dashboard can match Zerodha/Kite values only when the runtime captures the corresponding real Kite/live option-chain quote/OI/IV/Greeks fields. This patch does not fabricate missing rows or values. Partial capture remains clearly marked as `LIVE_PARTIAL`.

## Validation
- `python -m compileall optionedge_ai tests` passed.
- Full test suite passed: `189 passed, 1 warning`.
- Dashboard payload smoke test passed for BANKNIFTY.
- Options Intelligence regression passed.
- CSS isolation checks passed.
