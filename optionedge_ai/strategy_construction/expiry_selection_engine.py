from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time
from math import isfinite
from typing import Any, Dict, Iterable, List, Optional, Tuple

from optionedge_ai.contracts.models import OptionChainSnapshot


def _num(value: Any, default: float = 0.0) -> float:
    try:
        v = float(value)
        return v if isfinite(v) else default
    except Exception:
        return default


def _str_date(value: Any) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value or "")[:10]


@dataclass(frozen=True)
class ExpiryCandidate:
    expiry: str
    expiry_type: str
    dte_days: float
    score: float
    approved: bool
    reason: str
    theta_minute_risk: float = 0.0
    gamma_risk: float = 0.0
    iv_score: float = 0.0
    liquidity_score: float = 0.0
    bid_ask_depth_score: float = 0.0
    oi_volume_score: float = 0.0
    expected_move_score: float = 0.0
    event_risk_score: float = 0.0
    strategy_compatibility_score: float = 0.0
    capital_fit_score: float = 0.0
    reject_reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ExpirySelectionResult:
    selected_expiry: Optional[str]
    expiry_source: str
    expiry_score: float
    selected_expiry_reason: str
    candidates: List[ExpiryCandidate]
    rejected_expiries: List[Dict[str, Any]] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    status: str = "NO_EXPIRY_SAFE"

    @property
    def approved(self) -> bool:
        return self.selected_expiry is not None and self.status == "APPROVED"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "selected_expiry": self.selected_expiry,
            "expiry_source": self.expiry_source,
            "expiry_score": self.expiry_score,
            "selected_expiry_reason": self.selected_expiry_reason,
            "status": self.status,
            "candidates": [c.to_dict() for c in self.candidates],
            "rejected_expiries": list(self.rejected_expiries),
            "warnings": list(self.warnings),
        }


