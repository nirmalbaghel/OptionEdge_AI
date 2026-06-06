from __future__ import annotations

import ast
import re
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


# v11.28.51: Read-only audit mode for private/duplicate data paths.
# This module DOES NOT change execution flow, data values, trade decisions, config,
# broker calls, dashboard styling, or old storage.  It only identifies places where
# a module appears to create/read/persist data that is also used by decision,
# dashboard, Excel/report, alerts or audit and therefore should be routed through
# Unified Truth in a later hardening/refactor phase.

MULTI_USE_KEYWORDS = {
    "instrument": "INSTRUMENT_MASTER_TRUTH",
    "tradingsymbol": "INSTRUMENT_MASTER_TRUTH",
    "instrument_token": "INSTRUMENT_MASTER_TRUTH",
    "lot_size": "INSTRUMENT_MASTER_TRUTH",
    "market_session": "MARKET_SESSION_TRUTH",
    "market_hours": "MARKET_SESSION_TRUTH",
    "holiday": "MARKET_SESSION_TRUTH",
    "candle": "CANDLE_MTF_TRUTH",
    "mtf": "CANDLE_MTF_TRUTH",
    "ohlc": "CANDLE_MTF_TRUTH",
    "quote": "MARKET_DATA_TRUTH",
    "ltp": "MARKET_DATA_TRUTH",
    "websocket": "MARKET_DATA_TRUTH",
    "tick": "MARKET_DATA_TRUTH",
    "option_chain": "OPTION_CHAIN_DATA_TRUTH",
    "option_rows": "OPTION_CHAIN_DATA_TRUTH",
    "greeks": "OPTION_CHAIN_DATA_TRUTH",
    "iv": "OPTION_CHAIN_DATA_TRUTH",
    "open_interest": "OPTION_CHAIN_DATA_TRUTH",
    "oi": "OPTION_CHAIN_DATA_TRUTH",
    "signal": "STRATEGY_SIGNAL_TRUTH",
    "strategy": "STRATEGY_SIGNAL_TRUTH",
    "prediction": "AI_PREDICTION_TRUTH",
    "ai_": "AI_PREDICTION_TRUTH",
    "decision_intelligence": "DECISION_EXPLANATION_TRUTH",
    "reject_reason": "DECISION_EXPLANATION_TRUTH",
    "reason": "DECISION_EXPLANATION_TRUTH",
    "capital": "RISK_CAPITAL_TRUTH",
    "risk": "RISK_CAPITAL_TRUTH",
    "wallet": "RISK_CAPITAL_TRUTH",
    "position": "BROKER_POSITION_TRUTH",
    "broker": "BROKER_POSITION_TRUTH",
    "order": "EXECUTION_LIFECYCLE_TRUTH",
    "execution": "EXECUTION_LIFECYCLE_TRUTH",
    "fill": "EXECUTION_LIFECYCLE_TRUTH",
    "pnl": "PNL_TRUTH",
    "mtm": "PNL_TRUTH",
    "alert": "ALERT_EVENT_TRUTH",
    "telegram": "ALERT_EVENT_TRUTH",
    "report": "REPORT_EXCEL_TRUTH",
    "excel": "REPORT_EXCEL_TRUTH",
    "config_snapshot": "CONFIG_SNAPSHOT_TRUTH",
    "runtime_config": "CONFIG_SNAPSHOT_TRUTH",
    "config": "CONFIG_RUNTIME_TRUTH",
    "settings": "CONFIG_RUNTIME_TRUTH",
    "audit": "AUDIT_REPLAY_TRUTH",
    "replay": "AUDIT_REPLAY_TRUTH",
}

