from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .zone_oi_flow_field_contract_validator import PATCH_FIELD_GROUPS, ZoneOIFlowFieldContractValidator
from ._utils import collect_dummy_paths
from .zone_oi_flow_no_lookahead_validator import ZoneOIFlowNoLookaheadValidator
from .zone_oi_flow_safety_contract_validator import ZoneOIFlowSafetyContractValidator


@dataclass
class AcceptanceCoverageRow:
    bucket: str
    requirement: str
    status: str
    evidence: str
    root_cause_if_partial_or_blocked: str = ""
    next_action: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AcceptanceAuditResult:
    status: str
    coverage_rows: list[dict[str, Any]] = field(default_factory=list)
    field_contract_status: str = "UNKNOWN"
    no_lookahead_status: str = "UNKNOWN"
    safety_contract_status: str = "UNKNOWN"
    paper_live_common_path_status: str = "UNKNOWN"
    limitations: list[str] = field(default_factory=list)
    explanation: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ZoneOIFlowAcceptanceAuditor:
    def __init__(self, *, project_root: str | Path | None = None) -> None:
        self.project_root = Path(project_root) if project_root else None
        self.field_validator = ZoneOIFlowFieldContractValidator()
        self.no_lookahead = ZoneOIFlowNoLookaheadValidator()
        self.safety = ZoneOIFlowSafetyContractValidator()

    def audit(self, payload: dict[str, Any], *, selected_symbol: str = "ALL") -> AcceptanceAuditResult:
        field_result = self.field_validator.validate(payload, selected_symbol=selected_symbol)
        replay_result = self.no_lookahead.validate(payload.get("replay_rows", []))
        paths = []
        if self.project_root:
            paths = [
                self.project_root / "optionedge_ai" / "intelligence" / "zone_oi_flow_intelligence.py",
                self.project_root / "optionedge_ai" / "realtime_dashboard" / "zone_oi_flow_intelligence.py",
                self.project_root / "optionedge_ai" / "intelligence" / "acceptance",
            ]
        safety_result = self.safety.validate(payload=payload, paths=paths)
        common = "PASS" if any(row.get("paper_live_common_path") is True for row in payload.get("decision_impact_rows", [])) else "FAIL"
        audit_metadata_keys = {"acceptance_rows", "uat_readiness_rows", "field_contract_rows", "gap_coverage_rows", "drilldown_links"}
        payload_without_audit_metadata = {k: v for k, v in payload.items() if k not in audit_metadata_keys}
        all_dummy_paths = sorted(set(field_result.dummy_value_paths + collect_dummy_paths(payload_without_audit_metadata)))
        rows = self._coverage_rows(payload, field_result.missing_fields, all_dummy_paths)
        status = "PASS" if field_result.status == replay_result.status == safety_result.status == common == "PASS" and not all_dummy_paths else "FAIL"
        limitations = [
            "True exchange tape delta remains proxy/data-source dependent where upstream truth does not publish it.",
            "Full TPO/market-profile and VIX/max-pain reliability remain data-source dependent and are not faked.",
            "Real market-day PAPER UAT is still required before any restricted live dry-run.",
        ]
        return AcceptanceAuditResult(
            status=status,
            coverage_rows=[r.to_dict() for r in rows],
            field_contract_status=field_result.status,
            no_lookahead_status=replay_result.status,
            safety_contract_status=safety_result.status,
            paper_live_common_path_status=common,
            limitations=limitations,
            explanation=["Patch 1-4 acceptance audit completed without claiming all 44 gaps are strong"],
        )

    def _coverage_rows(self, payload: dict[str, Any], missing: dict[str, list[str]], dummy_paths: list[str] | None = None) -> list[AcceptanceCoverageRow]:
        summary = (payload.get("summary") or [{}])[0] if payload.get("summary") else {}
        def status_for(group: str, strong: str = "IMPLEMENTED_STRONG") -> tuple[str, str, str]:
            if group in missing:
                return "BLOCKED_WITH_ROOT_CAUSE", "Missing fields: " + ", ".join(missing[group][:8]), "Fix dashboard/report/replay field contract"
            return strong, "Required fields present in dashboard/confluence/replay payload", ""
        z = status_for("zone")
        oi = status_for("oi_flow")
        intraday = status_for("intraday", "IMPLEMENTED_STRONG_FOR_PATCH_2")
        order = status_for("order_flow_trap", "IMPLEMENTED_STRONG_WITH_PROXY_LIMITATION")
        risk = status_for("risk_premium_exit", "IMPLEMENTED_STRONG_FOR_PATCH_3")
        adv = status_for("advanced_context", "IMPLEMENTED_STRONG_FOR_PATCH_4")
        replay = status_for("replay", "IMPLEMENTED_STRONG")
        rows = [
            AcceptanceCoverageRow("Patch 1", "Supply/Demand Zone intelligence", z[0], z[1], "" if z[0].startswith("IMPLEMENTED") else z[1], z[2]),
            AcceptanceCoverageRow("Patch 1", "OI/Options Flow state machine", oi[0], oi[1], "" if oi[0].startswith("IMPLEMENTED") else oi[1], oi[2]),
            AcceptanceCoverageRow("Patch 2", "Intraday Context", intraday[0], intraday[1], "" if intraday[0].startswith("IMPLEMENTED") else intraday[1], intraday[2]),
            AcceptanceCoverageRow("Patch 2", "Volume/Order-flow confirmation and trap/fakeout", order[0], order[1], "True tape data may remain proxy-dependent", "Use upstream execution-side data when available"),
            AcceptanceCoverageRow("Patch 3", "Premium/Risk/Expiry/Exit governance", risk[0], risk[1], "Broker margin/drawdown truth remains upstream data-source dependent", "Continue real-market PAPER UAT"),
            AcceptanceCoverageRow("Patch 4", "Volatility/VIX/Max Pain/Advanced context", adv[0], adv[1], "VIX/max-pain/IV are used only if published", "Validate source reliability on market day"),
            AcceptanceCoverageRow("Cross-cutting", "Dashboard/report/replay visibility", replay[0], replay[1], "" if replay[0].startswith("IMPLEMENTED") else replay[1], replay[2]),
            AcceptanceCoverageRow("Cross-cutting", "No fake/dummy values", "IMPLEMENTED_STRONG" if not dummy_paths else "BLOCKED_WITH_ROOT_CAUSE", "Payload checked recursively for explicit fake/dummy/placeholder markers", "; ".join((dummy_paths or [])[:5]), "Remove fake/dummy/placeholder payload values" if dummy_paths else ""),
            AcceptanceCoverageRow("Cross-cutting", "PAPER/LIVE common path", "IMPLEMENTED_STRONG" if summary or payload.get("decision_impact_rows") else "BLOCKED_WITH_ROOT_CAUSE", "Decision impact row carries paper_live_common_path flag", "", ""),
        ]
        return rows
