from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class SafetyContractValidationResult:
    status: str
    broker_order_safety_status: str
    telegram_safety_status: str
    historical_fetch_safety_status: str
    dashboard_recompute_safety_status: str
    scanned_files: int = 0
    findings: list[dict[str, Any]] = field(default_factory=list)
    explanation: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ZoneOIFlowSafetyContractValidator:
    """Static + payload safety contract checker for Zone/OI/Flow acceptance.

    This validator deliberately does not call broker, Telegram, order or historical APIs.
    """

    DANGEROUS_PATTERNS = {
        "broker_order": ("place_order(", "kite.place_order", "send_order(", "execute_live_order"),
        "telegram": ("send_telegram", "TelegramBot", "telegram.send", "send_message("),
        "historical_fetch": ("historical_data(", "fetch_historical", "download_historical"),
        "dashboard_recompute": ("recompute_live_decision", "run_live_decision_from_dashboard"),
    }

    def validate(self, *, payload: dict[str, Any] | None = None, paths: list[str | Path] | None = None) -> SafetyContractValidationResult:
        findings: list[dict[str, Any]] = []
        scanned = 0
        for p in paths or []:
            path = Path(p)
            if path.is_dir():
                files = [x for x in path.rglob("*.py") if "__pycache__" not in str(x)]
            elif path.exists():
                files = [path]
            else:
                files = []
            for file in files:
                scanned += 1
                if file.name == "zone_oi_flow_safety_contract_validator.py":
                    # Avoid self-matching the static pattern inventory used by this validator.
                    continue
                text = file.read_text(encoding="utf-8", errors="ignore")
                for category, patterns in self.DANGEROUS_PATTERNS.items():
                    for pattern in patterns:
                        if pattern in text:
                            findings.append({"file": str(file), "category": category, "pattern": pattern})
        contract = (payload or {}).get("safety_contract", {}) if payload else {}
        payload_flags = []
        for key in ("broker_kite_call", "telegram_api_call", "order_api_call", "historical_fetch", "decision_recompute_from_dashboard", "fake_data_generation"):
            if contract.get(key) is True:
                payload_flags.append({"category": "payload", "pattern": key})
        findings.extend(payload_flags)
        broker = "PASS" if not any(f.get("category") == "broker_order" or f.get("pattern") in {"broker_kite_call", "order_api_call"} for f in findings) else "FAIL"
        telegram = "PASS" if not any(f.get("category") == "telegram" or f.get("pattern") == "telegram_api_call" for f in findings) else "FAIL"
        historical = "PASS" if not any(f.get("category") == "historical_fetch" or f.get("pattern") == "historical_fetch" for f in findings) else "FAIL"
        recompute = "PASS" if not any(f.get("category") == "dashboard_recompute" or f.get("pattern") == "decision_recompute_from_dashboard" for f in findings) else "FAIL"
        status = "PASS" if broker == telegram == historical == recompute == "PASS" else "FAIL"
        return SafetyContractValidationResult(
            status=status,
            broker_order_safety_status=broker,
            telegram_safety_status=telegram,
            historical_fetch_safety_status=historical,
            dashboard_recompute_safety_status=recompute,
            scanned_files=scanned,
            findings=findings,
            explanation=["No unsafe broker/order/Telegram/historical/dashboard recompute flow found"] if status == "PASS" else ["Unsafe references or payload flags found"],
        )
