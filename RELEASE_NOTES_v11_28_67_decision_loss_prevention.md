# OptionEdge_AI v11.28.67 - Decision Loss Prevention Hardening

This patch extends v11.28.66 decision-truth hardening with institutional loss-prevention gates that do **not** impose blind max-trades-per-day or max-trades-per-symbol limits.

## Implemented

- Selected-leg executable liquidity hard gate:
  - max selected-leg bid/ask spread percentage
  - minimum bid quantity
  - minimum ask quantity
  - minimum traded volume
  - missing depth blocks decision in PAPER/LIVE
- Option-premium reality hard gate:
  - cost-adjusted RR floor
  - slippage-adjusted EV must remain positive
  - bid/ask cost cannot consume excessive EV
  - expensive premium + high/extreme decay blocks trade
- Market shock / opening trap hard gates:
  - high-impact event/news lock block
  - volatility spike / sudden candle expansion block
  - unsafe gap/opening range trap block
  - no-trade gap playbook block
- MTF / chase-entry hard gates:
  - MTF conflict block
  - minimum MTF alignment score
  - overextension/chase-risk block
- Exit protection hardening:
  - full-position hard exit action when spread collapses beyond configured threshold
  - hard exit on stale selected-leg quote age
  - hard exit on liquidity deterioration
  - hard exit on high/extreme premium decay while spread is below entry
- Post-confirmation revalidation:
  - after Telegram/manual confirmation, data truth is rechecked before governance/order routing
  - stale/unsafe quotes after approval block execution

## Important design choice

This patch intentionally avoids fixed hard trade-count limits. Trending market continuation remains possible if every fresh setup passes data truth, liquidity, premium, MTF, broker, capital and execution gates.

## Verification

- `python -m compileall -q optionedge_ai tests`
- `pytest -q --tb=short`
- Result: `248 passed, 1 warning`
