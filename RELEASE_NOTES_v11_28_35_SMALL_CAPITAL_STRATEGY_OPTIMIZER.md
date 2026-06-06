# OptionEdge_AI v11.28.35 — Small Capital Strategy Optimizer Completion

This patch completes the small-capital intelligence layer that was only partially covered in v34.

## Highlights
- Small-capital strategy ranking now happens before final candidate fallback selection.
- Same-day expiry small-capital premium decay gate is explicit inside the governor.
- Expected move vs premium/theta decay comparison blocks capital-destructive same-day debit trades.
- Volatility-surface-aware premium overpricing check blocks expensive debit/long-premium trades when EV is not positive.
- Candidate capital-efficiency scoring includes EV, RR, POP, liquidity, slippage, exit reliability, setup quality, and risk penalty.
- Adaptive A/B/C opportunity bands remain: A-grade allow, B-grade reduced-size allow, C-grade paper/shadow tracking only.
- Capital growth ladder now includes drawdown, daily realized loss, consecutive-loss throttle, and anti-oversize winning-streak throttle.
- Daily risk, open exposure, capital blocked, and trade-count limits are enforced by the small-capital exposure engine.
- C-grade PAPER_ONLY opportunities are logged for future validation without allowing unrestricted live execution.
- Dashboard small-capital page preserves professional grid/table readability and selected-symbol filtering.
- Uploaded `.vscode/launch.json` profiles are preserved.

## Validation
- Targeted tests: 3 passed.
- Full regression: 149 passed, 1 warning.
- Compileall: passed.
