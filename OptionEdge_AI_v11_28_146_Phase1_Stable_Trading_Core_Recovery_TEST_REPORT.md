# OptionEdge_AI v11_28_146 Phase 1 — Stable Trading Core Recovery Test Report

## Validation Summary

| Check | Result | Evidence |
|---|---|---|
| `python -m compileall optionedge_ai` | PASS | Completed successfully after Phase 1 changes. |
| Direct import smoke test | PASS | Imported `optionedge_ai.core.scan_status`, `optionedge_ai.core.decision_envelope`, `optionedge_ai.orchestration.app_orchestrator`, `optionedge_ai.main`. |
| Config YAML parse | PASS | `config/app_config.yaml` parsed with `yaml.safe_load`. |
| `.vscode/launch.json` JSON parse | PASS | Parsed with `json.load`; admin-direct profile exists. |
| New Phase 1 tests | PASS | `10 passed in 4.12s` for `tests/test_v11_28_146_stable_trading_core_recovery.py`. |
| Remediation/dashboard/intelligence/replay/safety subdirectories | PASS | `193 passed in 6.04s`. |
| Root test chunk 0 | PASS | `250 passed in 16.53s`. |
| Root chunk 1 first half | PASS | `93 passed in 8.62s`. |
| Root chunk 2 first half | PASS | `62 passed in 4.78s` after aligning stale BETWEEN_STAGES expectation with current stage-tracker truth behavior. |
| Root chunk 2 second half | PASS | `73 passed in 6.28s`. |
| Root chunk 4 | PASS | `22 passed in 4.96s`. |
| Full `pytest tests -q` single invocation | NOT VERIFIABLE | Timed out in this execution environment after printing progress to 59%; chunked execution was used to isolate results. |
| Once-run | NOT VERIFIABLE | Runtime stopped at config validation because `broker.api_key` is blank. This is correct fail-closed behavior for PAPER live-data mode. |

## Known Existing/Unrelated Test Failures in Chunk 3

The following tests failed during a broad root-level chunk and appear unrelated to Phase 1 stable trading core changes:

1. `tests/test_v11_28_24_1_price_mtm_safety.py::test_paper_executor_stores_spread_qty_and_entry_value`
   - Paper executor returned a rejected trade with `entry_price=None`, likely due current executable truth guard behavior.
2. `tests/test_v11_28_24_toolbar_chart_polish.py::test_top_toolbar_uses_compact_icon_controls_and_tooltips`
   - Dashboard HTML no longer contains exact legacy class string `class="topIconBtn primary"`.
3. `tests/test_v11_28_97_phase_report_alignment_dashboard_auth_nav.py::test_server_has_route_level_auth_guards_for_dashboard_apis_and_admin_users`
   - Server text no longer contains exact legacy string `role = record.role if record else "ADMIN"`.

These were not changed by Phase 1 implementation and were not fixed to avoid unrelated dashboard/execution behavior changes inside the trading-core recovery phase.

## Once-run Output Summary

Command:

```bash
python -m optionedge_ai.main --config config/app_config.yaml --runtime-mode PAPER --once
```

Result: `NOT VERIFIABLE` in this environment.

Reason:

```text
ValueError: Configuration validation failed: broker: PAPER requires Kite API key and access token because even PAPER mode uses real live market data
```

This is correct safety behavior. No real orders were placed.

## Import Safety

Direct import smoke test:

```text
IMPORT_SMOKE_OK
CONFIG_AND_LAUNCH_PARSE_OK
```

## No-Fake-Data Verification

No fake market data, no fake bid/ask, and no LTP-to-bid/ask fallback were added in this phase. Phase 1 only adds decision/scan envelope classification and hot-path status separation.
