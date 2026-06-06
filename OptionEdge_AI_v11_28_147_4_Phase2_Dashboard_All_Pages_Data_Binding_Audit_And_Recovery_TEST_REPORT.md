# OptionEdge_AI v11_28_147_4 Test Report

## Commands executed

```bash
python -m compileall -q optionedge_ai
python -m pytest tests/test_v11_28_146_stable_trading_core_recovery.py tests/test_v11_28_147_quote_truth_data_truth_rebuild.py tests/test_v11_28_147_2_dashboard_render_sideeffect_hotfix.py tests/test_v11_28_147_3_dashboard_command_center_data_binding.py tests/test_v11_28_147_4_dashboard_all_pages_data_binding.py tests/test_v11_28_147_4_dashboard_known_error_closure.py tests/test_v11_28_147_4_live_chart_cockpit_candle_data_closure.py -q
python -m pytest tests -q
python -m optionedge_ai.main --config config/app_config.yaml --runtime-mode PAPER --once
```

## Results

| Validation | Result | Notes |
|---|---:|---|
| compileall | PASS | all modules compile |
| Phase 1 regression | PASS | included in targeted 35 pass run |
| Phase 2 quote truth | PASS | included in targeted 35 pass run |
| v147.2 dashboard side-effect | PASS | included in targeted 35 pass run |
| v147.3 command-center binding | PASS | included in targeted 35 pass run |
| v147.4 all-page binding | PASS | new tests pass |
| v147.4 known error closure | PASS | new tests pass |
| v147.4 Live Chart Cockpit candle closure | PASS | new tests pass |
| targeted total | PASS | 35 passed in 3.15s |
| full pytest | PARTIAL_WITH_REASON | reached 64% before 300s timeout; earlier legacy failure fixed and rerun showed no failures before timeout |
| import smoke | PASS | all required realtime dashboard modules import |
| YAML parse | PASS | config/app_config.yaml parsed |
| launch.json parse | PASS | admin direct profile present |
| once-run | NOT_VERIFIABLE | fails due missing Kite API key/access token in sandbox config |

## Fixed during test pass
A legacy candlestick test expected the diagnostic text to contain `No candle data`. The v147.4 diagnostic was adjusted to start with `No candle data: no OHLC candle rows found for selected instrument/timeframe.` while still replacing the old generic-only message with structured diagnostics.
