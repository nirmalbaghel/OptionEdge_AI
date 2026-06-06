from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List

from .models import first, instrument_of, pnl_of, strategy_of


class PostSessionLearningReview:
    """Creates learning suggestions with paper validation + human approval flow."""

    def __init__(self, config: Dict[str, Any] | None = None):
        cfg = config or {}
        self.require_human_approval = bool(cfg.get("require_human_approval", True))
        self.min_evidence = int(cfg.get("min_evidence", 3))
        self.proposal_store = Path(cfg.get("proposal_store_path", "data/state/learning_proposals.json"))

    def evaluate(self, decisions: Iterable[Dict[str, Any]], trades: Iterable[Dict[str, Any]], missed: Iterable[Dict[str, Any]], symbol: str = "ALL") -> Dict[str, Any]:
        suggestions: List[Dict[str, Any]] = []
        rejected = [d for d in decisions if self._match_symbol(d, symbol) and str(first(d.get('status'), d.get('final_action'), default='')).upper() in {'REJECTED','NO_TRADE','WAIT'}]
        missed_rows = [m for m in missed if self._match_symbol(m, symbol)]
        if len(missed_rows) >= self.min_evidence:
            suggestions.append(self._suggest("Rejection threshold may be too strict", "Paper-validate a lower threshold only when trend confidence > 80 and data quality is PASS.", "PAPER_VALIDATE", len(missed_rows), {"config_key": "trade_quality_threshold", "change_type": "conditional_relaxation"}))
        lunch = [d for d in rejected if "LUNCH" in str(d).upper()]
        if len(lunch) >= self.min_evidence:
            suggestions.append(self._suggest("Lunch filter may be over-blocking trend continuation", "Keep lunch protection, but test trend-day exception in PAPER only.", "PAPER_VALIDATE", len(lunch), {"config_key": "lunch_chop_penalty", "change_type": "trend_day_exception"}))
        suggestions.extend(self._losing_strategy_notes(trades, symbol))
        if not suggestions:
            suggestions.append(self._suggest("No config change recommended", "Current evidence is insufficient for safe parameter change.", "NO_CHANGE", 0, {}))
        return {"symbol": symbol, "require_human_approval": self.require_human_approval, "suggestions": suggestions, "proposals": self.recent_proposals(symbol)}

    def create_config_proposal(self, suggestion: Dict[str, Any], symbol: str = "ALL") -> Dict[str, Any]:
        proposal_id = f"LRN-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}"
        proposal = {
            "proposal_id": proposal_id,
            "symbol": symbol.upper(),
            "suggestion": suggestion.get("suggestion"),
            "proposal": suggestion.get("proposal"),
            "validation_mode": suggestion.get("validation_mode", "PAPER_VALIDATE"),
            "evidence_count": suggestion.get("evidence_count", 0),
            "approval_status": "PENDING_HUMAN_APPROVAL" if self.require_human_approval else "PAPER_VALIDATION_REQUIRED",
            "live_auto_apply": False,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "proposed_config_patch": suggestion.get("proposed_config_patch", {}),
        }
        rows = self._load(); rows.append(proposal); self._save(rows)
        return proposal

    def approve(self, proposal_id: str, approved: bool, reviewer: str = "dashboard") -> Dict[str, Any]:
        rows = self._load(); found = None
        for r in rows:
            if r.get("proposal_id") == proposal_id:
                r["approval_status"] = "APPROVED_FOR_PAPER_VALIDATION" if approved else "REJECTED_BY_USER"
                r["reviewed_by"] = reviewer
                r["reviewed_at"] = datetime.now().isoformat(timespec="seconds")
                found = r
                break
        self._save(rows)
        return found or {"status": "NOT_FOUND", "proposal_id": proposal_id}

    def recent_proposals(self, symbol: str = "ALL", limit: int = 50) -> List[Dict[str, Any]]:
        rows = self._load()
        if symbol.upper() != "ALL":
            rows = [r for r in rows if r.get("symbol") in {symbol.upper(), "ALL"}]
        return rows[-limit:]

    def _match_symbol(self, row: Dict[str, Any], symbol: str) -> bool:
        if not symbol or symbol.upper() == 'ALL':
            return True
        inst = instrument_of(row)
        return not inst or inst == symbol.upper()

    def _suggest(self, title: str, proposal: str, mode: str, evidence_count: int, patch: Dict[str, Any]) -> Dict[str, Any]:
        return {"suggestion": title, "proposal": proposal, "validation_mode": mode, "evidence_count": evidence_count, "live_auto_apply": False, "approval_required": self.require_human_approval, "approval_flow": "System suggestion → Paper validation → User approval → Config proposal → Apply after approval", "proposed_config_patch": patch}

    def _losing_strategy_notes(self, trades: Iterable[Dict[str, Any]], symbol: str) -> List[Dict[str, Any]]:
        by = {}
        for t in trades:
            if not self._match_symbol(t, symbol):
                continue
            by.setdefault(strategy_of(t), []).append(pnl_of(t))
        out = []
        for s, pnls in by.items():
            if len(pnls) >= self.min_evidence and sum(pnls) < 0:
                out.append(self._suggest(f"Review strategy: {s}", "Disable for LIVE until edge score and paper validation recover.", "PAPER_VALIDATE", len(pnls), {"strategy": s, "live_enabled": False}))
        return out

    def _load(self) -> List[Dict[str, Any]]:
        if not self.proposal_store.exists():
            return []
        try:
            data = json.loads(self.proposal_store.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _save(self, rows: List[Dict[str, Any]]) -> None:
        self.proposal_store.parent.mkdir(parents=True, exist_ok=True)
        self.proposal_store.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