class ExpirySelectionEngine:
    """Institutional expiry scoring for Phase 1C.

    The engine evaluates the current chain expiry plus any expiries exposed in
    metadata.  It is intentionally data-driven: when only one expiry snapshot is
    available, it scores that expiry and labels the source rather than inventing
    contracts.  It returns NO_EXPIRY_SAFE when theta/liquidity/data risk makes all
    available expiries unsafe.
    """

    def __init__(self, settings: Any | None = None) -> None:
        self.settings = settings
        self.min_score = self._get_float("expiry_selection.min_score", 55.0)
        self.same_day_min_score = self._get_float("expiry_selection.same_day_min_score", 72.0)
        self.high_theta_threshold = self._get_float("expiry_selection.high_theta_risk_threshold", 75.0)
        self.min_liquidity_score = self._get_float("expiry_selection.min_liquidity_score", 45.0)
        self.min_expected_move_points = self._get_float("expiry_selection.min_expected_move_points", 20.0)

    def select(
        self,
        chain: OptionChainSnapshot,
        *,
        strategy_name: str = "",
        expected_move_points: Optional[float] = None,
        expected_move_pct: Optional[float] = None,
        prediction: Optional[Dict[str, Any]] = None,
        volatility_report: Any = None,
        capital_available: Optional[float] = None,
    ) -> ExpirySelectionResult:
        candidates: List[ExpiryCandidate] = []
        warnings: List[str] = []
        for expiry, expiry_type, source_chain in self._expiry_inputs(chain):
            candidate = self._score_expiry(
                source_chain,
                expiry=expiry,
                expiry_type=expiry_type,
                strategy_name=strategy_name,
                expected_move_points=expected_move_points,
                expected_move_pct=expected_move_pct,
                prediction=prediction or {},
                volatility_report=volatility_report,
                capital_available=capital_available,
            )
            candidates.append(candidate)
        if not candidates:
            return ExpirySelectionResult(None, "NO_EXPIRY_DATA", 0.0, "NO_EXPIRY_SAFE: no expiry candidates were available", [], [], ["NO_EXPIRY_CANDIDATES"], "NO_EXPIRY_SAFE")
        approved = [c for c in candidates if c.approved]
        if not approved:
            rejected = [self._reject_row(c) for c in candidates]
            return ExpirySelectionResult(None, "NO_EXPIRY_SAFE", 0.0, "NO_EXPIRY_SAFE: all expiries failed scoring/risk checks", candidates, rejected, warnings, "NO_EXPIRY_SAFE")
        best = max(approved, key=lambda c: (c.score, c.dte_days))
        rejected = [self._reject_row(c) for c in candidates if c.expiry != best.expiry]
        return ExpirySelectionResult(
            selected_expiry=best.expiry,
            expiry_source=f"EXPIRY_SELECTION_ENGINE:{best.expiry_type}",
            expiry_score=round(best.score, 4),
            selected_expiry_reason=best.reason,
            candidates=sorted(candidates, key=lambda c: c.score, reverse=True),
            rejected_expiries=rejected,
            warnings=warnings,
            status="APPROVED",
        )

    def chain_for_selected_expiry(self, chain: OptionChainSnapshot, selected_expiry: Optional[str]) -> OptionChainSnapshot:
        if not selected_expiry or str(selected_expiry) == str(chain.expiry):
            return chain
        expiry_chains = (chain.metadata or {}).get("expiry_chains") or (chain.metadata or {}).get("chains_by_expiry") or {}
        if isinstance(expiry_chains, dict):
            candidate = expiry_chains.get(str(selected_expiry))
            if isinstance(candidate, OptionChainSnapshot):
                return candidate
            if isinstance(candidate, dict):
                return self._clone_chain(chain, selected_expiry, candidate.get("strikes") or candidate.get("rows") or chain.strikes, candidate)
        for item in (chain.metadata or {}).get("expiry_chain_snapshots", []) or []:
            if isinstance(item, OptionChainSnapshot) and str(item.expiry) == str(selected_expiry):
                return item
            if isinstance(item, dict) and str(item.get("expiry")) == str(selected_expiry):
                return self._clone_chain(chain, selected_expiry, item.get("strikes") or item.get("rows") or chain.strikes, item)
        return self._clone_chain(chain, selected_expiry, chain.strikes, {"expiry_selection_warning": "SELECTED_EXPIRY_CHAIN_ROWS_REUSED_FROM_CURRENT_CHAIN"})

    def _score_expiry(self, chain: OptionChainSnapshot, *, expiry: str, expiry_type: str, strategy_name: str, expected_move_points: Optional[float], expected_move_pct: Optional[float], prediction: Dict[str, Any], volatility_report: Any, capital_available: Optional[float]) -> ExpiryCandidate:
        dte = self._dte_days(expiry)
        rows = list(getattr(chain, "strikes", []) or [])
        row_count = len(rows)
        liquidity = _num(getattr(chain, "liquidity_score", None), _num((chain.metadata or {}).get("liquidity_score"), 50.0))
        spread_score = _num(getattr(chain, "spread_score", None), _num((chain.metadata or {}).get("spread_score"), 50.0))
        oi_score = _num(getattr(chain, "oi_score", None), _num((chain.metadata or {}).get("oi_score"), 50.0))
        iv_rank = _num(getattr(volatility_report, "iv_rank", (chain.metadata or {}).get("iv_rank", 50.0)), 50.0)
        event_risk = _num((chain.metadata or {}).get("event_risk_score"), 0.0)
        premium_decay = str(prediction.get("premium_decay_risk") or (chain.metadata or {}).get("premium_decay_risk") or "UNKNOWN").upper()
        premium_momentum = str(prediction.get("premium_momentum") or (chain.metadata or {}).get("premium_momentum") or "UNKNOWN").upper()
        expected_points = expected_move_points
        if expected_points is None:
            low = _num((chain.metadata or {}).get("expected_move_low"), 0.0)
            high = _num((chain.metadata or {}).get("expected_move_high"), 0.0)
            if high > low > 0:
                expected_points = abs(high - low) / 2.0
            elif expected_move_pct:
                expected_points = float(chain.spot_price or 0.0) * expected_move_pct / 100.0
        expected_points = _num(expected_points, 0.0)
        theta_risk = self._theta_risk(dte, premium_decay, premium_momentum)
        gamma_risk = max(0.0, min(100.0, 85.0 - dte * 18.0)) if dte <= 5 else max(5.0, 45.0 - dte)
        dte_score = self._dte_score(dte, expiry_type, strategy_name)
        theta_score = max(0.0, 100.0 - theta_risk)
        gamma_score = max(0.0, 100.0 - gamma_risk)
        iv_score = max(0.0, 100.0 - abs(iv_rank - 50.0) * 0.8)
        liquidity_score = min(100.0, liquidity)
        depth_score = min(100.0, spread_score)
        oi_volume_score = min(100.0, oi_score + min(12.0, row_count / 3.0))
        expected_move_score = min(100.0, 40.0 + expected_points * 2.0) if expected_points > 0 else 35.0
        event_score = max(0.0, 100.0 - event_risk)
        strategy_score = self._strategy_compatibility(strategy_name, expiry_type, dte)
        capital_score = 75.0 if capital_available is None or capital_available > 0 else 20.0
        score = (
            dte_score * 0.13 + theta_score * 0.18 + gamma_score * 0.10 + iv_score * 0.08 +
            liquidity_score * 0.14 + depth_score * 0.12 + oi_volume_score * 0.09 +
            expected_move_score * 0.09 + event_score * 0.04 + strategy_score * 0.02 + capital_score * 0.01
        )
        reject_reasons: List[str] = []
        warnings: List[str] = []
        if row_count <= 0:
            reject_reasons.append("DATA_UNSAFE")
        if liquidity < self.min_liquidity_score:
            reject_reasons.append("WEAK_LIQUIDITY")
        if expected_points and expected_points < self.min_expected_move_points and expiry_type == "SAME_DAY":
            reject_reasons.append("EXPECTED_MOVE_NOT_ENOUGH")
        if expiry_type == "SAME_DAY" and theta_risk >= self.high_theta_threshold and premium_momentum not in {"STRONG", "VERY_STRONG", "RISING_FAST"}:
            reject_reasons.append("THETA_DECAY_TOO_HIGH")
        required = self.same_day_min_score if expiry_type == "SAME_DAY" else self.min_score
        if score < required:
            reject_reasons.append("EXPIRY_SCORE_BELOW_MIN")
        if event_risk >= 75:
            warnings.append("HIGH_EVENT_RISK")
        approved = not reject_reasons
        reason = f"{expiry_type} score={score:.1f}; dte={dte:.2f}; thetaRisk={theta_risk:.1f}; liquidity={liquidity:.1f}; expectedMove={expected_points:.1f}"
        return ExpiryCandidate(
            expiry=str(expiry), expiry_type=expiry_type, dte_days=round(dte, 4), score=round(score, 4), approved=approved, reason=reason,
            theta_minute_risk=round(theta_risk, 4), gamma_risk=round(gamma_risk, 4), iv_score=round(iv_score, 4), liquidity_score=round(liquidity_score, 4),
            bid_ask_depth_score=round(depth_score, 4), oi_volume_score=round(oi_volume_score, 4), expected_move_score=round(expected_move_score, 4),
            event_risk_score=round(event_score, 4), strategy_compatibility_score=round(strategy_score, 4), capital_fit_score=round(capital_score, 4),
            reject_reasons=sorted(set(reject_reasons)), warnings=warnings,
        )

    def _expiry_inputs(self, chain: OptionChainSnapshot) -> List[Tuple[str, str, OptionChainSnapshot]]:
        out: Dict[str, Tuple[str, str, OptionChainSnapshot]] = {}
        def add(expiry: Any, typ: str, src_chain: OptionChainSnapshot) -> None:
            exp = _str_date(expiry)
            if exp:
                out[exp] = (exp, typ, src_chain)
        add(chain.expiry, self._expiry_type(chain.expiry), chain)
        meta = chain.metadata or {}
        for key, typ in (("same_day_expiry", "SAME_DAY"), ("nearest_expiry", "NEAREST_WEEKLY"), ("nearest_weekly_expiry", "NEAREST_WEEKLY"), ("next_expiry", "NEXT_WEEKLY"), ("next_weekly_expiry", "NEXT_WEEKLY"), ("monthly_expiry", "MONTHLY"), ("far_expiry", "MONTHLY")):
            if meta.get(key):
                add(meta.get(key), typ, self.chain_for_selected_expiry(chain, _str_date(meta.get(key))))
        for exp in meta.get("available_expiries", []) or meta.get("expiries", []) or []:
            add(exp, self._expiry_type(exp), self.chain_for_selected_expiry(chain, _str_date(exp)))
        return list(out.values())

    def _expiry_type(self, expiry: Any) -> str:
        dte = self._dte_days(expiry)
        if dte <= 0.7:
            return "SAME_DAY"
        if dte <= 8:
            return "NEAREST_WEEKLY"
        if dte <= 18:
            return "NEXT_WEEKLY"
        return "MONTHLY"

    def _dte_days(self, expiry: Any) -> float:
        try:
            exp_date = datetime.fromisoformat(str(expiry)[:10]).date()
            exp_dt = datetime.combine(exp_date, time(15, 30))
            return max(0.0, (exp_dt - datetime.now()).total_seconds() / 86400.0)
        except Exception:
            return 3.0

    def _theta_risk(self, dte: float, premium_decay: str, premium_momentum: str) -> float:
        risk = max(10.0, 88.0 - dte * 18.0) if dte <= 5 else max(8.0, 42.0 - dte * 0.5)
        if premium_decay in {"HIGH", "EXTREME"}:
            risk += 18.0
        if premium_decay == "LOW":
            risk -= 12.0
        if premium_momentum in {"STRONG", "VERY_STRONG", "RISING_FAST"}:
            risk -= 10.0
        return max(0.0, min(100.0, risk))

    def _dte_score(self, dte: float, expiry_type: str, strategy_name: str) -> float:
        name = str(strategy_name or "").lower()
        if expiry_type == "SAME_DAY":
            return 68.0 if name in {"bull_call_spread", "bear_put_spread", "debit_spread_momentum"} else 45.0
        if expiry_type == "NEAREST_WEEKLY":
            return 76.0
        if expiry_type == "NEXT_WEEKLY":
            return 82.0
        return 72.0

    def _strategy_compatibility(self, strategy_name: str, expiry_type: str, dte: float) -> float:
        name = str(strategy_name or "").lower()
        if name in {"bull_call_spread", "bear_put_spread", "debit_spread_momentum"}:
            return 70.0 if expiry_type == "SAME_DAY" else 84.0
        if name in {"bull_put_spread", "bear_call_spread", "iron_condor", "iron_fly"}:
            return 80.0 if dte >= 1 else 58.0
        return 70.0

    def _reject_row(self, c: ExpiryCandidate) -> Dict[str, Any]:
        return {"expiry": c.expiry, "expiry_type": c.expiry_type, "score": c.score, "approved": c.approved, "reject_reasons": list(c.reject_reasons), "warnings": list(c.warnings)}

    def _clone_chain(self, chain: OptionChainSnapshot, expiry: str, rows: Iterable[Dict[str, Any]], extra_meta: Dict[str, Any]) -> OptionChainSnapshot:
        meta = dict(chain.metadata or {})
        meta.update(extra_meta or {})
        meta["source_expiry"] = chain.expiry
        return OptionChainSnapshot(
            timestamp=chain.timestamp, instrument=chain.instrument, expiry=str(expiry), spot_price=chain.spot_price, strikes=list(rows or []),
            pcr=chain.pcr, max_pain=chain.max_pain, liquidity_score=chain.liquidity_score, spread_score=chain.spread_score, oi_score=chain.oi_score,
            atm_strike=chain.atm_strike, ce_oi_wall=chain.ce_oi_wall, pe_oi_wall=chain.pe_oi_wall, stale_rows=chain.stale_rows, metadata=meta,
        )

    def _get_float(self, key: str, default: float) -> float:
        try:
            return float(self.settings.get(key, default)) if self.settings is not None else float(default)
        except Exception:
            return float(default)
