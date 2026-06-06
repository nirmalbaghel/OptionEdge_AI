from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from optionedge_ai.contracts.models import SCHEMA_VERSION
from .capital_config import CapitalConfig
from .capital_decision import CapitalDecision
from .wallet_snapshot import WalletSnapshot


class CapitalAuditLogger:
    def __init__(self, config: CapitalConfig):
        self.config = config
        self.base = Path(config.capital_events_path)
        self.base.mkdir(parents=True, exist_ok=True)

    def log(self, decision: CapitalDecision, plan: Any, wallet: WalletSnapshot) -> Dict[str, Any]:
        record = {
            "schema_version": SCHEMA_VERSION,
            "event_type": "CAPITAL_APPROVED" if decision.approved else "CAPITAL_REJECTED",
            "timestamp": datetime.now().isoformat(),
            "decision_id": getattr(plan, "decision_id", "NO_DECISION"),
            "trade_id": "NO_TRADE",
            "snapshot_id": f"SNAP-{getattr(plan, 'decision_id', 'NO_DECISION')}",
            **decision.to_dict(),
            "wallet": wallet.to_dict(),
        }
        day = datetime.now().strftime("%Y-%m-%d")
        path = self.base / f"capital_events_{day}.jsonl"
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, default=str, ensure_ascii=False) + "\n")
        self._log_small_capital_intelligence(record, decision)
        return record

    def _log_small_capital_intelligence(self, record: Dict[str, Any], decision: CapitalDecision) -> None:
        diagnostics = getattr(decision, "diagnostics", {}) or {}
        small = diagnostics.get("small_capital") if isinstance(diagnostics, dict) else None
        if not isinstance(small, dict):
            return
        day = datetime.now().strftime("%Y-%m-%d")
        folder = self.base.parent / "small_capital_intelligence"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"small_capital_intelligence_{day}.csv"
        diag = small.get("diagnostics") or {}
        row = {
            "timestamp": record.get("timestamp"),
            "decision_id": record.get("decision_id"),
            "instrument": decision.instrument,
            "symbol": decision.symbol,
            "mode": decision.mode,
            "status": small.get("status"),
            "strategy": small.get("strategy"),
            "capital_efficiency_score": small.get("capital_efficiency_score"),
            "opportunity_band": small.get("opportunity_band"),
            "action": small.get("action"),
            "capital_required": small.get("capital_required"),
            "available_capital": small.get("available_capital"),
            "max_risk_allowed": small.get("max_risk_allowed"),
            "suggested_lots": small.get("suggested_lots"),
            "suggested_quantity": small.get("suggested_quantity"),
            "same_day_status": small.get("same_day_status"),
            "premium_pricing_status": small.get("premium_pricing_status"),
            "exposure_status": small.get("exposure_status"),
            "paper_shadow_track": small.get("paper_shadow_track"),
            "reason": small.get("reason"),
            "growth_phase": (diag.get("growth_ladder") or {}).get("phase") if isinstance(diag, dict) else "",
            "risk_throttle": (diag.get("growth_ladder") or {}).get("risk_throttle") if isinstance(diag, dict) else "",
            "expected_move_to_decay": (diag.get("same_day_guard") or {}).get("expected_move_to_decay") if isinstance(diag, dict) else "",
            "premium_overpricing_score": (diag.get("premium_overpricing") or {}).get("premium_overpricing_score") if isinstance(diag, dict) else "",
            "open_exposure_after_trade": (diag.get("exposure_limits") or {}).get("open_exposure_after_trade") if isinstance(diag, dict) else "",
            "capital_blocked_after_trade": (diag.get("exposure_limits") or {}).get("capital_blocked_after_trade") if isinstance(diag, dict) else "",
        }
        exists = path.exists()
        with path.open("a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(row.keys()))
            if not exists:
                writer.writeheader()
            writer.writerow(row)
