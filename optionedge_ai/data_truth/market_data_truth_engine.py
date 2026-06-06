from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Iterable, List

from optionedge_ai.data_truth.models import DataTruthCheck, DataTruthResult, LegTruthSnapshot
from optionedge_ai.data.quote_depth_parser import QuoteDepthParser
from optionedge_ai.data_truth.option_chain_quality_engine import OptionChainQualityEngine
from optionedge_ai.data_truth.websocket_broker_cross_validator import WebSocketBrokerCrossValidator
from optionedge_ai.data_truth.instrument_master_auto_refresher import InstrumentMasterAutoRefresher
from optionedge_ai.data_truth.data_gap_detector import DataGapDetector
from optionedge_ai.data_truth.quote_freshness_validator import QuoteFreshnessValidator


class MarketDataTruthEngine:
    """Single-source-of-truth gate for PAPER and LIVE execution.

    This engine intentionally sits above older quality checks. It validates the
    exact tradable legs against fresh quotes, fresh instrument master, option
    chain completeness, optional websocket/broker cross-check and orderbook
    depth. Any BLOCK result means no new trade in both PAPER and LIVE.
    """

    def __init__(self, settings: Any = None):
        self.settings = settings
        self.enabled = bool(self._get("data_truth.enabled", True))
        self.min_score = float(self._get("data_truth.min_data_truth_score", 85.0))
        self.fail_closed = bool(self._get("data_truth.fail_closed", True))
        self.max_quote_age_seconds = float(self._get("data_truth.max_quote_age_seconds", self._get("risk.stale_feed_seconds", 5)))
        self.require_broker_quote_on_execution = bool(self._get("data_truth.require_broker_quote_on_execution", True))
        self.chain_quality = OptionChainQualityEngine(settings)
        self.cross_validator = WebSocketBrokerCrossValidator(settings)
        self.instrument_freshness = InstrumentMasterAutoRefresher(settings)
        self.gap_detector = DataGapDetector(settings)
        self.freshness = QuoteFreshnessValidator(self.max_quote_age_seconds)

    def evaluate_decision_context(self, *, instrument: str, market: Any, chain: Any, mtf: Dict[str, Any] | None = None, strike: Any = None, broker: Any = None) -> DataTruthResult:
        if not self.enabled:
            return DataTruthResult.approved_result(100.0, "Data Truth disabled by config", enabled=False)
        checks: List[DataTruthCheck] = []
        legs: List[LegTruthSnapshot] = []
        checks.append(self._market_snapshot_check(instrument, market))
        checks.append(self.instrument_freshness.ensure_fresh(broker))
        gap = self.gap_detector.evaluate(mtf=mtf, chain=chain)
        checks.append(gap)
        chain_check, leg_snaps = self.chain_quality.evaluate(chain, strike)
        checks.append(chain_check)
        legs.extend(leg_snaps)
        checks.append(self.cross_validator.evaluate(broker, getattr(strike, "legs", []) or []))
        return self._build_result(checks, legs, {"instrument": instrument, "stage": "DECISION_CONTEXT"})

    def evaluate_execution_plan(self, *, plan: Any, broker: Any = None, chain: Any = None, mtf: Dict[str, Any] | None = None, market: Any = None) -> DataTruthResult:
        if not self.enabled:
            return DataTruthResult.approved_result(100.0, "Data Truth disabled by config", enabled=False)
        checks: List[DataTruthCheck] = []
        legs: List[LegTruthSnapshot] = []
        instrument = getattr(plan, "instrument", "UNKNOWN")
        if market is not None:
            checks.append(self._market_snapshot_check(instrument, market))
        checks.append(self.instrument_freshness.ensure_fresh(broker))
        if chain is not None:
            checks.append(self.gap_detector.evaluate(mtf=mtf, chain=chain))
            chain_check, leg_snaps = self.chain_quality.evaluate(chain, plan)
            checks.append(chain_check)
            legs.extend(leg_snaps)
        quote_check, quote_legs = self._broker_quote_check(plan, broker)
        checks.append(quote_check)
        legs.extend(quote_legs)
        checks.append(self.cross_validator.evaluate(broker, getattr(plan, "legs", []) or []))
        return self._build_result(checks, legs, {"instrument": instrument, "strategy": getattr(plan, "strategy_name", ""), "stage": "EXECUTION_PLAN"})

    def _market_snapshot_check(self, instrument: str, market: Any) -> DataTruthCheck:
        reasons: List[str] = []
        diagnostics: Dict[str, Any] = {"instrument": instrument}
        spot = self._num(getattr(market, "spot_price", 0.0))
        diagnostics["spot_price"] = spot
        if spot <= 0:
            reasons.append("INVALID_SPOT_PRICE")
        meta = getattr(market, "metadata", {}) or {}
        ts = meta.get("timestamp") or meta.get("exchange_timestamp") or meta.get("quote_received_at") or getattr(market, "timestamp", None)
        fresh = self.freshness.evaluate(ts, label=f"{instrument}:spot")
        diagnostics["quote_timestamp"] = fresh.timestamp
        diagnostics["quote_age_seconds"] = fresh.age_seconds
        if not fresh.approved:
            reasons.append(fresh.reason)
        approved = not reasons
        score = 100.0 if approved else 0.0
        return DataTruthCheck("market_data_truth_engine.market_snapshot", approved, "PASS" if approved else "BLOCK", "INFO" if approved else "BLOCK", score, "Market snapshot approved" if approved else "; ".join(reasons), diagnostics | {"reasons": reasons})

    def _broker_quote_check(self, plan: Any, broker: Any = None) -> tuple[DataTruthCheck, List[LegTruthSnapshot]]:
        legs = list(getattr(plan, "legs", []) or [])
        reasons: List[str] = []
        snapshots: List[LegTruthSnapshot] = []
        diagnostics: Dict[str, Any] = {"legs": []}
        if not legs:
            return DataTruthCheck("broker_execution_quote_check", False, "BLOCK", "BLOCK", 0.0, "EXECUTION_PLAN_HAS_NO_LEGS", diagnostics), snapshots
        symbols = []
        for leg in legs:
            ts = getattr(leg, "tradingsymbol", None)
            exch = getattr(leg, "exchange", "NFO") or "NFO"
            symbols.append(f"{exch}:{ts}" if ts and ":" not in str(ts) else str(ts or ""))
        quotes: Dict[str, Any] = {}
        broker_quote_received_at: datetime | None = None
        if broker is not None and hasattr(broker, "_kite") and getattr(broker, "_kite", None) is not None:
            try:
                quotes = broker._kite.quote([s for s in symbols if s])
                broker_quote_received_at = datetime.now()
            except Exception as exc:
                reasons.append(f"BROKER_QUOTE_READ_FAILED:{exc!r}")
        elif self.require_broker_quote_on_execution:
            reasons.append("BROKER_QUOTE_UNAVAILABLE")
        for leg, symbol in zip(legs, symbols):
            label = getattr(leg, "tradingsymbol", None) or symbol or getattr(leg, "symbol_hint", "UNKNOWN")
            q = quotes.get(symbol, {}) if isinstance(quotes, dict) else {}
            depth = QuoteDepthParser.parse(q if isinstance(q, dict) else None)
            bid = depth.best_bid if depth.best_bid is not None else 0.0
            ask = depth.best_ask if depth.best_ask is not None else 0.0
            bid_qty = int(depth.bid_qty or 0)
            ask_qty = int(depth.ask_qty or 0)
            ltp = self._num(q.get("last_price") if q else getattr(leg, "price", 0.0))
            # Broker execution quote freshness uses exchange/timestamp or the
            # exact REST response receipt time. last_trade_time is deliberately
            # not used as quote/depth freshness because many options quote live
            # without recent trades.
            ts = (q.get("exchange_timestamp") or q.get("timestamp") or broker_quote_received_at) if q else None
            fresh = self.freshness.evaluate(ts, label=str(label)) if q else None
            leg_reasons: List[str] = []
            if self.require_broker_quote_on_execution and not q:
                leg_reasons.append(f"BROKER_QUOTE_MISSING:{label}")
            if ltp <= 0:
                leg_reasons.append(f"BROKER_LTP_MISSING:{label}")
            if not depth.is_executable:
                leg_reasons.append(
                    f"BROKER_BID_ASK_INVALID:{label}:status={depth.status},reason={depth.missing_reason},bid={bid},ask={ask}"
                )
            if fresh and not fresh.approved:
                leg_reasons.append(fresh.reason)
            if not getattr(leg, "instrument_token", None):
                leg_reasons.append(f"EXECUTION_LEG_TOKEN_MISSING:{label}")
            if not getattr(leg, "lot_size", None):
                leg_reasons.append(f"EXECUTION_LEG_LOT_SIZE_MISSING:{label}")
            depth_available = min([x for x in (bid_qty, ask_qty) if x > 0], default=0)
            mid_price = round((bid + ask) / 2, 4) if depth.is_executable else 0.0
            snap = LegTruthSnapshot(
                label=str(label), instrument=str(getattr(leg, "instrument", "")), tradingsymbol=str(getattr(leg, "tradingsymbol", "") or ""), exchange=str(getattr(leg, "exchange", "NFO") or "NFO"), instrument_token=getattr(leg, "instrument_token", None),
                expiry=str(getattr(leg, "expiry", "")), strike=float(getattr(leg, "strike", 0.0) or 0.0), option_type=str(getattr(getattr(leg, "option_type", None), "value", getattr(leg, "option_type", ""))), transaction=str(getattr(getattr(leg, "transaction", None), "value", getattr(leg, "transaction", ""))), quantity=int(getattr(leg, "quantity", 0) or 0), lot_size=getattr(leg, "lot_size", None),
                row_found=bool(q), ltp=round(ltp, 4), bid=round(bid, 4), ask=round(ask, 4), mid=mid_price, bid_qty=bid_qty, ask_qty=ask_qty, depth_available=depth_available, quote_timestamp=(fresh.timestamp if fresh else None), quote_age_seconds=(fresh.age_seconds if fresh else None), broker_ltp=round(ltp, 4), websocket_ltp=0.0, quality_score=100.0 if not leg_reasons else max(0.0, 100.0 - len(leg_reasons) * 20.0), status="PASS" if not leg_reasons else "BLOCK", reasons=leg_reasons,
            )
            leg_diag = snap.to_dict()
            leg_diag.update({
                "depth_status": depth.status,
                "missing_depth_reason": depth.missing_reason,
                "depth_buy_present": depth.raw_depth_buy_present,
                "depth_sell_present": depth.raw_depth_sell_present,
                "executable_spread": depth.executable_spread,
                "spread_pct": depth.spread_pct,
            })
            snapshots.append(snap)
            diagnostics["legs"].append(leg_diag)
            reasons.extend(leg_reasons)
        approved = not reasons
        score = min([s.quality_score for s in snapshots], default=0.0) if snapshots else 0.0
        return DataTruthCheck("broker_execution_quote_check", approved, "PASS" if approved else "BLOCK", "INFO" if approved else "BLOCK", round(score, 2), "Broker execution quotes approved" if approved else "; ".join(reasons[:5]), diagnostics | {"reasons": reasons}), snapshots

    def _build_result(self, checks: List[DataTruthCheck], legs: List[LegTruthSnapshot], diagnostics: Dict[str, Any]) -> DataTruthResult:
        block_reasons: List[str] = []
        warnings: List[str] = []
        scores: List[float] = []
        for c in checks:
            scores.append(float(c.score or 0.0))
            if not c.approved and c.severity == "BLOCK":
                block_reasons.append(c.reason)
            elif not c.approved:
                warnings.append(c.reason)
        score = round(min(scores) if scores else 100.0, 2)
        if score < self.min_score:
            block_reasons.append(f"DATA_TRUTH_SCORE_BELOW_MIN:{score}<{self.min_score}")
        approved = not block_reasons
        if not approved and not self.fail_closed:
            warnings.extend(block_reasons)
            block_reasons = []
            approved = True
        reliability = "SAFE" if approved and score >= 85 else ("DEGRADED" if approved else "BLOCKED")
        return DataTruthResult(
            timestamp=datetime.now().isoformat(),
            approved=approved,
            status="APPROVED" if approved else "BLOCKED",
            severity="INFO" if approved else "BLOCK",
            data_truth_score=score,
            reliability=reliability,
            action="ALLOW" if approved else "NO_TRADE",
            reason="Data Truth approved" if approved else block_reasons[0],
            reasons=["Data Truth approved"] if approved else block_reasons,
            warnings=warnings,
            checks=checks,
            legs=legs,
            diagnostics=diagnostics,
        )

    @staticmethod
    def _num(value: Any) -> float:
        try:
            return float(value or 0.0)
        except Exception:
            return 0.0

    def _get(self, key: str, default: Any = None) -> Any:
        return getattr(self.settings, "get", lambda k, d=None: d)(key, default)
