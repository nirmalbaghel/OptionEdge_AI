# OptionEdge_AI v11.28.49 — Unified Data Truth Framework

## Objective

This patch implements a top-to-bottom unified data-truth framework so the data used by the decision engine is the same data exposed to the dashboard, Excel/report exports, alerts, and audit logs.

Core rule:

> Jo data decision engine use kare, wahi dashboard dikhaye, wahi Excel/report me aaye, wahi alert me jaye, aur wahi audit log me preserve ho.

## Implemented

### 1. Unified Truth Hub

Added:

- `optionedge_ai/unified_truth/__init__.py`
- `optionedge_ai/unified_truth/unified_truth_hub.py`

The hub normalizes these layers into a shared `truth_id`:

- Market Data Truth
- Option Chain Data Truth
- Broker / Position Truth
- Capital / Risk Truth
- Trade Lifecycle Truth
- Decision Explanation Truth
- Alert Event Truth
- Report / Excel Truth
- Common Data Quality Gate

### 2. Runtime publishing

`AppOrchestrator` now publishes unified truth snapshots at these key stages:

- `POST_DECISION`
- `PRE_EXECUTION_DATA_TRUTH`
- `POST_CAPITAL_DATA_TRUTH`

These records are written without changing the existing execution flow or bypassing existing gates.

### 3. New log categories

Added first-class categories:

- `unified_data_truth`
- `unified_truth_layers`
- `unified_data_quality_gate`
- `unified_market_data_truth`
- `unified_option_chain_truth`
- `unified_position_broker_truth`
- `unified_capital_risk_truth`
- `unified_trade_lifecycle_truth`
- `unified_decision_explanation_truth`
- `unified_alert_event_truth`
- `unified_report_excel_truth`
- `unified_common_data_quality_gate`

### 4. Dashboard page

Added dashboard page under:

`System, Safety & Reports → Unified Truth Hub`

The page shows selected-symbol scoped:

- Unified Truth Snapshots
- Layer Gate Status
- Market + Option Chain Truth
- Capital + Broker + Lifecycle Truth
- Decision Explanation / Alert / Report Contract

### 5. Excel export

Added Excel sheets:

- Unified Data Truth
- Unified Truth Layers
- Unified Market Data
- Unified Option Chain
- Unified Broker Position
- Unified Capital Risk
- Unified Lifecycle
- Unified Explanation
- Unified Alerts

### 6. Safety behavior

- Existing PAPER/LIVE execution flow remains unchanged.
- Existing Data Truth, Capital, Broker, Governance, Kill-Switch, and Execution gates remain final.
- Unified Truth Hub is an auditable source-normalization layer; it does not bypass risk/execution controls.
- Missing/stale/partial critical truth is visible as WAIT / NO_TRADE / BLOCK instead of silent fallback.
- No fake/dummy data was added.

## Validation

- Python compile check passed.
- Dashboard payload smoke test passed.
- Excel report generation smoke test passed.
- Full regression suite passed: 191 passed, 1 warning.

## Config

- `config/app_config.yaml` unchanged.
- `.vscode/launch.json` preserved.
