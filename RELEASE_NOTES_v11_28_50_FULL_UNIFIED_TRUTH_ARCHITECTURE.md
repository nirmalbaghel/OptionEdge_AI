# OptionEdge_AI v11.28.50 — Full Unified Truth Architecture

## Purpose
This patch converts the v11.28.49 Unified Truth Hub into a broader top-to-bottom truth framework so any data used in more than one place is represented through a centralized truth stream rather than private module-level copies.

Institutional rule implemented:

> The data used by decision-making must be the same data shown on dashboard, exported to Excel/reports, sent in alerts, and preserved in audit/replay.

## Added/extended unified truth layers

- Instrument Master Truth
- Market Session Truth
- Candle / MTF Truth
- Market Data Truth
- Option Chain / OI / Greeks Truth
- Strategy Signal Truth
- AI / Prediction Truth
- Decision Explanation Truth
- Risk / Capital Truth
- Broker / Position Truth
- Execution / Order Lifecycle Truth
- P&L Truth
- Alert / Telegram / Popup Truth
- Report / Excel Truth
- Config / Runtime Mode Truth
- Audit / Replay Truth
- Common Data Quality Gate

## Centralization behavior

- A single `truth_id` is generated per decision scan/stage.
- All layers preserve the same `truth_id`.
- Dashboard, Excel/report, alerts and audit can use the same truth contract.
- No fake/dummy rows are created.
- No fallback-based silent decision is allowed.
- Execution plans fail closed if required critical layers are missing/stale/partial beyond safety tolerance.

## Dashboard/reporting

- Existing Unified Truth Hub page remains inside current dashboard under System/Safety reporting context.
- Existing dashboard global CSS/look-and-feel is not modified.
- Selected-symbol scope is preserved through the `instrument` field on all truth rows.
- Excel export now includes additional unified truth sheets for:
  - Instrument Master
  - Market Session
  - Candle MTF
  - Strategy Signal
  - AI Prediction
  - Execution Lifecycle
  - P&L Truth
  - Config Runtime
  - Audit Replay

## Safety

- PAPER/LIVE flow is preserved.
- Risk, broker, data-truth, governance, kill-switch and protection gates remain final.
- Unified Truth Hub does not place orders.
- Unified Truth Hub does not bypass existing execution safeguards.
- If data is incomplete, it exposes WAIT/NO_TRADE instead of silently approving execution.

## Validation

- Python compile check passed.
- Full regression passed: 193 passed, 1 warning.
