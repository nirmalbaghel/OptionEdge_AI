# RELEASE NOTES v11.28.105 — Controlled LIVE Enablement Gate + Manual Approval Safety

- Added `ControlledLiveEnablementGate` for strict manual-approval controlled-LIVE gating.
- Controlled LIVE is blocked by default through `controlled_live.enabled=false` behavior.
- Added manual approval validation for missing, expired, revoked, decision mismatch, strategy mismatch, risk change and order preview change.
- Added one-live-trade-at-a-time, defined-risk-only, daily-loss and per-trade-risk gates.
- Added hard `ExecutionRouter` assertion so LIVE order path cannot bypass controlled-live approval.
- Added focused tests proving no LIVE order path reaches broker without gate approval.
- Real broker/runtime/dashboard validation remains user-machine NOT VERIFIABLE.
