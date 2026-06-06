# OptionEdge_AI v11_28_141 - Context, MTF, Rejection, Expiry Intelligence Hardening

## Base
OptionEdge_AI_v11_28_140_Post_Decision_Event_Bus_Non_Blocking_Observability_REVERIFIED.zip

## Scope
- Added explicit MTF/entry-timing availability truth.
- Added expiry-universe truth without fake expiries.
- Added event/professional context freshness/status truth.
- Stabilized chart/preflight cache keys using ATM bucket + candle/regime context instead of raw decimal spot noise.
- Extended rejection classification with specific DATA_UNSAFE, SLA, regime, chop, MTF, expiry, and analysis-basis reason codes.
- Added decision-basis truth for FAST_PATH / deep matrix / AI shadow status visibility.
- Added operator display normalization for selected_strategy=None and risk NOT_EVALUATED capital display.
- Added market-time taxonomy normalizer to prevent OUT_OF_MARKET during market-open final minutes.

## Safety
- No timeout threshold increase.
- No fake MTF candles.
- No fake expiry universe.
- No LTP-as-bid/ask behavior added.
- No real orders or LIVE execution during tests.
- Phase 1/2/3/4 remediation tests preserved.

## Tests
`python -m pytest tests/remediation -q` => 67 passed.
