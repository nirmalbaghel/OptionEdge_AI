# OptionEdge_AI v11.28.62 — Unified Recovery / Restart Truth

## Purpose
This patch adds an institution-grade recovery/restart truth layer so OptionEdge_AI does not continue trading after restart/crash unless broker state, persisted state, protection, capital and last truth snapshot are reconciled.

## Implemented
- Added `RECOVERY_RESTART_TRUTH` as a first-class Unified Truth layer.
- Added `UnifiedRecoveryRestartAuthority`.
- Added recovery stamping through `LogRouter` without replacing the row's domain `truth_layer`.
- Added central mirror categories:
  - `unified_recovery_restart_truth`
  - `unified_recovery_restart_status`
  - `unified_recovery_restart_violations`
  - `unified_published_recovery_restart_truth`
- Added recovery checks for:
  - startup broker reconciliation
  - open trade recovery
  - pending order recovery
  - SL/target/protection verification after restart
  - capital/margin resync requirement
  - last unified truth snapshot restore
- Added Recovery / Restart Truth to:
  - Central Publish Mode
  - Central Read Mode
  - Hard Enforcement Mode
  - Unified Truth Hub dashboard
  - Excel export
  - restart state reconciliation report
- Hard enforcement now requires `RECOVERY_RESTART_TRUTH` before PAPER/LIVE pre-order approval.

## Safety behavior
- If broker pending orders exist after restart: `PENDING_ORDER_REQUIRES_RECOVERY` and `NO_TRADE`.
- If open positions exist without verified protection: `PROTECTION_MISSING_AFTER_RESTART` and `NO_TRADE`.
- If broker open positions do not match persisted state: `OPEN_POSITION_RECOVERY_REQUIRED` and `NO_TRADE`.
- If capital/margin requires resync: `CAPITAL_RESYNC_REQUIRED` and `NO_TRADE`.
- If last truth snapshot is not restored: `LAST_TRUTH_SNAPSHOT_MISSING` and `NO_TRADE`.
- Normal runtime rows are stamped as `RECOVERY_NOT_REQUIRED` and do not alter their primary truth layer.

## Preserved
- Existing PAPER/LIVE flow preserved.
- Existing risk/data-truth/broker/governance/kill-switch/human override gates not bypassed.
- Existing dashboard global CSS/look-and-feel untouched.
- No fake/dummy data added.
- `config/app_config.yaml` unchanged.
- `.vscode/launch.json` preserved.

## Validation
- Python compile passed.
- Full regression passed: 226 passed, 1 warning.
- New recovery/restart truth tests passed.
