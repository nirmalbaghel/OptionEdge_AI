# OptionEdge_AI v11.28.48 — Unified Live Option Chain Data Truth Layer

## Objective
This patch closes the critical gap where decision-making, dashboard pages, Excel export and reports could consume different option-chain sources. OptionEdge_AI now has a single broker/Kite-backed live option-chain data-truth stream for Option Chain Pro, OI/Greeks, Market Mood, Strike Insights and the decision pipeline.

## Implemented

### Unified Live Option Chain Data Truth Layer
- Added `optionedge_ai/options_intelligence/live_option_chain_data_truth.py`.
- Runtime broker/Kite quote rows are enriched through the same data-truth engine before downstream use.
- Same enriched rows are used for:
  - decision pipeline option rows,
  - dashboard Option Chain Pro,
  - OI/Greeks Market Mood,
  - Strike Insights,
  - Excel/report exports.

### Broker-backed option-chain persistence
- Live option-chain snapshots are now persisted into dashboard-readable categories:
  - `live_option_chain`
  - `option_chain`
  - `option_quotes`
  - `option_chain_ticks`
  - `option_chain_snapshot`
  - `live_option_chain_summary`
  - `option_data_truth_gate`
- No fake/dummy rows are generated.
- If Kite/live capture only returns partial data, dashboard and reports show that honestly as `LIVE_PARTIAL`.

### IV, Greeks and OI change bridge
- Per-strike CE/PE rows are enriched with:
  - bid/ask/mid,
  - OI,
  - OI change and OI change percent from previous persisted state,
  - IV solved from live option price when missing,
  - Delta, Gamma, Theta, Vega, Rho calculated from the same live chain.
- PCR, Max Pain, ATM IV, IV rank approximation, support zone and resistance zone are calculated from the unified live chain.

### Hard data-quality gate
- Unified option-chain gate now validates:
  - live spot,
  - minimum strike ladder size,
  - OI availability,
  - bid/ask availability,
  - IV/Greeks calculation availability,
  - stale option quote rows.
- If required live option-chain data is missing/stale/partial, the decision pipeline receives a rejected data-quality status and must return/wait instead of silently allowing execution.

### Dashboard source cleanup
- Option Chain Intelligence builder no longer silently builds professional option-chain pages from `trade_legs`, `data_truth_legs`, or `strike_selection` fallbacks.
- Dashboard now uses only the unified live option-chain categories for the professional chain view.
- This prevents a situation where dashboard is partial but decision-making is using another source.

### Existing dashboard protection
- Existing dashboard flow and page styling remain isolated.
- Option Chain Pro UI remains inside the current dashboard under Options Intelligence.
- No separate external URL/app was introduced.
- Existing global dashboard CSS classes were not changed for this data-truth patch.

## Validation
- `python -m compileall -q optionedge_ai` passed.
- Full regression passed: `191 passed, 1 warning`.
- Added regression coverage for:
  - unified option-chain persistence,
  - dashboard consuming the same unified live-chain source,
  - no fallback to trade/strike artifacts,
  - partial-data hard gate behavior.

## Important runtime note
This patch does not fabricate Zerodha/Kite values. Exact match with Zerodha depends on valid Kite credentials, fresh instrument master, selected expiry mapping and live quote/OI availability at runtime. Missing live data is shown and gated honestly instead of being filled with dummy rows.
