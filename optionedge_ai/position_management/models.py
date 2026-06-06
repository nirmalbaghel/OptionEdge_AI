from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import uuid4

from optionedge_ai.contracts.enums import TradingMode, TransactionType, OrderType
from optionedge_ai.contracts.models import OptionLeg, SCHEMA_VERSION
from optionedge_ai.pricing.position_price_utils import build_position_price_snapshot


class PositionStatus(str, Enum):
    DECISION_APPROVED = "DECISION_APPROVED"
    PAPER_ORDER_PLANNED = "PAPER_ORDER_PLANNED"
    PAPER_ENTERED = "PAPER_ENTERED"
    PAPER_OPEN = "PAPER_OPEN"
    PROTECTION_ATTACHED = "PROTECTION_ATTACHED"
    PROTECTION_MISSING = "PROTECTION_MISSING"
    EXIT_PENDING = "EXIT_PENDING"
    PAPER_CLOSED = "PAPER_CLOSED"
    PAPER_REJECTED = "PAPER_REJECTED"
    PAPER_ERROR = "PAPER_ERROR"
    PLANNED = "PLANNED"
    OPEN = "OPEN"
    APPROVED = "APPROVED"
    ORDER_SENT = "ORDER_SENT"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    PARTIAL_EXITED = "PARTIAL_EXITED"
    PARTIALLY_CLOSED = "PARTIALLY_CLOSED"
    BREAKEVEN_ACTIVE = "BREAKEVEN_ACTIVE"
    TRAILING_ACTIVE = "TRAILING_ACTIVE"
    CLOSING = "CLOSING"
    CLOSED = "CLOSED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    FAILED = "FAILED"
    ERROR = "ERROR"


class ExitTriggerType(str, Enum):
    RR_MULTIPLE = "RR_MULTIPLE"
    ABSOLUTE_PNL = "ABSOLUTE_PNL"
    PREMIUM_GAIN_PCT = "PREMIUM_GAIN_PCT"
    CHART_TARGET = "CHART_TARGET"
    CHART_INVALIDATION = "CHART_INVALIDATION"
    VWAP_LOSS = "VWAP_LOSS"
    MTF_ALIGNMENT_BREAK = "MTF_ALIGNMENT_BREAK"
    SMC_CONFLICT = "SMC_CONFLICT"
    LIQUIDITY_SWEEP_AGAINST = "LIQUIDITY_SWEEP_AGAINST"
    TRAILING_STOP = "TRAILING_STOP"
    BREAKEVEN_STOP = "BREAKEVEN_STOP"
    THETA_DECAY = "THETA_DECAY"
    IV_CRUSH = "IV_CRUSH"
    GAMMA_RISK = "GAMMA_RISK"
    TIME_EXIT = "TIME_EXIT"
    EXPIRY_RISK_REDUCTION = "EXPIRY_RISK_REDUCTION"
    MANUAL = "MANUAL"


@dataclass
class PositionLegState:
    leg_id: str
    instrument: str
    expiry: str
    strike: float
    option_type: str
    transaction: str
    quantity: int
    open_quantity: int
    entry_price: float
    last_price: float = 0.0
    average_exit_price: float = 0.0
    realized_pnl: float = 0.0
    tradingsymbol: Optional[str] = None
    exchange: str = "NFO"
    instrument_token: Optional[int] = None
    lot_size: Optional[int] = None

    @classmethod
    def from_option_leg(cls, leg: OptionLeg, leg_id: str | None = None) -> "PositionLegState":
        qty = abs(int(leg.quantity or 0))
        return cls(
            leg_id=leg_id or f"LEG-{uuid4().hex[:10]}",
            instrument=leg.instrument,
            expiry=leg.expiry,
            strike=float(leg.strike),
            option_type=leg.option_type.value if hasattr(leg.option_type, 'value') else str(leg.option_type),
            transaction=leg.transaction.value if hasattr(leg.transaction, 'value') else str(leg.transaction),
            quantity=qty,
            open_quantity=qty,
            entry_price=float(leg.price or 0.0),
            last_price=float(leg.price or 0.0),
            tradingsymbol=leg.tradingsymbol,
            exchange=leg.exchange,
            instrument_token=leg.instrument_token,
            lot_size=leg.lot_size,
        )

    @property
    def signed_direction(self) -> int:
        return 1 if self.transaction == TransactionType.BUY.value else -1

    def mark_to_market(self, last_price: float) -> float:
        self.last_price = float(last_price or self.last_price or 0.0)
        return (self.last_price - self.entry_price) * self.open_quantity * self.signed_direction