CATEGORY_LAYER_HINTS = {
    "candles": "CANDLE_MTF_TRUTH",
    "chart_intelligence": "CANDLE_MTF_TRUTH",
    "chart_events": "CANDLE_MTF_TRUTH",
    "market_prediction": "AI_PREDICTION_TRUTH",
    "prediction_risk": "AI_PREDICTION_TRUTH",
    "decision_intelligence": "DECISION_EXPLANATION_TRUTH",
    "decisions": "DECISION_EXPLANATION_TRUTH",
    "decision_summary": "DECISION_EXPLANATION_TRUTH",
    "trade_candidates": "STRATEGY_SIGNAL_TRUTH",
    "strike_selection": "OPTION_CHAIN_DATA_TRUTH",
    "risk_reward": "RISK_CAPITAL_TRUTH",
    "risk": "RISK_CAPITAL_TRUTH",
    "portfolio_risk": "RISK_CAPITAL_TRUTH",
    "capital_events": "RISK_CAPITAL_TRUTH",
    "broker_reconciliation": "BROKER_POSITION_TRUTH",
    "broker_truth": "BROKER_POSITION_TRUTH",
    "position_lifecycle": "EXECUTION_LIFECYCLE_TRUTH",
    "executions": "EXECUTION_LIFECYCLE_TRUTH",
    "trades": "EXECUTION_LIFECYCLE_TRUTH",
    "execution_quality": "EXECUTION_LIFECYCLE_TRUTH",
    "alerts": "ALERT_EVENT_TRUTH",
    "telegram_delivery": "ALERT_EVENT_TRUTH",
    "governance_audit": "AUDIT_REPLAY_TRUTH",
    "decision_snapshots": "AUDIT_REPLAY_TRUTH",
    "option_chain": "OPTION_CHAIN_DATA_TRUTH",
    "live_option_chain": "OPTION_CHAIN_DATA_TRUTH",
    "option_quotes": "OPTION_CHAIN_DATA_TRUTH",
    "unified_data_truth": "UNIFIED_TRUTH_ALREADY",
    "unified_truth_layers": "UNIFIED_TRUTH_ALREADY",
}

PRIVATE_DATA_PATTERNS: Sequence[Tuple[str, str, str, str]] = (
    ("DIRECT_LOG_CATEGORY", r"\.log\(\s*[\'\"]([A-Za-z0-9_\-]+)[\'\"]", "MEDIUM", "Direct log category write. If this data is consumed by dashboard/report/decision/alerts, it should carry truth_id and be published through Unified Truth."),
    ("DIRECT_CSV_JSON_IO", r"(read_csv|to_csv|read_json|to_json|open\(|Path\(|json\.dump|json\.load)", "MEDIUM", "Direct file/CSV/JSON IO can create a private data path if the same data is also used by decision/dashboard/report."),
    ("BROKER_QUOTE_FETCH", r"\.(quote|ltp|historical_data|positions|orders|trades)\s*\(", "HIGH", "Broker/Kite data fetch should publish normalized truth before being reused by multiple surfaces."),
    ("WEBSOCKET_SUBSCRIPTION", r"(KiteTicker|subscribe\(|set_mode\(|on_ticks|WebSocket)", "HIGH", "Live tick/WebSocket stream must be tied to a central market/option-chain truth snapshot."),
    ("LOCAL_SNAPSHOT_BUILD", r"(snapshot|option_rows|market_snapshot|decision_payload|risk_payload|capital_payload|broker_payload|pnl_payload)", "MEDIUM", "Local snapshot/payload construction may be valid, but needs Unified Truth publish/read contract when reused."),
    ("LOCAL_ID_OR_TIME", r"(datetime\.now\(|uuid4\(|timestamp\s*=|snapshot_id\s*=|decision_id\s*=)", "LOW", "Locally generated IDs/timestamps should be linked to truth_id for replayability."),
    ("PRIVATE_FALLBACK_HINT", r"(fallback|default=|or \{\}|or \[\]|except Exception|pass\s*(#.*)?$)", "LOW", "Fallbacks are sometimes safe, but silent fallback must never drive trade decisions or reports."),
)

TRUTH_AWARE_HINTS = ("truth_id", "UnifiedTruthHub", "unified_truth", "publish_decision_truth", "build_truth_rows")


