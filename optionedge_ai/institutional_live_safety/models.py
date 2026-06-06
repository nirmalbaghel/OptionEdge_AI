from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional


class GateStatus(str, Enum):
    PASS = "PASS"
    WARN = "WARN"
    BLOCK = "BLOCK"
    UNKNOWN = "UNKNOWN"


class Severity(str, Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, "", "None", "null", "nan"):
            return default
        return float(value)
    except Exception:
        return default


def safe_int(value: Any, default: int = 0) -> int:
    try:
        if value in (None, "", "None", "null"):
            return default
        return int(float(value))
    except Exception:
        return default


def pct(numerator: float, denominator: float) -> float:
    return round((numerator / denominator) * 100.0, 2) if denominator else 0.0


def first(*values: Any, default: Any = None) -> Any:
    for value in values:
        if value not in (None, "", "None", "null"):
            return value
    return default


def instrument_of(row: Dict[str, Any]) -> str:
    if not isinstance(row, dict):
        return ""
    for key in ("instrument", "symbol", "underlying", "tradingsymbol", "metadata.instrument", "metadata_instrument"):
        value = row.get(key)
        if value not in (None, "", "None", "null"):
            text = str(value).upper()
            if "BANKNIFTY" in text:
                return "BANKNIFTY"
            if "NIFTY" in text:
                return "NIFTY"
            return text
    text = " ".join(str(row.get(k, "")) for k in ("trade_id", "decision_id", "message", "reason", "strategy"))
    up = text.upper()
    if "BANKNIFTY" in up:
        return "BANKNIFTY"
    if "NIFTY" in up:
        return "NIFTY"
    return ""


def strategy_of(row: Dict[str, Any]) -> str:
    return str(first(row.get("strategy"), row.get("selected_strategy"), row.get("candidate_strategy"), row.get("strategy_name"), row.get("profile.name"), default="UNKNOWN"))


def pnl_of(row: Dict[str, Any]) -> float:
    return safe_float(first(row.get("net_pnl"), row.get("pnl"), row.get("realized_pnl"), row.get("gross_pnl"), default=0.0))


def status_class(status: GateStatus | str) -> str:
    s = str(status).upper()
    if "BLOCK" in s or "FAIL" in s or "CRITICAL" in s:
        return "bad"
    if "WARN" in s or "UNKNOWN" in s or "WAIT" in s:
        return "warn"
    return "good"


@dataclass(frozen=True)
class GateDecision:
    name: str
    status: GateStatus
    score: float
    reason: str
    action: str
    severity: Severity = Severity.INFO
    evidence: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        out = asdict(self)
        out["status"] = self.status.value
        out["severity"] = self.severity.value
        out["class"] = status_class(self.status)
        return out


@dataclass(frozen=True)
class EdgeScore:
    strategy: str
    symbol: str
    trades: int
    wins: int
    losses: int
    win_rate_pct: float
    avg_profit: float
    avg_loss: float
    net_pnl: float
    max_drawdown: float
    profit_factor: float
    edge_score: float
    recommendation: str
    small_capital_suitability: str
    best_time_window: str
    worst_time_window: str
    regime_notes: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
