from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .trade_signature_builder import OPEN_POSITION_STATUSES, TradeSignatureBuilder, TradeSignatureDetails


@dataclass
class ActivePositionRecord:
    trade_id: str
    decision_id: str
    instrument: str
    strategy: str
    mode: str
    status: str
    open_quantity: int
    direction: str
    strategy_family: str
    trade_signature: str
    exposure_signature: str
    entry_time: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)


class ActivePositionIndex:
    """In-memory view of currently active PAPER/LIVE positions.

    The index deliberately ignores CLOSED/REJECTED/NO_EXECUTION rows. Duplicate
    blocking should only happen for actual open exposure.
    """

    def __init__(self, positions: Iterable[Any] | None = None):
        self.builder = TradeSignatureBuilder()
        self.records: List[ActivePositionRecord] = []
        for p in positions or []:
            rec = self._from_position(p)
            if rec:
                self.records.append(rec)

    @classmethod
    def from_json_path(cls, path: str | Path) -> "ActivePositionIndex":
        p = Path(path)
        if not p.exists():
            return cls([])
        try:
            raw = json.loads(p.read_text(encoding="utf-8") or "[]")
        except Exception:
            raw = []
        return cls(raw)

    def exact_match(self, signature: str) -> Optional[ActivePositionRecord]:
        return next((r for r in self.records if r.trade_signature == signature), None)

    def same_strategy_instrument(self, details: TradeSignatureDetails) -> Optional[ActivePositionRecord]:
        return next((r for r in self.records if r.instrument == details.instrument and r.strategy == details.strategy and r.mode == details.mode), None)

    def same_direction_instrument(self, details: TradeSignatureDetails) -> Optional[ActivePositionRecord]:
        if details.direction in {"NEUTRAL", "RANGE", "UNKNOWN"}:
            return None
        return next((r for r in self.records if r.instrument == details.instrument and r.mode == details.mode and r.direction == details.direction), None)

    def opposite_direction_instrument(self, details: TradeSignatureDetails) -> Optional[ActivePositionRecord]:
        opposite = {"BULLISH": "BEARISH", "BEARISH": "BULLISH"}.get(details.direction)
        if not opposite:
            return None
        return next((r for r in self.records if r.instrument == details.instrument and r.mode == details.mode and r.direction == opposite), None)

    def count_instrument(self, instrument: str, mode: str | None = None) -> int:
        inst = str(instrument or "").upper()
        mode_s = str(mode or "").upper()
        return sum(1 for r in self.records if r.instrument == inst and (not mode_s or r.mode == mode_s))

    def count_total(self, mode: str | None = None) -> int:
        mode_s = str(mode or "").upper()
        return sum(1 for r in self.records if not mode_s or r.mode == mode_s)

    def _from_position(self, p: Any) -> Optional[ActivePositionRecord]:
        getter = p.get if isinstance(p, dict) else lambda k, d=None: getattr(p, k, d)
        status = str(getter("status", "")).upper()
        open_qty = self._int(getter("open_quantity", getter("remaining_qty", getter("quantity", 0))))
        if status not in OPEN_POSITION_STATUSES or open_qty <= 0:
            return None
        details = self.builder.build_from_position(p)
        meta = getter("metadata", {}) or {}
        if isinstance(meta, str):
            try:
                meta = json.loads(meta)
            except Exception:
                meta = {}
        return ActivePositionRecord(
            trade_id=str(getter("trade_id", "NO_TRADE")),
            decision_id=str(getter("decision_id", "NO_DECISION")),
            instrument=str(getter("instrument", details.instrument)).upper(),
            strategy=str(getter("strategy", details.strategy)).lower(),
            mode=str(getter("mode", details.mode)).upper(),
            status=status,
            open_quantity=open_qty,
            direction=str(getter("direction", meta.get("direction", details.direction))).upper(),
            strategy_family=str(getter("strategy_family", meta.get("strategy_family", details.strategy_family))).upper(),
            trade_signature=str(getter("trade_signature", meta.get("trade_signature", details.trade_signature))),
            exposure_signature=str(getter("exposure_signature", meta.get("exposure_signature", details.exposure_signature))),
            entry_time=str(getter("entry_time", "")),
            metadata=meta if isinstance(meta, dict) else {},
        )

    def _int(self, value: Any) -> int:
        try:
            if value in (None, ""):
                return 0
            return int(float(value))
        except Exception:
            return 0