@dataclass
class ManagedPosition:
    schema_version: str
    trade_id: str
    decision_id: str
    snapshot_id: str
    instrument: str
    strategy: str
    mode: str
    status: str
    entry_time: str
    legs: List[PositionLegState]
    entry_price: float
    stop_loss: Optional[float]
    target: Optional[float]
    initial_quantity: int
    open_quantity: int
    rr_ratio: float = 0.0
    risk_per_unit: float = 0.0
    initial_risk_amount: float = 0.0
    realized_pnl: float = 0.0
    unrealized_pnl: float = 0.0
    net_pnl: float = 0.0
    mfe: float = 0.0
    mae: float = 0.0
    current_stop: Optional[float] = None
    trailing_stop: Optional[float] = None
    breakeven_armed: bool = False
    scale_out_completed: List[str] = field(default_factory=list)
    lifecycle_flags: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)
    trade_signature: str = ""
    exposure_signature: str = ""
    direction: str = ""
    strategy_family: str = ""

    @property
    def open_ratio(self) -> float:
        return self.open_quantity / self.initial_quantity if self.initial_quantity else 0.0

    def update_pnl(self, prices_by_symbol: Dict[str, float] | None = None) -> None:
        prices_by_symbol = prices_by_symbol or {}
        snap = build_position_price_snapshot(
            self.legs,
            strategy=self.strategy,
            broker_prices=prices_by_symbol,
            realized_pnl=self.realized_pnl,
            source="broker_ltp" if prices_by_symbol else "last_known_leg_price",
        )
        self.metadata = dict(self.metadata or {})
        self.metadata.update({
            "entry_spread_value": snap.entry_spread_value,
            "current_spread_value": snap.current_spread_value,
            "spread_qty": snap.spread_qty,
            "leg_qty_total": snap.leg_qty_total,
            "price_status": snap.price_status,
            "pnl_reliability": snap.pnl_reliability,
            "mtm_price_source": snap.mtm_source,
            "mtm_warning": snap.warning,
            "buy_leg_current": snap.buy_leg_current,
            "sell_leg_current": snap.sell_leg_current,
            "mtm_updated_at": datetime.now().isoformat(),
        })
        # Do not overwrite open MTM with a fake full-loss when option LTPs are
        # missing, zero, or crossed. Keep realized P&L and mark reliability.
        if snap.pnl_reliability == "INVALID":
            self.net_pnl = round(self.realized_pnl + self.unrealized_pnl, 2)
        else:
            self.unrealized_pnl = round(snap.unrealized_pnl, 2)
            self.net_pnl = round(self.realized_pnl + self.unrealized_pnl, 2)
        self.mfe = max(self.mfe, self.net_pnl)
        self.mae = min(self.mae, self.net_pnl)


@dataclass(frozen=True)
class ExitAction:
    action_id: str
    trade_id: str
    decision_id: str
    instrument: str
    stage_name: str
    trigger_type: str
    exit_percent: float
    exit_quantity: int
    reason: str
    priority: str
    move_remaining_sl_to: Optional[str] = None
    activate_trailing: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PartialExitDecision:
    schema_version: str
    timestamp: str
    trade_id: str
    decision_id: str
    instrument: str
    status: str
    actions: List[ExitAction] = field(default_factory=list)
    blocked_reasons: List[str] = field(default_factory=list)
    diagnostics: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PositionLifecycleEvent:
    schema_version: str
    timestamp: str
    event_id: str
    trade_id: str
    decision_id: str
    instrument: str
    event_type: str
    status: str
    message: str
    metadata: Dict[str, Any] = field(default_factory=dict)


def to_record(obj: Any) -> Dict[str, Any]:
    def conv(x: Any) -> Any:
        if isinstance(x, Enum):
            return x.value
        if hasattr(x, "__dataclass_fields__"):
            return {k: conv(v) for k, v in asdict(x).items()}
        if isinstance(x, list):
            return [conv(i) for i in x]
        if isinstance(x, dict):
            return {k: conv(v) for k, v in x.items()}
        return x
    data = conv(obj)
    return data if isinstance(data, dict) else {"value": data}
