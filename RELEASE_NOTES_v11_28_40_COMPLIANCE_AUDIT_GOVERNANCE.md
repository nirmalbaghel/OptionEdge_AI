# OptionEdge_AI v11.28.40 — Compliance, Audit & Governance Layer

## Purpose
This patch upgrades OptionEdge_AI with a professional compliance, audit and governance layer without changing the existing trading flow. PAPER and LIVE now use the same order-governance identity model so a paper decision and a controlled live decision can be audited using the same fields.

## Added / Upgraded

### Governance package
- `optionedge_ai/governance/immutable_audit_logger.py`
- `optionedge_ai/governance/decision_snapshot_hasher.py`
- `optionedge_ai/governance/config_version_tracker.py`
- `optionedge_ai/governance/model_version_tracker.py`
- `optionedge_ai/governance/algo_id_manager.py`
- `optionedge_ai/governance/order_tagging_engine.py`
- `optionedge_ai/governance/manual_override_logger.py`
- `optionedge_ai/governance/compliance_report_exporter.py`
- `optionedge_ai/governance/governance_engine.py`

### Every order candidate now gets
- Strategy ID
- Algo ID
- Config version fingerprint
- Model/research-code version fingerprint
- Decision snapshot hash
- Input market-data hash
- Risk approval ID
- Broker-safe order tag
- Timestamp
- Reason for entry
- Reason for exit, when available
- Human/manual override status, when available

### Audit behavior
- Pre-order audit row before execution.
- Post-order audit row after execution result.
- Append-only hash-chained local governance audit file.
- Dashboard-readable governance CSV categories.

### Dashboard
Updated grouped page:
- `System, Safety & Reports → Compliance & Governance`

The page includes:
- Compliance Status
- Audit Trail Viewer
- Decision Snapshot Hashes
- Order Tags, Config Version and Model Version
- Manual Override Audit
- Compliance Export Rows

Professional table/grid readability and selected-symbol filtering are preserved.

### Excel report
Added sheets:
- `Compliance Governance`
- `Decision Snapshots`
- `Order Tags Audit`

### Config
Added a single top-level `governance:` section with no duplicate top-level keys.

### VS Code
`.vscode/launch.json` is preserved from the uploaded profile file.

## Validation
- Targeted governance tests: passed
- Full regression: `165 passed, 1 warning`
- `compileall`: passed
- Dashboard hard dry-run: passed
- Excel hard dry-run: passed
- `launch.json` diff check: passed
- Config YAML parse + duplicate top-level check: passed
