# OptionEdge_AI v11.28.31 — Institutional Volatility Surface & Skew Intelligence

## Purpose
This patch adds the Phase-2 options-intelligence layer on top of v11.28.30 without replacing the existing MTF → strategy → risk → execution flow. It adds volatility surface, skew, term-structure, IV rank/percentile, realized-vs-implied, variance risk premium, vol-crush risk and expected-move intelligence as a professional risk and strategy-selection gate.

## Flow Safety
- Existing decision pipeline remains intact.
- PAPER and LIVE use the same volatility gate logic.
- Execution mode remains mode-specific only at the final order execution layer.
- No dummy/fake volatility constants are injected. Broker/chain IV is used when available; otherwise IV is solved from current option mid/LTP using Black-Scholes inversion.

## New Modules
- `optionedge_ai/volatility/models.py`
- `optionedge_ai/volatility/black_scholes.py`
- `optionedge_ai/volatility/volatility_surface_builder.py`
- `optionedge_ai/volatility/skew_curve_engine.py`
- `optionedge_ai/volatility/term_structure_engine.py`
- `optionedge_ai/volatility/iv_rank_percentile_engine.py`
- `optionedge_ai/volatility/realized_vs_implied_engine.py`
- `optionedge_ai/volatility/variance_risk_premium_engine.py`
- `optionedge_ai/volatility/vol_regime_classifier.py`
- `optionedge_ai/volatility/vol_crush_risk_engine.py`
- `optionedge_ai/volatility/expected_move_engine.py`
- `optionedge_ai/volatility/volatility_intelligence_engine.py`

## Dashboard
New grouped page under **System, Safety & Reports**:
- Volatility Surface & Skew Intelligence
- selected-symbol scoped summary
- surface by expiry
- skew and term-structure table
- volatility decision records

Existing table readability is preserved through wrapped text and professional panels.

## Excel Report
New sheets:
- Vol Intelligence
- Vol Surface
- Vol Skew Term

## Regression and dry-run validation
- Full regression: `135 passed, 1 warning`
- Targeted volatility tests: `3 passed`
- Dashboard payload hard dry-run: `dashboard ok dict_keys(['summary', 'records', 'surface', 'skew', 'term_structure'])`

## Important Production Notes
- If IV is missing, the engine derives IV from live option price, spot, strike and DTE.
- If the surface has insufficient quality/points, the gate fails closed.
- `volatility_intelligence.fail_closed: true` is enabled by default.
