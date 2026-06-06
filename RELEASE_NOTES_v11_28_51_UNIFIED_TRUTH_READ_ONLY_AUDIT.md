# OptionEdge_AI v11.28.51 — Unified Truth Read-Only Audit Mode

## Purpose
This patch adds the first safe audit phase for identifying modules that may still create/read/write private or duplicate data paths instead of using the Unified Truth contract.

## Key Rule
This is **read-only audit mode**. It does not change trade decisions, execution flow, broker calls, dashboard state, config, or live/paper behavior.

## Added
- `optionedge_ai/unified_truth/unified_truth_audit.py`
- Startup audit publisher integrated into `AppOrchestrator`.
- New audit log categories:
  - `unified_private_data_audit_summary`
  - `unified_private_data_audit_findings`
  - `unified_truth_audit_status`
- Dashboard Unified Truth Hub now shows:
  - Read-Only Private Data Audit summary
  - Private / Duplicate Data Path Findings
- Excel export now includes:
  - Unified Private Audit Summary
  - Unified Private Audit Findings

## What the audit identifies
The audit scans Python source code and flags candidate paths such as:
- direct broker/Kite quote/order/position fetches
- WebSocket/tick subscription producers
- direct CSV/JSON file IO that may be source-of-truth data
- direct log category writes that may need truth_id linkage
- local payload/snapshot builders for multi-surface data
- local IDs/timestamps that may need replay/truth linkage
- silent fallback hints that must not drive execution decisions

## Important
Findings are candidates, not automatic bugs. The next phase should review and classify each finding as:
- true source-of-truth producer
- derived/calculated output
- report-only/export-only output
- safe local internal state
- old path to redirect into Unified Truth

## Safety
- No fake/dummy data added.
- `config/app_config.yaml` unchanged.
- `.vscode/launch.json` preserved.
- Existing dashboard global CSS unchanged.
- PAPER/LIVE behavior unchanged.
- No trade execution gates bypassed.

## Validation
- Python compile passed.
- Full regression passed: 193 passed, 1 warning.
- Audit engine smoke test passed and produced read-only candidate findings without changing flow.
