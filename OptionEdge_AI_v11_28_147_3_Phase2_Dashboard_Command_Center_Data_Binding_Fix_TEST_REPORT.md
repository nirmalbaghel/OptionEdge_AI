# OptionEdge_AI v11_28_147_3 — Test Report

## Validation commands executed

### Compile
```bash
python -m compileall -q optionedge_ai
```
Result: PASS

### Phase 1 regression
```bash
python -m pytest tests/test_v11_28_146_stable_trading_core_recovery.py -q
```
Result: PASS — 10 passed

### Phase 2 quote truth regression
```bash
python -m pytest tests/test_v11_28_147_quote_truth_data_truth_rebuild.py -q
```
Result: PASS — 9 passed

### Dashboard visibility regression
```bash
python -m pytest tests/test_v11_28_147_dashboard_visibility_recovery.py -q
```
Result: PASS — 6 passed

### v147.2 render side-effect regression
```bash
python -m pytest tests/test_v11_28_147_2_dashboard_render_sideeffect_hotfix.py -q
```
Result: PASS — 2 passed

### v147.3 Command Center binding tests
```bash
python -m pytest tests/test_v11_28_147_3_dashboard_command_center_data_binding.py -q
```
Result: PASS — 5 passed

### Import/config/launch smoke
Validated:
- `optionedge_ai.core.scan_status`
- `optionedge_ai.core.decision_envelope`
- `optionedge_ai.core.quote_truth_status`
- `optionedge_ai.core.data_truth_envelope`
- `optionedge_ai.realtime_dashboard.command_center_data_binding`
- `config/app_config.yaml`
- `.vscode/launch.json`

Result: PASS

### Once-run
```bash
python -m optionedge_ai.main --config config/app_config.yaml --runtime-mode PAPER --once
```
Result: NOT VERIFIABLE — fails closed because sandbox config has blank Kite API key/access token.

### Full suite
```bash
python -m pytest tests -q
```
Result: PARTIAL — progressed to 72% and timed out in execution window.

## Summary
Targeted patch validations passed. Full-suite completion and live browser validation remain environment-limited.
