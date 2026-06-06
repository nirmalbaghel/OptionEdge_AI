from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import date, datetime
from typing import Any, Dict, List, Tuple

from optionedge_ai.position_management.models import ManagedPosition, PositionStatus


PAPER_LIKE_MODES = {"PAPER", "SHADOW", "RESEARCH", "BACKTEST", "REPLAY"}
BROKER_LIKE_MODES = {"LIVE", "RESTRICTED", "LIVE_DRY_RUN"}


@dataclass(frozen=True)
class PositionRepairAction:
    trade_id: str
    instrument: str
    mode: str
    status_before: str
    status_after: str
    action: str
    reason: str
    expiries: List[str] = field(default_factory=list)
    tradingsymbols: List[str] = field(default_factory=list)
    broker_symbols_found: List[str] = field(default_factory=list)
    realized_pnl_after: float = 0.0
    net_pnl_after: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class StartupPositionRepairResult:
    timestamp: str
    approved: bool
    status: str
    reason: str
    total_positions_before: int
    total_positions_after: int
    repaired_count: int
    blocked_count: int
    actions: List[Dict[str, Any]] = field(default_factory=list)
    unresolved: List[Dict[str, Any]] = field(default_factory=list)
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class StartupPositionReconciliationRepair:
    """Desk-grade startup/open-position reconciliation repair.

    The production problem this class solves is subtle but dangerous:
    OptionEdge_AI persists PAPER and LIVE managed positions in the same JSON
    lifecycle store. On the next trading day, expired PAPER option legs are no
    longer present at the broker. A strict broker-truth gate can therefore see
    an expected position missing at broker and pause the whole system forever.

    This repair layer does not weaken LIVE safety. It only removes stale local
    exposure when the position is definitely expired and broker-flat for those
    symbols, and it records an auditable lifecycle event before removing the
    position from the active store.
    """

    def __init__(self, settings: Any, tracker: Any, broker: Any = None, state_store: Any = None):
        self.settings = settings
        self.tracker = tracker
        self.broker = broker
        self.state_store = state_store
        self.enabled = bool(self._get("broker_reconciliation.auto_repair_expired_positions", True))
        self.auto_resume = bool(self._get("broker_reconciliation.auto_resume_after_safe_repair", True))
        self.live_expired_missing_auto_close = bool(self._get("broker_reconciliation.live_expired_missing_broker_auto_close", True))
        modes = self._get("broker_reconciliation.expired_position_auto_close_modes", list(PAPER_LIKE_MODES))
        self.auto_close_modes = {str(x).upper() for x in (modes or [])}

    def repair(self, now: date | None = None) -> StartupPositionRepairResult:
        now = now or date.today()
        timestamp = datetime.now().isoformat()
        if not self.enabled:
            positions = self._safe_load_positions()
            return StartupPositionRepairResult(timestamp, True, "DISABLED", "Expired-position auto repair is disabled by config.", len(positions), len(positions), 0, 0)

        positions = self._safe_load_positions()
        broker_status, broker_map = self._broker_position_map()
        active: List[ManagedPosition] = []
        actions: List[Dict[str, Any]] = []
        unresolved: List[Dict[str, Any]] = []

        for p in positions:
            mode = str(getattr(p, "mode", "") or "").upper()
            expiries = self._position_expiry_dates(p)
            expired = bool(expiries) and max(expiries) < now
            symbols = self._symbols(p)
            broker_found = [s for s in symbols if int((broker_map.get(s) or {}).get("quantity", 0) or 0) != 0]
            status_before = str(getattr(p, "status", "") or "")

            if expired and self._can_auto_close(mode, broker_status, broker_found):
                action = self._close_stale_position(p, now, broker_status, broker_found)
                actions.append(action.to_dict())
                try:
                    self.tracker.append_event(
                        p,
                        "EXPIRED_POSITION_AUTO_RECONCILED",
                        p.status,
                        action.reason,
                        {"repair_action": action.to_dict(), "broker_status": broker_status},
                    )
                except Exception:
                    pass
                continue

            if expired and broker_found:
                unresolved.append({
                    "trade_id": getattr(p, "trade_id", ""),
                    "instrument": getattr(p, "instrument", ""),
                    "mode": mode,
                    "status": status_before,
                    "reason": "Expired position still appears at broker. Manual/broker square-off confirmation is required before local cleanup.",
                    "tradingsymbols": symbols,
                    "broker_symbols_found": broker_found,
                })
            active.append(p)

        if actions:
            self.tracker.save_open_positions(active)
            self._sync_runtime_open_trade_ids(active)

        approved = not unresolved
        status = "REPAIRED" if actions and approved else "UNRESOLVED" if unresolved else "NO_REPAIR_NEEDED"
        reason = (
            f"Auto-reconciled {len(actions)} expired local position(s)." if actions and approved
            else f"{len(unresolved)} expired position(s) need manual/broker confirmation." if unresolved
            else "No expired stale open positions found."
        )
        return StartupPositionRepairResult(
            timestamp=timestamp,
            approved=approved,
            status=status,
            reason=reason,
            total_positions_before=len(positions),
            total_positions_after=len(active),
            repaired_count=len(actions),
            blocked_count=len(unresolved),
            actions=actions,
            unresolved=unresolved,
            diagnostics={"today": now.isoformat(), "broker_status": broker_status, "broker_symbols": sorted(broker_map.keys())[:200], "auto_close_modes": sorted(self.auto_close_modes), "live_expired_missing_broker_auto_close": self.live_expired_missing_auto_close},
        )

    def _can_auto_close(self, mode: str, broker_status: str, broker_found: List[str]) -> bool:
        if broker_found:
            return False
        if mode in self.auto_close_modes or mode in PAPER_LIKE_MODES:
            return True
        if mode in BROKER_LIKE_MODES:
            return bool(self.live_expired_missing_auto_close and broker_status == "OK")
        return False

    def _close_stale_position(self, p: ManagedPosition, now: date, broker_status: str, broker_found: List[str]) -> PositionRepairAction:
        status_before = str(getattr(p, "status", "") or "")
        symbols = self._symbols(p)
        expiries = [d.isoformat() for d in self._position_expiry_dates(p)]
        mode = str(getattr(p, "mode", "") or "").upper()
        known_net = float(getattr(p, "net_pnl", 0.0) or 0.0)
        known_realized = float(getattr(p, "realized_pnl", 0.0) or 0.0)
        known_unrealized = float(getattr(p, "unrealized_pnl", 0.0) or 0.0)
        # Preserve accounting truth instead of inventing a fake exit price.  If
        # the position carried unrealized MTM, freezing it into realized P&L is
        # more honest than leaving phantom exposure in the active book.
        if abs(known_net) > 0 and abs(known_realized) < abs(known_net):
            p.realized_pnl = round(known_net, 2)
        elif abs(known_unrealized) > 0:
            p.realized_pnl = round(known_realized + known_unrealized, 2)
        p.unrealized_pnl = 0.0
        p.net_pnl = round(float(p.realized_pnl or 0.0), 2)
        p.open_quantity = 0
        p.status = PositionStatus.CLOSED.value
        for leg in getattr(p, "legs", []) or []:
            leg.open_quantity = 0
            if not float(getattr(leg, "average_exit_price", 0.0) or 0.0):
                leg.average_exit_price = float(getattr(leg, "last_price", 0.0) or 0.0)
        p.metadata = dict(getattr(p, "metadata", {}) or {})
        reason = (
            "Expired PAPER/local position was auto-closed because all option legs are past expiry and broker has no matching open position."
            if mode not in BROKER_LIKE_MODES
            else "Expired LIVE/RESTRICTED position was broker-flat and auto-reconciled after broker confirmation."
        )
        p.metadata.update({
            "auto_reconciled": True,
            "auto_reconcile_reason": reason,
            "auto_reconciled_at": datetime.now().isoformat(),
            "auto_reconciled_for_date": now.isoformat(),
            "broker_status_at_repair": broker_status,
            "broker_symbols_found_at_repair": broker_found,
            "active_store_cleanup": "REMOVED_FROM_OPEN_POSITIONS",
        })
        return PositionRepairAction(
            trade_id=getattr(p, "trade_id", ""),
            instrument=getattr(p, "instrument", ""),
            mode=mode,
            status_before=status_before,
            status_after=p.status,
            action="AUTO_CLOSE_EXPIRED_STALE_POSITION",
            reason=reason,
            expiries=expiries,
            tradingsymbols=symbols,
            broker_symbols_found=broker_found,
            realized_pnl_after=float(p.realized_pnl or 0.0),
            net_pnl_after=float(p.net_pnl or 0.0),
        )

    def _sync_runtime_open_trade_ids(self, active: List[ManagedPosition]) -> None:
        if not self.state_store:
            return
        active_ids = [str(getattr(p, "trade_id", "")) for p in active if getattr(p, "trade_id", "")]
        def mutate(state):
            state.open_trade_ids = active_ids
            state.append_event("POSITION_RECONCILIATION_REPAIR", "Expired stale positions reconciled and active trade IDs refreshed", {"open_trade_ids": active_ids})
        try:
            self.state_store.update(mutate)
        except Exception:
            pass

    def _safe_load_positions(self) -> List[ManagedPosition]:
        try:
            return list(self.tracker.load_open_positions() or [])
        except Exception:
            return []

    def _broker_position_map(self) -> Tuple[str, Dict[str, Dict[str, Any]]]:
        if not self.broker or not hasattr(self.broker, "positions"):
            return "UNAVAILABLE", {}
        try:
            raw = self.broker.positions()
            if isinstance(raw, dict):
                raw = list(raw.get("net", []) or []) + list(raw.get("day", []) or [])
            out: Dict[str, Dict[str, Any]] = {}
            for row in raw or []:
                sym = str(row.get("tradingsymbol") or row.get("symbol") or "")
                if not sym:
                    continue
                qty = int(float(row.get("quantity") or row.get("net_quantity") or row.get("day_quantity") or 0))
                out[sym] = {"quantity": qty, "exchange": row.get("exchange"), "product": row.get("product"), "raw": row}
            return "OK", out
        except Exception as exc:
            try:
                setattr(self.broker, "last_positions_error", repr(exc))
            except Exception:
                pass
            return "ERROR", {}

    def _position_expiry_dates(self, p: ManagedPosition) -> List[date]:
        dates: List[date] = []
        for leg in getattr(p, "legs", []) or []:
            d = self._parse_date(getattr(leg, "expiry", None))
            if d:
                dates.append(d)
        meta = getattr(p, "metadata", {}) or {}
        for raw in meta.get("expiries", []) or []:
            d = self._parse_date(raw)
            if d:
                dates.append(d)
        # Deduplicate while preserving deterministic order.
        return sorted(set(dates))

    @staticmethod
    def _parse_date(value: Any) -> date | None:
        if not value:
            return None
        if isinstance(value, date):
            return value
        text = str(value).strip()[:10]
        try:
            return date.fromisoformat(text)
        except Exception:
            return None

    @staticmethod
    def _symbols(p: ManagedPosition) -> List[str]:
        out: List[str] = []
        for leg in getattr(p, "legs", []) or []:
            sym = str(getattr(leg, "tradingsymbol", "") or getattr(leg, "symbol", "") or "")
            if sym:
                out.append(sym)
        return sorted(set(out))

    def _get(self, key: str, default: Any = None) -> Any:
        return getattr(self.settings, "get", lambda k, d=None: d)(key, default)