@dataclass(frozen=True)
class UnifiedTruthPrivateDataFinding:
    timestamp: str
    audit_id: str
    module_path: str
    line_number: int
    finding_type: str
    severity: str
    suspected_layer: str
    code_excerpt: str
    reason: str
    recommendation: str
    read_only: bool = True
    action_taken: str = "NONE_READ_ONLY_AUDIT"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class UnifiedTruthAuditSummary:
    timestamp: str
    audit_id: str
    status: str
    scanned_files: int
    findings: int
    high_findings: int
    medium_findings: int
    low_findings: int
    top_modules: str
    top_layers: str
    action: str
    reason: str
    read_only: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class UnifiedTruthReadOnlyAuditEngine:
    """Static read-only audit for duplicate/private data ownership candidates.

    The engine intentionally reports candidates instead of enforcing anything.
    It is the first step before force-centralizing old module paths.
    """

    def __init__(self, settings: Any = None, project_root: Optional[Path | str] = None) -> None:
        self.settings = settings
        self.project_root = Path(project_root or self._get("unified_truth.audit.project_root", ".")).resolve()
        self.enabled = bool(self._get("unified_truth.audit.enabled", True))
        self.max_findings = int(self._get("unified_truth.audit.max_findings", 750))
        self.include_low = bool(self._get("unified_truth.audit.include_low", False))

    def run(self) -> Tuple[UnifiedTruthAuditSummary, List[UnifiedTruthPrivateDataFinding]]:
        ts = datetime.now().isoformat(timespec="seconds")
        audit_id = "UTA-" + ts.replace("-", "").replace(":", "").replace("T", "-")
        if not self.enabled:
            return UnifiedTruthAuditSummary(ts, audit_id, "DISABLED", 0, 0, 0, 0, 0, "", "", "NONE", "Audit disabled by config"), []
        source_root = self._source_root()
        files = sorted(p for p in source_root.rglob("*.py") if self._include_file(p))
        findings: List[UnifiedTruthPrivateDataFinding] = []
        for path in files:
            if len(findings) >= self.max_findings:
                break
            findings.extend(self._scan_file(path, ts, audit_id, source_root))
            if len(findings) >= self.max_findings:
                findings = findings[: self.max_findings]
                break
        if not self.include_low:
            findings = [f for f in findings if f.severity != "LOW"][: self.max_findings]
        high = sum(1 for f in findings if f.severity == "HIGH")
        medium = sum(1 for f in findings if f.severity == "MEDIUM")
        low = sum(1 for f in findings if f.severity == "LOW")
        top_modules = self._top([f.module_path for f in findings])
        top_layers = self._top([f.suspected_layer for f in findings])
        status = "NO_PRIVATE_DATA_CANDIDATES" if not findings else ("HIGH_ATTENTION" if high else "REVIEW_REQUIRED")
        reason = "Read-only audit identified private/duplicate data ownership candidates. No execution flow changed."
        summary = UnifiedTruthAuditSummary(ts, audit_id, status, len(files), len(findings), high, medium, low, top_modules, top_layers, "REVIEW_AND_REFINE_CENTRALIZATION_PLAN", reason)
        return summary, findings

    def publish(self, logs: Any) -> UnifiedTruthAuditSummary:
        summary, findings = self.run()
        try:
            logs.log("unified_private_data_audit_summary", summary.to_dict())
            # Per-finding LogRouter writes are intentionally disabled by default.
            # The LogRouter now mirrors every row into multiple Unified Truth layers,
            # so hundreds of audit findings can rewrite large ledgers and slow startup.
            # Use unified_truth.audit.log_each_finding=true only during offline audit.
            log_each = bool(self._get("unified_truth.audit.log_each_finding", False))
            if log_each:
                for finding in findings:
                    logs.log("unified_private_data_audit_findings", finding.to_dict())
        except Exception:
            # Read-only audit must never break trading/dashboard startup.
            pass
        return summary

    def _scan_file(self, path: Path, ts: str, audit_id: str, source_root: Path) -> List[UnifiedTruthPrivateDataFinding]:
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            return []
        rel = path.relative_to(source_root).as_posix()
        truth_aware = any(h in text for h in TRUTH_AWARE_HINTS)
        findings: List[UnifiedTruthPrivateDataFinding] = []
        lines = text.splitlines()
        for idx, line in enumerate(lines, start=1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            for finding_type, pattern, severity, reason in PRIVATE_DATA_PATTERNS:
                if severity == "LOW" and not self.include_low:
                    continue
                match = re.search(pattern, stripped)
                if not match:
                    continue
                # Do not flag central truth infrastructure as private-data source.
                if "optionedge_ai/unified_truth" in path.as_posix() and finding_type != "DIRECT_LOG_CATEGORY":
                    continue
                suspected_layer = self._suspected_layer(stripped, rel, match)
                if suspected_layer == "UNIFIED_TRUTH_ALREADY":
                    continue
                adjusted_severity = severity
                if truth_aware and severity == "MEDIUM":
                    adjusted_severity = "LOW"
                    if not self.include_low:
                        continue
                recommendation = self._recommendation(finding_type, suspected_layer)
                findings.append(UnifiedTruthPrivateDataFinding(
                    timestamp=ts,
                    audit_id=audit_id,
                    module_path=rel,
                    line_number=idx,
                    finding_type=finding_type,
                    severity=adjusted_severity,
                    suspected_layer=suspected_layer,
                    code_excerpt=stripped[:240],
                    reason=reason,
                    recommendation=recommendation,
                ))
        # AST pass for function names and assigned variables that likely create shared data.
        try:
            tree = ast.parse(text)
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef):
                    lname = node.name.lower()
                    layer = self._suspected_layer(lname, rel, None)
                    if layer and layer != "UNKNOWN" and any(k in lname for k in ("build", "create", "load", "fetch", "snapshot", "calculate", "resolve")):
                        if len(findings) < self.max_findings:
                            findings.append(UnifiedTruthPrivateDataFinding(
                                timestamp=ts,
                                audit_id=audit_id,
                                module_path=rel,
                                line_number=getattr(node, "lineno", 0),
                                finding_type="DOMAIN_DATA_FUNCTION",
                                severity="MEDIUM" if not truth_aware else "LOW",
                                suspected_layer=layer,
                                code_excerpt=f"def {node.name}(...)"[:240],
                                reason="Function name indicates a domain data producer/loader/calculator that may need to publish/read through Unified Truth when reused.",
                                recommendation=self._recommendation("DOMAIN_DATA_FUNCTION", layer),
                            ))
        except Exception:
            pass
        # Deduplicate exact same line/type.
        seen = set()
        unique: List[UnifiedTruthPrivateDataFinding] = []
        for f in findings:
            key = (f.module_path, f.line_number, f.finding_type, f.suspected_layer)
            if key not in seen:
                seen.add(key)
                unique.append(f)
        return unique

    def _suspected_layer(self, line: str, rel: str, match: Optional[re.Match[str]]) -> str:
        text = f"{rel} {line}".lower()
        if match and match.lastindex:
            category = str(match.group(1)).lower()
            if category in CATEGORY_LAYER_HINTS:
                return CATEGORY_LAYER_HINTS[category]
        for key, layer in sorted(MULTI_USE_KEYWORDS.items(), key=lambda kv: -len(kv[0])):
            if key in text:
                return layer
        return "UNKNOWN"

    @staticmethod
    def _recommendation(finding_type: str, layer: str) -> str:
        if finding_type == "DIRECT_LOG_CATEGORY":
            return f"Keep the domain calculation, but attach truth_id and publish/read through {layer} before dashboard/Excel/alert/audit consumption."
        if finding_type == "BROKER_QUOTE_FETCH":
            return "Route broker/Kite result into central market/option/broker truth snapshot first; downstream modules should consume the snapshot, not refetch privately."
        if finding_type == "WEBSOCKET_SUBSCRIPTION":
            return "Bind tokens/ticks to a central live snapshot store with freshness and data-quality status before reuse."
        if finding_type == "DIRECT_CSV_JSON_IO":
            return "Confirm whether this file is a source-of-truth store. If yes, register it in Unified Truth; if no, mark it as derived/report-only."
        return f"Classify this producer as source, derived, or report-only and link it to {layer} with truth_id."

    def _source_root(self) -> Path:
        root = self.project_root
        if (root / "optionedge_ai").exists():
            return root / "optionedge_ai"
        if root.name == "optionedge_ai":
            return root
        return Path(__file__).resolve().parents[1]

    @staticmethod
    def _include_file(path: Path) -> bool:
        p = path.as_posix()
        if "__pycache__" in p or "/.pytest_cache/" in p:
            return False
        if p.endswith("unified_truth_audit.py"):
            return False
        return True

    @staticmethod
    def _top(values: Iterable[str], limit: int = 8) -> str:
        counts: Dict[str, int] = {}
        for v in values:
            if not v:
                continue
            counts[v] = counts.get(v, 0) + 1
        return "; ".join(f"{k}:{v}" for k, v in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:limit])

    def _get(self, key: str, default: Any = None) -> Any:
        try:
            return self.settings.get(key, default)
        except Exception:
            return default
