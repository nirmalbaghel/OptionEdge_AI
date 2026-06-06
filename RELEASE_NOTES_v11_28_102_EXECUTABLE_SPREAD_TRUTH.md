# OptionEdge_AI v11_28_102 — Executable Spread Truth + Small-Capital Strategy Approval Hardening

## Summary
- Hardened executable spread truth before strategy approval.
- Reused existing `ExecutableSpreadPricingEngine`, `StrikeCombinationOptimizer`, `SpreadLegValidator`, `PreTradeRiskChecker`, and decision pipeline integration.
- Added explicit rejection codes for price, liquidity, premium, RR, POP/EV, expiry, capital, and lot-size failures.
- Added leg-level spread-truth diagnostics into decision intelligence for dashboard/report consumption.
- Preserved PAPER/LIVE shared decision path and did not place real orders during validation.

## Verification
- `python -m compileall -q optionedge_ai` passed.
- Focused regression tests passed: `18 passed`.
- `python -m optionedge_ai.main --help` passed with exit code 0.

## Honest limitations
- Live-market runtime, broker execution, and dashboard visual validation are NOT VERIFIABLE in this environment and must be confirmed on the user machine.
