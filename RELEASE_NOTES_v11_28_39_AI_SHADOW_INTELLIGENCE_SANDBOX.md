# OptionEdge_AI v11.28.39 — AI Shadow Intelligence Sandbox

## Purpose
This phase adds a sandbox-first ML/AI research layer without replacing or weakening the existing trading flow. PAPER and LIVE use the same AI observation model, but the AI layer has no order authority.

## Added / Upgraded

### AI Research Package
- `optionedge_ai/ai_research/feature_store.py`
- `optionedge_ai/ai_research/regime_model_trainer.py`
- `optionedge_ai/ai_research/move_probability_model.py`
- `optionedge_ai/ai_research/entry_quality_model.py`
- `optionedge_ai/ai_research/exit_quality_model.py`
- `optionedge_ai/ai_research/slippage_prediction_model.py`
- `optionedge_ai/ai_research/model_drift_monitor.py`
- `optionedge_ai/ai_research/ai_shadow_decision_engine.py`

### Predictions
The AI shadow layer estimates:
- regime probability
- breakout probability
- range probability
- option premium decay risk
- slippage risk
- false-breakout probability
- entry quality
- exit urgency
- drift status

### Sandbox Governance
AI cannot:
- place direct live orders
- autonomously promote strategies
- override risk limits
- override broker execution
- bypass governance

Promotion path remains:
`AI idea → shadow → paper → restricted live → live`.

### Dashboard
Added grouped page:
`Review, Replay & Research → AI Shadow Intelligence`

The page includes:
- AI shadow decision records
- AI feature store
- drift/confidence review
- promotion governance explanation

Dashboard selected-symbol filtering and existing professional table readability are preserved.

### Excel
Added sheets:
- `AI Shadow Intelligence`
- `AI Feature Store`

## Validation
- Targeted AI tests: 3 passed
- Full regression: 162 passed, 1 warning
- compileall: passed
- dashboard hard dry-run: passed
- launch.json diff check: passed
- config YAML + duplicate key check: passed
