# OptionEdge_AI v11.14 — Intelligent Gate Fixes + Configurable RR + Paper Margin Simulation

This patch is based on v11.13 console-capture/manual-NOOP fixed build.

## What was fixed

1. **Synthetic arbitrage hard-gated**
   - `synthetic_future_arbitrage` is disabled by default until a real put-call-parity/basis edge validator and dedicated arbitrage executor are enabled.
   - It no longer dominates ranking and then maps to a generic CE spread.

2. **Intelligent candidate fallback**
   - If the top candidate fails symbol, RR, risk or entry gate, the pipeline now evaluates the next ranked candidate instead of stopping immediately.
   - Candidate logs now show `FINAL_GATE_REJECTED` with the exact rejection stage/reason.

3. **Configurable risk-reward threshold**
   - Default paper-testing RR is now configurable at `risk_reward.minimum_rr: 1.2`.
   - You can later change it to `1.5`, `2.0`, etc. from `config/app_config.yaml`.
   - Rejection classifier no longer hard-codes `1.5`.

4. **Paper-mode margin handling fixed**
   - PAPER/SHADOW mode can use simulated margin when broker margin is unknown/invalid.
   - LIVE/RESTRICTED still fail closed on unknown/invalid margin.
   - Fixes repeated `INSUFFICIENT_MARGIN_OR_BROKER_MARGIN_UNKNOWN` blocking in paper validation.

5. **Risk log consistency improved**
   - Margin approval now reflects mode-aware margin policy.
   - Paper margin simulation logs include `PAPER_MARGIN_SIMULATED`.

6. **Directional flexible strategies fixed**
   - `debit_spread_momentum` and `oi_shift_breakout` now build PE spreads in bearish chart context instead of always creating CE spreads.

## Important default config changes

```yaml
risk_reward:
  minimum_rr: 1.2
  preferred_rr: 1.5
  reject_below_rr: 1.0

risk:
  paper_margin_mode: SIMULATED
  simulated_capital: 200000
  block_paper_on_broker_margin_unknown: false

strategy:
  max_candidates: 12
  synthetic_future_arbitrage:
    enabled: false
    dedicated_executor_enabled: false
    require_confirmed_edge: true
```

## Validation

- Python compile check: passed
- Pytest: 30 passed
