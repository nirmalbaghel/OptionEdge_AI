from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .zone_oi_flow_field_contract_validator import ZoneOIFlowFieldContractValidator
from .zone_oi_flow_no_lookahead_validator import ZoneOIFlowNoLookaheadValidator
from .zone_oi_flow_safety_contract_validator import ZoneOIFlowSafetyContractValidator


@dataclass
class UATReadinessResult:
    uat_ready_status: str
    required_data_inputs: list[str]
    missing_data_inputs: list[str]
    stale_data_inputs: list[str]
    symbol_filter_status: str
    paper_live_common_path_status: str
    dashboard_recompute_safety_status: str
    broker_order_safety_status: str
    telegram_safety_status: str
    historical_fetch_safety_status: str
    readiness_blockers: list[str] = field(default_factory=list)
    next_market_day_checklist: list[str] = field(default_factory=list)
    optional_context_warnings: list[str] = field(default_factory=list)
    performance_runtime_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ZoneOIFlowUATReadinessEngine:
    REQUIRED_INPUTS = ["candles", "option_rows", "zone_oi_flow_payload", "replay_rows", "data_truth_status"]

    def __init__(self, *, max_missing_optional_contexts: int = 4, performance_max_runtime_ms: float = 75.0) -> None:
        self.max_missing_optional_contexts = int(max_missing_optional_contexts)
        self.performance_max_runtime_ms = float(performance_max_runtime_ms)
        self.field_validator = ZoneOIFlowFieldContractValidator()
        self.no_lookahead = ZoneOIFlowNoLookaheadValidator()
        self.safety = ZoneOIFlowSafetyContractValidator()

    def evaluate(self, payload: dict[str, Any], *, selected_symbol: str = "ALL", runtime_ms: float = 0.0, safety_paths: list[str] | None = None) -> UATReadinessResult:
        missing: list[str] = []
        stale: list[str] = []
        if not payload.get("summary"):
            missing.append("zone_oi_flow_payload")
        if not payload.get("replay_rows"):
            missing.append("replay_rows")
        # Candle availability is represented by replay rows and data_truth_status. Zone rows can be empty on a valid
        # session when price is between zones, so do not treat empty zone_rows as missing candles.
        if not payload.get("oi_flow_rows"):
            missing.append("option_rows")
        data_truth = payload.get("data_truth_status", []) or []
        if not data_truth:
            missing.append("data_truth_status")
        else:
            for row in data_truth:
                if row.get("missing_candles") is True:
                    missing.append("candles")
                if row.get("missing_option_rows") is True:
                    missing.append("option_rows")
                if str(row.get("status", "")).upper() in {"STALE", "DATA_UNSAFE", "UNSAFE"}:
                    stale.append(str(row.get("source", "data_truth")))
        field_result = self.field_validator.validate(payload, selected_symbol=selected_symbol)
        replay_result = self.no_lookahead.validate(payload.get("replay_rows", []))
        safety_result = self.safety.validate(payload=payload, paths=safety_paths or [])
        common_path = "PASS" if any(row.get("paper_live_common_path") is True for row in payload.get("decision_impact_rows", [])) else "FAIL"
        optional_warnings = self._optional_context_warnings(payload)
        blockers: list[str] = []
        if missing:
            blockers.append("Missing required data inputs: " + ", ".join(sorted(set(missing))))
        if stale:
            blockers.append("Stale/unsafe data inputs: " + ", ".join(sorted(set(stale))))
        if field_result.status != "PASS":
            blockers.append("Patch 1-4 field contract failed")
        if replay_result.status != "PASS":
            blockers.append("Replay no-lookahead validation failed")
        if safety_result.status != "PASS":
            blockers.append("Safety contract failed")
        if common_path != "PASS":
            blockers.append("PAPER/LIVE common decision path proof missing")
        if runtime_ms and runtime_ms > self.performance_max_runtime_ms:
            blockers.append(f"Acceptance runtime {runtime_ms:.2f}ms exceeded {self.performance_max_runtime_ms:.2f}ms")
        status = "READY" if not blockers else "BLOCKED"
        return UATReadinessResult(
            uat_ready_status=status,
            required_data_inputs=list(self.REQUIRED_INPUTS),
            missing_data_inputs=sorted(set(missing)),
            stale_data_inputs=sorted(set(stale)),
            symbol_filter_status=field_result.selected_symbol_filter_status,
            paper_live_common_path_status=common_path,
            dashboard_recompute_safety_status=safety_result.dashboard_recompute_safety_status,
            broker_order_safety_status=safety_result.broker_order_safety_status,
            telegram_safety_status=safety_result.telegram_safety_status,
            historical_fetch_safety_status=safety_result.historical_fetch_safety_status,
            readiness_blockers=blockers,
            optional_context_warnings=optional_warnings,
            performance_runtime_ms=round(float(runtime_ms or 0.0), 3),
            next_market_day_checklist=[
                "Start in PAPER mode only and confirm NIFTY/BANKNIFTY instrument readiness.",
                "Verify candles, option-chain snapshots, OI flow, IV/Greeks, VIX/max-pain if published, and data freshness before first scan.",
                "Confirm dashboard Zone/OI/Flow page, Decision Truth, Open Trade Monitoring, Excel export and Replay show the same truth fields.",
                "Confirm no LIVE order placement and no Telegram test spam during UAT.",
                "Record all blocked/unsafe states with exact root-cause reason before considering restricted live dry-run.",
            ],
        )

    def _optional_context_warnings(self, payload: dict[str, Any]) -> list[str]:
        warnings: list[str] = []
        summary = (payload.get("summary") or [{}])[0] if payload.get("summary") else {}
        for key in ("max_pain_status", "india_vix_status", "iv_compression_status"):
            value = str(summary.get(key, "")).upper()
            if value in {"", "UNKNOWN", "UNPUBLISHED", "INSUFFICIENT_DATA", "INSUFFICIENT"}:
                warnings.append(f"Optional context {key} is {value or 'MISSING'}; not faked and not a hard UAT blocker by itself")
        return warnings
