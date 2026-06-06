# OptionEdge_AI v11.28.30 — Institutional Data Truth Layer

## Purpose

This patch adds a fail-closed Institutional Data Truth Layer without replacing the existing OptionEdge_AI decision flow. The existing market scan → MTF → strategy suitability → premium/OI/Greeks/risk → capital/lot-size → execution flow remains intact. The new layer acts as a single-source-of-truth gate before execution in both PAPER and LIVE modes.

## New modules

- `optionedge_ai/data_truth/market_data_truth_engine.py`
- `optionedge_ai/data_truth/option_chain_quality_engine.py`
- `optionedge_ai/data_truth/quote_freshness_validator.py`
- `optionedge_ai/data_truth/websocket_broker_cross_validator.py`
- `optionedge_ai/data_truth/instrument_master_auto_refresher.py`
- `optionedge_ai/data_truth/data_gap_detector.py`
- `optionedge_ai/data_truth/stale_quote_kill_switch.py`
- `optionedge_ai/data_truth/models.py`

## Hard checks added

For every selected option leg, the system now validates:

- instrument token exists
- dynamic lot size is present
- selected strike exists in option-chain rows
- LTP is present and positive
- bid/ask are present, valid, and not inverted
- bid/ask spread is within configured tolerance
- selected-leg depth is available for intended quantity
- quote timestamp is fresh
- instrument master cache is fresh/loaded
- option-chain rows are complete
- websocket/broker quote mismatch is checked when websocket feed is configured
- broker execution quote is revalidated before PAPER/LIVE execution

## Fail-closed rules

- No fresh quote = no trade
- No bid/ask = no trade
- No depth = no trade
- Stale/missing instrument master = no trade when configured as blocking
- Websocket disconnected = no trade when websocket feed is configured/required
- Broker quote unavailable before execution = no trade when `data_truth.require_broker_quote_on_execution=true`

## Integration points

- `TradeDecisionIntelligenceLayer` now uses the new Data Truth layer during candidate evaluation.
- `AppOrchestrator` validates Data Truth before supervisor/capital execution gates and again after capital resizing.
- `LiveSnapshotProvider` now enriches option-chain rows with quote timestamps, depth quantities, broker LTP, lot size, and instrument token metadata for selected-leg validation.
- Dashboard/Excel reporting includes `data_truth` and `data_truth_legs` logs.

## Dashboard/Excel visibility

New report sheets:

- `Data Truth Gate`
- `Data Truth Legs`

New log categories:

- `data_truth`
- `data_truth_legs`

The dashboard can show:

- Data Truth Score
- Data Reliability: SAFE / DEGRADED / BLOCKED
- Quote Age
- Broker/Websocket Match diagnostics
- Selected Leg Depth
- Instrument Master Age
- Per-leg rejection reasons

## Config added

```yaml
data_truth:
  enabled: true
  fail_closed: true
  min_data_truth_score: 85.0
  max_quote_age_seconds: 7
  max_websocket_age_seconds: 5
  require_broker_quote_on_execution: true
  require_websocket_for_execution: false
  max_broker_websocket_mismatch_pct: 2.0
  min_option_chain_rows: 8
  require_selected_leg_row: true
  require_instrument_token: true
  require_lot_size: true
  require_depth: true
  min_depth_qty_multiplier: 1.0
  max_bid_ask_spread_pct: 4.0
  pause_trading_on_block: false
```

`require_websocket_for_execution=false` allows REST-quote-only operation until `KiteWebSocketFeed` is wired into long-running runtime sessions. If a websocket feed is attached and unhealthy, the gate fails closed. Set it to `true` when using websocket as mandatory market truth.

## Tests

Added:

- `tests/test_v11_28_30_institutional_data_truth_layer.py`

Validation:

```text
132 passed, 1 warning
```

## Latest patch chain included

- v25 loss prevention
- v26 dynamic lot-size safety
- v27 exit/P&L/multi-leg safety
- v28 institutional proof + execution reliability
- v29 desk-grade strategy + execution proof upgrades
- v30 institutional data truth layer
