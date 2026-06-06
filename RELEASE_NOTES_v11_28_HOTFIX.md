# OptionEdge_AI v11.28.1 Hotfix - Institutional Execution Gate

## Purpose
This hotfix tightens the v11.28 Trade Decision Intelligence Layer so that WATCH / PAPER_REVIEW / 75-84 score trades never become executable APPROVED decisions.

## Key Rule
Signal is only a candidate. Final execution is allowed only when:

- hard market-regime gate passes
- 30m/15m direction gate passes
- 5m setup confirmation passes
- 3m/1m entry timing passes
- OI + volume + option premium safety passes
- risk and RR approval passes
- final intelligence action is `ALLOW`
- final trade quality score is `>= 85`

## Behavior
- Score < 75: NO_TRADE / REJECT
- Score 75-84: WATCH only, not executable
- Score >= 85 + action ALLOW: executable candidate

## Files Changed
- `optionedge_ai/intelligence/trade_decision_intelligence_layer.py`
- `optionedge_ai/orchestration/decision_pipeline.py`
- `optionedge_ai/contracts/models.py`
- `config/app_config.yaml`

## Schema
`SCHEMA_VERSION = 7.4.1`
