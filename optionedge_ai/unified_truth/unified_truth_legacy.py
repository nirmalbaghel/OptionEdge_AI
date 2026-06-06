from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

from optionedge_ai.contracts.models import SCHEMA_VERSION

# v11.28.55: Legacy Fallback Removal / Disable Mode.
# Earlier unified-truth phases created audit, publish, read and hard enforcement
# contracts. This module is the final hardening layer for legacy/private paths:
# old fallback rows may still be shown to the user for operational visibility,
# but they are explicitly disabled for shared truth and cannot silently become
# the source of decision, dashboard, report, alert or audit truth.

LEGACY_FALLBACK_SOURCE_TOKENS = (
    "fallback",
    "private",
    "synthetic",
    "legacy",
    "best_effort",
    "derived_from_legacy",
)

CRITICAL_SHARED_LAYERS = (
    "INSTRUMENT_MASTER_TRUTH",
    "MARKET_SESSION_TRUTH",
    "CANDLE_MTF_TRUTH",
    "MARKET_DATA_TRUTH",
    "OPTION_CHAIN_DATA_TRUTH",
    "STRATEGY_SIGNAL_TRUTH",
    "AI_PREDICTION_TRUTH",
    "DECISION_EXPLANATION_TRUTH",
    "RISK_CAPITAL_TRUTH",
    "BROKER_POSITION_TRUTH",
    "EXECUTION_LIFECYCLE_TRUTH",
    "PNL_TRUTH",
    "ALERT_EVENT_TRUTH",
    "REPORT_EXCEL_TRUTH",
    "CONFIG_RUNTIME_TRUTH",
    "CONFIG_SNAPSHOT_TRUTH",
    "AUDIT_REPLAY_TRUTH",
    "COMMON_DATA_QUALITY_GATE",
)

LEGACY_AUDIT_ONLY_CATEGORIES = {
    "scanner_events",
    "indicator_signals",
    "decision_fusion",
    "risk_controls",
    "observability_events",
    "backtest_reports",
    "trade_legs",
    "data_truth_legs",
    "strike_selection",
}

