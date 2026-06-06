# OptionEdge_AI v11.28 — Trade Decision Intelligence Patch

## Base
- Built on v11.27 professional command dashboard base.
- Preserves v11.26/v11.27 operational modules and dashboard-server flow.
- Adds OptionEdge_AI uploaded logo branding to browser dashboard.

## Core Goal
This patch does not try to increase trade frequency. It makes the system stricter before trade execution:

```
signal -> market condition -> MTF confirmation -> strategy suitability -> trade quality score -> option premium/OI/volume risk -> entry quality -> capital/risk approval -> approve/reject/wait
```

## New Intelligence Modules
- `optionedge_ai/intelligence/market_regime_classifier.py` — decides whether market is tradable before strategy selection.
- `optionedge_ai/intelligence/mtf_confirmation_engine.py` — hard gate using 30m/15m direction, 5m setup, 3m/1m entry timing.
- `optionedge_ai/intelligence/strategy_suitability_engine.py` — blocks strategies that do not match regime/volatility/MTF context.
- `optionedge_ai/intelligence/trade_quality_scorer.py` — compulsory 100-point score.
- `optionedge_ai/intelligence/no_trade_filter.py` — converts hard conflicts into NO_TRADE.
- `optionedge_ai/intelligence/option_premium_risk_engine.py` — blocks unsafe premium/IV/spread/liquidity conditions.
- `optionedge_ai/intelligence/entry_timing_validator.py` — waits/rejects late or extended lower-timeframe entries.
- `optionedge_ai/intelligence/orderflow_oi_fusion_engine.py` — fuses PCR, OI walls, volume and order-flow bias.
- `optionedge_ai/intelligence/risk_approval_engine.py` — final RR/capital/portfolio risk gate.
- `optionedge_ai/intelligence/exit_intelligence_engine.py` — adds intelligent exit, premium-decay, MTF-break and time-stop rules.
- `optionedge_ai/intelligence/trade_failure_analyzer.py` — classifies post-trade loss reasons.
- `optionedge_ai/intelligence/trade_decision_intelligence_layer.py` — orchestrates all hard gates.
- `optionedge_ai/intelligence/decision_explanation_builder.py` — builds dashboard explanations.

## Hard Gate Rules
- Market unclear = NO_TRADE.
- 30m/15m structure conflict = REJECT.
- 5m setup conflict with higher timeframe = REJECT.
- 3m/1m not aligned = WAIT when quality is not strong.
- Prediction `BLOCK_NO_TRADE` = hard reject.
- Sideways/choppy + directional option buying = reject unless hard MTF context supports it.
- High IV + high premium decay + option buying = reject.
- Weak liquidity or wide spread = reject.
- Trade quality score below 75 = reject.

## Dashboard Changes
- New `Trade Decision Intelligence` page.
- Symbol-aware dashboard: selected symbol is passed through every summary API call.
- Options command grid now shows trade quality, intelligence action, primary rejection reason and explanation.
- Market Prediction page is symbol-specific.
- Risk page includes hard rejection / no-trade decision grid.
- Capital / Greeks page includes options leg view, capital events and strike selection.
- Uses uploaded OptionEdge_AI logo in sidebar branding.

## Validation
- `python -m compileall optionedge_ai` passed.
