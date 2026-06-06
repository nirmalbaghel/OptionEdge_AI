# OptionEdge_AI v11.28.42 - Desk-Grade Position Reconciliation Repair

## Purpose
This patch fixes the broker-desync pause caused by stale expired local/PAPER option positions remaining in `data/positions/open_positions.json` after expiry.

## What changed
- Added institutional startup/open-position reconciliation repair.
- Expired PAPER/SHADOW/RESEARCH/BACKTEST/REPLAY positions are automatically closed and removed from active state when all legs are past expiry.
- LIVE/RESTRICTED expired positions are only auto-reconciled when broker positions are readable and broker is flat for those symbols.
- LIVE/RESTRICTED positions that still appear at broker remain fail-closed and require manual/broker confirmation.
- Broker hard gate no longer compares simulated PAPER/SHADOW/RESEARCH positions against real broker positions by default.
- The dashboard Self Governance page now includes Startup Position Reconciliation Repair details.
- Dashboard socket writes now handle browser refresh/abort safely without noisy `WinError 10053` tracebacks.
- Existing `.vscode/launch.json` profiles are preserved.

## Why this is safer
The system no longer becomes endlessly paused because of previous-day PAPER option legs, but it still blocks real LIVE exposure mismatch. This preserves capital safety without making the system unnecessarily tradeless.

## Tests run
- `python3 -m compileall -q optionedge_ai tests`
- `python3 -m pytest -q tests/test_v11_28_42_position_reconciliation_repair.py`
- `python3 -m pytest -q tests/test_institutional_proof_layer.py tests/test_v11_28_40_compliance_governance.py tests/test_v11_28_41_self_governance.py tests/test_v11_28_42_position_reconciliation_repair.py`

## Result
All targeted regression tests passed.