@dataclass(frozen=True)
class LegacyFallbackRemovalStatus:
    schema_version: str
    timestamp: str
    mode: str
    status: str
    action: str
    reason: str
    disabled_rows: int
    central_required_layers: str
    no_silent_fallback_policy: str
    fake_dummy_data: bool = False
    dynamic_data_only: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class UnifiedTruthLegacyFallbackPolicy:
    """Marks/removes legacy fallback rows from shared truth usage.

    This class is intentionally deterministic and broker-free. It never changes
    market values. It only annotates provenance and produces status rows so that
    old/private/fallback data paths are disabled from decision-grade truth while
    still remaining visible for audit/debug dashboards where useful.
    """

    mode = "LEGACY_FALLBACK_REMOVAL_MODE"

    def is_legacy_fallback_row(self, row: Mapping[str, Any]) -> bool:
        haystack = " ".join(str(row.get(k, "")) for k in (
            "source", "data_source", "reason", "central_read_status", "central_read_reason",
            "truth_source_category", "log_category", "stage", "message",
        )).lower()
        return any(token in haystack for token in LEGACY_FALLBACK_SOURCE_TOKENS)

    def annotate_visible_only(
        self,
        rows: Sequence[Mapping[str, Any]],
        *,
        layer: str,
        source_category: str,
        truth_id: str = "NO_TRUTH_ID",
        reason: str = "Legacy/private fallback row is visible for audit only and disabled for shared truth.",
    ) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for raw in rows or []:
            row = dict(raw)
            row.setdefault("schema_version", SCHEMA_VERSION)
            row.setdefault("timestamp", datetime.now().isoformat(timespec="seconds"))
            row.setdefault("truth_id", truth_id or row.get("truth_id") or "NO_TRUTH_ID")
            row.setdefault("truth_layer", layer)
            row.setdefault("truth_source_category", source_category)
            row["legacy_fallback_mode"] = self.mode
            row["legacy_fallback_status"] = "DISABLED_VISIBLE_ONLY"
            row["central_read_mode"] = "CENTRAL_READ_MODE"
            row["central_read_status"] = "LEGACY_FALLBACK_VISIBLE_ONLY"
            row["legacy_fallback_action"] = "DO_NOT_USE_FOR_DECISION_OR_REPORT_TRUTH"
            row["legacy_fallback_reason"] = reason
            row["central_truth_required"] = True
            row["execution_eligible"] = False
            row["report_truth_eligible"] = False
            row["dashboard_truth_eligible"] = False
            row["audit_visible_only"] = True
            row["no_silent_fallback_policy"] = "Legacy/private fallback rows are not allowed to silently replace central truth. Publish centrally or show missing/partial status."
            row["fake_dummy_data"] = False
            row["dynamic_data_only"] = True
            out.append(row)
        return out

    def disable_if_legacy(
        self,
        rows: Sequence[Mapping[str, Any]],
        *,
        layer: str,
        source_category: str,
        truth_id: str = "NO_TRUTH_ID",
    ) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for raw in rows or []:
            if self.is_legacy_fallback_row(raw):
                out.extend(self.annotate_visible_only([raw], layer=layer, source_category=source_category, truth_id=truth_id))
            else:
                out.append(dict(raw))
        return out

    def filter_decision_eligible(self, rows: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
        """Return rows that are not marked as legacy/private fallback.

        This is a helper for future decision consumers. In v11.28.55 we keep the
        trading flow stable and expose the policy without forcing unrelated UI
        tables to drop rows. Hard enforcement already blocks critical missing
        central truth before order routing.
        """
        eligible: List[Dict[str, Any]] = []
        for raw in rows or []:
            if str(raw.get("legacy_fallback_status", "")).upper() == "DISABLED_VISIBLE_ONLY":
                continue
            if str(raw.get("central_read_status", "")).upper() == "LEGACY_FALLBACK_VISIBLE_ONLY":
                continue
            if self.is_legacy_fallback_row(raw):
                continue
            eligible.append(dict(raw))
        return eligible

    def build_status_rows(self, data: Mapping[str, Sequence[Mapping[str, Any]]]) -> Dict[str, List[Dict[str, Any]]]:
        ts = datetime.now().isoformat(timespec="seconds")
        findings: List[Dict[str, Any]] = []
        disabled_count = 0
        for category, rows in (data or {}).items():
            if category.startswith("unified_"):
                continue
            category_lower = str(category).lower()
            category_suspect = category in LEGACY_AUDIT_ONLY_CATEGORIES or any(tok in category_lower for tok in LEGACY_FALLBACK_SOURCE_TOKENS)
            for row in rows or []:
                if category_suspect or self.is_legacy_fallback_row(row):
                    disabled_count += 1
                    findings.append({
                        "schema_version": SCHEMA_VERSION,
                        "timestamp": ts,
                        "category": category,
                        "truth_id": str(row.get("truth_id") or "NO_TRUTH_ID"),
                        "truth_layer": str(row.get("truth_layer") or row.get("layer") or "UNKNOWN_TRUTH_LAYER"),
                        "instrument": str(row.get("instrument") or row.get("symbol") or ""),
                        "status": "LEGACY_FALLBACK_DISABLED_VISIBLE_ONLY",
                        "action": "PUBLISH_TO_UNIFIED_TRUTH_OR_KEEP_AUDIT_ONLY",
                        "reason": "This row/category is a legacy/private/fallback candidate. It must not silently drive decision, dashboard truth, Excel truth or alert truth.",
                        "source": str(row.get("source") or row.get("data_source") or category),
                        "no_silent_fallback_policy": True,
                        "fake_dummy_data": False,
                        "dynamic_data_only": True,
                    })
        status = LegacyFallbackRemovalStatus(
            schema_version=SCHEMA_VERSION,
            timestamp=ts,
            mode=self.mode,
            status="LEGACY_FALLBACK_DISABLED" if disabled_count else "NO_LEGACY_FALLBACK_CANDIDATES_FOUND",
            action="CENTRAL_TRUTH_REQUIRED",
            reason="Old private/fallback paths are disabled from shared truth usage. Visible rows are audit-only until their producers publish to Unified Truth Hub.",
            disabled_rows=disabled_count,
            central_required_layers=", ".join(CRITICAL_SHARED_LAYERS),
            no_silent_fallback_policy="If data is reused by decision, dashboard, Excel/report, alerts or audit, it must be read from central truth or shown as missing/partial. No private fallback can approve execution.",
        ).to_dict()
        return {
            "unified_legacy_fallback_removal_status": [status],
            "unified_legacy_fallback_disabled_rows": findings[:2000],
        }
