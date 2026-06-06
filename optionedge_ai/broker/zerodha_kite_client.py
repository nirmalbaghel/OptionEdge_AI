from __future__ import annotations
from typing import Any, Dict, List, Optional

from optionedge_ai.contracts.enums import TradingMode
from optionedge_ai.contracts.models import ExecutionPlan
from optionedge_ai.execution.live_executor import ZerodhaLiveExecutor, LiveOrderSafetyError
from .base_broker import BaseBroker
from .instrument_master import KiteInstrumentMaster
from .tradingsymbol_resolver import TradingsymbolResolver
from .broker_reconciliation import BrokerReconciliationEngine


class ZerodhaKiteClient(BaseBroker):
    """Zerodha Kite adapter with live-data and live-order safety boundaries."""

    def __init__(
        self,
        api_key: str = "",
        access_token: str = "",
        allow_real_orders: bool = False,
        instrument_cache_path: str = "data/instruments/kite_instruments.csv",
        instrument_exchange: str = "NFO",
        refresh_instruments: bool = False,
        dry_run_live_orders: bool = False,
        live_fill_timeout_seconds: int = 8,
        live_poll_interval_seconds: float = 0.5,
        api_timeout_seconds: float = 2.0,
        settings: Any = None,
    ):
        self.api_key = api_key
        self.access_token = access_token
        self.allow_real_orders = bool(allow_real_orders)
        self.instrument_exchange = instrument_exchange
        self._kite = None
        self.instrument_master = KiteInstrumentMaster(instrument_cache_path)
        self.resolver = TradingsymbolResolver(self.instrument_master, instrument_exchange)
        self.live_executor: Optional[ZerodhaLiveExecutor] = None
        self.reconciliation: Optional[BrokerReconciliationEngine] = None
        if api_key and access_token:
            try:
                from kiteconnect import KiteConnect  # type: ignore
                # Market scans must never block for minutes on broker/network IO.
                # KiteConnect supports a request timeout; keep it strict for quote
                # and historical-data calls used in the scan hot path.
                self._kite = KiteConnect(api_key=api_key, timeout=float(api_timeout_seconds or 2.0))
                self._kite.set_access_token(access_token)
            except Exception:
                self._kite = None
        try:
            self.instrument_master.ensure_loaded(self._kite, instrument_exchange, refresh=refresh_instruments)
        except Exception:
            self.instrument_master.load_from_cache()
        self.live_executor = ZerodhaLiveExecutor(
            self._kite, self.allow_real_orders, dry_run=dry_run_live_orders,
            fill_timeout_seconds=live_fill_timeout_seconds, poll_interval_seconds=live_poll_interval_seconds,
            settings=settings,
        )
        self.reconciliation = BrokerReconciliationEngine(self._kite)

    def refresh_instruments(self) -> Dict[str, Any]:
        count = self.instrument_master.refresh_from_kite(self._kite, self.instrument_exchange)
        return {"status": "OK", "records": count, "exchange": self.instrument_exchange}

    def resolve_plan(self, plan: ExecutionPlan) -> Dict[str, Any]:
        result = self.resolver.resolve_legs(plan.legs)
        if not result.approved:
            return {"status": "BLOCKED", "reason": "Tradingsymbol resolution failed", "details": result.reasons}
        plan.legs[:] = result.resolved_legs
        return {"status": "RESOLVED", "details": result.reasons, "legs": [l.symbol_hint for l in plan.legs]}

    def place_order_plan(self, plan: ExecutionPlan) -> Dict[str, Any] | Any:
        if plan.mode not in {TradingMode.LIVE, TradingMode.RESTRICTED}:
            return {"status": "SIMULATED", "reason": f"Mode {plan.mode.value}; no real order", "legs": [l.symbol_hint for l in plan.legs], "decision_id": plan.decision_id}
        resolution = self.resolve_plan(plan)
        if resolution.get("status") != "RESOLVED":
            return {"schema_version": "5.0.0", "decision_id": plan.decision_id, "trade_id": "NO_TRADE", "snapshot_id": "NO_SNAPSHOT", **resolution}
        try:
            result = self.live_executor.place_order_plan(plan) if self.live_executor else {"status": "BLOCKED", "reason": "Live executor unavailable"}
        except LiveOrderSafetyError as exc:
            return {"schema_version": "5.0.0", "decision_id": plan.decision_id, "trade_id": "NO_TRADE", "snapshot_id": "NO_SNAPSHOT", "status": "BLOCKED", "reason": str(exc), "resolved": resolution}
        except Exception as exc:
            return {"schema_version": "5.0.0", "decision_id": plan.decision_id, "trade_id": "NO_TRADE", "snapshot_id": "NO_SNAPSHOT", "status": "FAILED", "reason": repr(exc), "resolved": resolution}
        if self.reconciliation and getattr(result, "status", "") in {"PLACED_AND_CONFIRMED", "PARTIAL_OR_FAILED"}:
            recon = self.reconciliation.reconcile(plan)
            # dataclasses are frozen; return side-car wrapper preserving result.
            return {"schema_version": "5.0.0", "decision_id": plan.decision_id, "trade_id": getattr(result, "trade_id", "NO_TRADE"), "snapshot_id": getattr(result, "snapshot_id", "NO_SNAPSHOT"), "execution": result, "reconciliation": {"approved": recon.approved, "reasons": recon.reasons}, "resolved": resolution}
        return result

    def place_raw_order(self, **kwargs) -> Any:
        if self._kite is None:
            raise RuntimeError("Kite client unavailable")
        return self._kite.place_order(**kwargs)

    def cancel_order(self, variety: str, order_id: str) -> Any:
        if self._kite is None:
            raise RuntimeError("Kite client unavailable")
        return self._kite.cancel_order(variety=variety, order_id=order_id)

    def positions(self) -> List[Dict[str, Any]]:
        self.last_positions_error = None
        if self._kite:
            try:
                payload = self._kite.positions()
                if payload is None:
                    self.last_positions_error = "positions() returned None"
                    raise RuntimeError(self.last_positions_error)
                return payload.get('net', []) if isinstance(payload, dict) else list(payload or [])
            except Exception as exc:
                self.last_positions_error = repr(exc)
                # Fail loudly for institutional reconciliation callers.  Older
                # versions returned [], which could hide broker unreadability as
                # an apparently flat account.
                raise
        self.last_positions_error = "Kite client unavailable"
        raise RuntimeError(self.last_positions_error)

    def orders(self) -> List[Dict[str, Any]]:
        self.last_orders_error = None
        if self._kite:
            try:
                payload = self._kite.orders()
                if payload is None:
                    self.last_orders_error = "orders() returned None"
                    raise RuntimeError(self.last_orders_error)
                return list(payload or [])
            except Exception as exc:
                self.last_orders_error = repr(exc)
                raise
        self.last_orders_error = "Kite client unavailable"
        raise RuntimeError(self.last_orders_error)


    def ltp(self, symbols: List[str]) -> Dict[str, float]:
        """Return latest traded prices for fully-qualified Kite symbols.

        Input may be either `NFO:TRADINGSYMBOL` or plain tradingsymbol. Plain
        symbols are automatically prefixed with the configured NFO exchange.
        The method is safe for PAPER and LIVE because it only reads quotes.
        """
        if not symbols or self._kite is None:
            return {}
        lookup = []
        reverse = {}
        for raw in symbols:
            if not raw:
                continue
            key = str(raw)
            fq = key if ':' in key else f"{self.instrument_exchange}:{key}"
            lookup.append(fq)
            reverse[fq] = key
        if not lookup:
            return {}
        try:
            quote = self._kite.ltp(lookup)
        except Exception:
            return {}
        out: Dict[str, float] = {}
        for fq, payload in (quote or {}).items():
            price = float((payload or {}).get('last_price') or 0.0)
            if price > 0:
                out[fq] = price
                out[reverse.get(fq, fq)] = price
        return out

    def margins(self) -> Dict[str, Any]:
        if self._kite:
            try:
                return self._kite.margins()
            except Exception:
                return {}
        return {}
