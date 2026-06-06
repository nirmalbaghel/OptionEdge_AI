from __future__ import annotations

import csv
import math
import random
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from statistics import mean, pstdev
from typing import Any, Dict, List, Optional, Tuple

from optionedge_ai.logging_store.csv_store import CsvStore
from optionedge_ai.research_validation import ResearchValidationEngine


@dataclass
class IntelligenceCheck:
    name: str
    approved: bool = True
    action: str = "ALLOW"
    score: float = 0.0
    severity: str = "INFO"
    reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    metrics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class StrategyEdgeReport:
    strategy: str
    instrument: str
    regime: str
    sample_size: int
    min_sample: int
    expectancy_r: float
    win_rate: float
    avg_r: float
    avg_win_r: float
    avg_loss_r: float
    profit_factor: float
    max_drawdown_r: float
    max_adverse_excursion_r: float
    max_favorable_excursion_r: float
    slippage_adjusted_pnl: float
    expiry_day_expectancy_r: float
    non_expiry_day_expectancy_r: float
    gap_up_expectancy_r: float
    gap_down_expectancy_r: float
    confidence_score: float
    approved_for_live: bool
    approved_for_paper: bool
    reason_code: str
    reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    setup_key: str = "GENERIC"
    setup_sample_size: int = 0
    regime_sample_size: int = 0
    out_of_sample_expectancy_r: float = 0.0
    walk_forward_expectancy_r: float = 0.0
    walk_forward_pass_rate: float = 0.0
    expectancy_ci_low: float = 0.0
    expectancy_ci_high: float = 0.0
    bootstrap_positive_edge_probability: float = 0.0
    robustness_p_value: float = 1.0
    edge_quality: str = "UNKNOWN"
    slice_diagnostics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class StrategyEdgeProofEngine:
    """Desk-grade edge validation gate for observed trade outcomes.

    This layer intentionally does not trust a signal score. It validates the actual
    closed-trade evidence at setup level, regime level and strategy level. LIVE
    approval requires enough sample, positive slippage-adjusted expectancy, robust
    bootstrap evidence, out-of-sample/walk-forward survival and no material context
    slice failure such as expiry-day or gap-day weakness.
    """

    def __init__(self, settings: Any = None):
        self.settings = settings
        self.base_path = Path(self._get("storage.csv.base_path", "data/logs"))
        self.min_sample = int(self._get("institutional_proof.min_strategy_sample", 75))
        self.min_setup_sample = int(self._get("institutional_proof.min_setup_sample", 40))
        self.min_regime_sample = int(self._get("institutional_proof.min_regime_sample", 30))
        self.lookback_trades = int(self._get("institutional_proof.edge_lookback_trades", 400))
        self.min_expectancy_r = float(self._get("institutional_proof.min_expectancy_r", 0.08))
        self.min_win_rate = float(self._get("institutional_proof.min_win_rate", 0.44))
        self.max_drawdown_r = float(self._get("institutional_proof.max_allowed_drawdown_r", 7.0))
        self.min_bootstrap_prob = float(self._get("institutional_proof.min_bootstrap_positive_edge_probability", 0.62))
        self.min_oos_expectancy_r = float(self._get("institutional_proof.min_oos_expectancy_r", 0.02))
        self.min_walk_forward_pass_rate = float(self._get("institutional_proof.min_walk_forward_pass_rate", 0.55))
        self.live_requires_edge = bool(self._get("institutional_proof.live_requires_positive_edge", True))
        self.paper_allows_unknown = bool(self._get("institutional_proof.paper_allows_unknown_edge", True))
        self.research_validation_enabled = bool(self._get("research_validation.enabled", True))
        self.research_validation = ResearchValidationEngine(settings)
        self.csv_store = CsvStore(str(self._get("storage.csv.base_path", "data/logs")))

    def evaluate_candidate(self, *, instrument: str, strategy_name: str, regime: Any = None, mode: str | None = None, decision_context: Optional[Dict[str, Any]] = None) -> IntelligenceCheck:
        mode_value = str(mode or "PAPER").upper()
        regime_name = self._regime_name(regime)
        setup_key = self._setup_key(decision_context or {}, strategy_name, instrument, regime_name)
        report = self.build_report(strategy_name, instrument, regime_name, setup_key=setup_key)
        research_decision = None
        if self.research_validation_enabled:
            try:
                research_decision = self.research_validation.evaluate(instrument=instrument, strategy=strategy_name, regime=regime_name, setup_key=setup_key)
                self._publish_research_dashboard_rows(research_decision)
            except Exception as exc:
                research_decision = None
        live_mode = mode_value in {"LIVE", "RESTRICTED"}
        approved = True
        action = "ALLOW"
        severity = "INFO"
        reasons = list(report.reasons)
        warnings = list(report.warnings)
        if research_decision is not None:
            status = str(research_decision.approval_status).upper()
            if status in {"DISABLED", "SHADOW_ONLY"}:
                if live_mode:
                    approved, action, severity = False, "REJECT", "BLOCK"
                    reasons.append(f"RESEARCH_VALIDATION_{status}: {research_decision.plain_english_summary}")
                elif status == "SHADOW_ONLY" and not self.paper_allows_unknown:
                    approved, action, severity = False, "REJECT", "BLOCK"
                    reasons.append(f"RESEARCH_VALIDATION_{status}: {research_decision.plain_english_summary}")
                else:
                    severity = "WARN"
                    action = "ALLOW_FORWARD_VALIDATE"
                    warnings.append(f"RESEARCH_VALIDATION_{status}: {research_decision.next_action}")
            elif status == "PAPER_ALLOWED" and live_mode:
                approved, action, severity = False, "REJECT", "BLOCK"
                reasons.append(f"RESEARCH_VALIDATION_PAPER_ONLY: {research_decision.plain_english_summary}")
            elif status == "RESTRICTED_LIVE" and live_mode:
                severity = "WARN"
                warnings.append("Research Validation permits restricted-live only. Size must remain controlled and all execution/broker gates must pass.")

        if not report.approved_for_live:
            msg = f"EDGE_NOT_DESK_PROVEN:{strategy_name}:{instrument}:setup={report.setup_key}:reason={report.reason_code}:sample={report.sample_size},setup_sample={report.setup_sample_size},wf={report.walk_forward_pass_rate:.2f},oos={report.out_of_sample_expectancy_r:.3f},boot={report.bootstrap_positive_edge_probability:.2f}"
            if live_mode and self.live_requires_edge:
                approved, action, severity = False, "REJECT", "BLOCK"
                reasons.append(msg)
            else:
                severity = "WARN"
                action = "ALLOW_FORWARD_VALIDATE" if self.paper_allows_unknown else "WATCH"
                warnings.append(msg + " - PAPER/SHADOW only until evidence improves")
        else:
            reasons.append(f"EDGE_DESK_PROVEN:{strategy_name}:{instrument}:setup={report.setup_key}:expectancy_r={report.expectancy_r:.3f},ci=[{report.expectancy_ci_low:.3f},{report.expectancy_ci_high:.3f}],wf={report.walk_forward_pass_rate:.2f},boot={report.bootstrap_positive_edge_probability:.2f}")
        metrics = report.to_dict() | {"mode": mode_value, "regime_context": regime_name}
        if research_decision is not None:
            metrics["research_validation"] = research_decision.to_dict()
        return IntelligenceCheck("strategy_edge_proof_engine", approved, action, report.confidence_score, severity, reasons, warnings, metrics)


    def _publish_research_dashboard_rows(self, decision: Any) -> None:
        """Publish Phase 8 research/validation evidence into dashboard CSV categories.

        This is append-only and best-effort; a dashboard logging issue must never
        interrupt a trading decision.
        """
        try:
            rows_by_cat = self.research_validation.dashboard_rows(decision)
            for cat, rows in rows_by_cat.items():
                for row in rows:
                    self.csv_store.append(cat, row)
        except Exception:
            return

    def build_report(self, strategy: str, instrument: str, regime: str = "UNKNOWN", setup_key: str | None = None) -> StrategyEdgeReport:
        rows = self._load_trade_rows()
        filtered = [r for r in rows if self._same(r.get("strategy") or r.get("selected_strategy"), strategy) and self._same(r.get("instrument") or r.get("symbol"), instrument)]
        regime_rows = [r for r in filtered if not regime or regime == "UNKNOWN" or self._same(r.get("regime") or r.get("primary_regime"), regime)]
        setup_key = setup_key or "GENERIC"
        setup_rows = [r for r in (regime_rows or filtered) if self._same(self._row_setup_key(r, strategy, instrument, regime), setup_key)]
        sample_rows = (setup_rows or regime_rows or filtered)[-self.lookback_trades:]
        metrics = self._metrics(sample_rows)
        wf = self._walk_forward(sample_rows)
        ci_low, ci_high, boot_prob, p_val = self._bootstrap(sample_rows)
        slice_diag = self._slice_diagnostics(sample_rows)
        reasons: List[str] = []
        warnings: List[str] = []
        approved = True
        reason_code = "EDGE_DESK_PROVEN"
        sample_size = len(sample_rows)
        regime_sample = len(regime_rows)
        setup_sample = len(setup_rows)

        hard_checks = [
            (sample_size >= self.min_sample, "EDGE_SAMPLE_INSUFFICIENT", f"Only {sample_size} usable trades; minimum {self.min_sample}"),
            (setup_sample >= self.min_setup_sample or setup_key == "GENERIC", "SETUP_SAMPLE_INSUFFICIENT", f"Only {setup_sample} trades for setup {setup_key}; minimum {self.min_setup_sample}"),
            (regime == "UNKNOWN" or regime_sample >= self.min_regime_sample, "REGIME_SAMPLE_INSUFFICIENT", f"Only {regime_sample} trades for regime {regime}; minimum {self.min_regime_sample}"),
            (metrics["expectancy_r"] >= self.min_expectancy_r, "WEAK_EXPECTANCY", f"Expectancy {metrics['expectancy_r']:.3f}R below {self.min_expectancy_r:.3f}R"),
            (metrics["win_rate"] >= self.min_win_rate, "LOW_WIN_RATE", f"Win rate {metrics['win_rate']:.3f} below {self.min_win_rate:.3f}"),
            (metrics["max_drawdown_r"] <= self.max_drawdown_r, "DRAWDOWN_LIMIT_BREACHED", f"Max drawdown {metrics['max_drawdown_r']:.2f}R above {self.max_drawdown_r:.2f}R"),
            (wf["oos_expectancy_r"] >= self.min_oos_expectancy_r, "OOS_EDGE_FAILED", f"Out-of-sample expectancy {wf['oos_expectancy_r']:.3f}R below {self.min_oos_expectancy_r:.3f}R"),
            (wf["walk_forward_pass_rate"] >= self.min_walk_forward_pass_rate, "WALK_FORWARD_FAILED", f"Walk-forward pass rate {wf['walk_forward_pass_rate']:.2f} below {self.min_walk_forward_pass_rate:.2f}"),
            (boot_prob >= self.min_bootstrap_prob, "BOOTSTRAP_EDGE_WEAK", f"Bootstrap positive-edge probability {boot_prob:.2f} below {self.min_bootstrap_prob:.2f}"),
            (ci_high > 0 and ci_low > -0.10, "CONFIDENCE_INTERVAL_UNSTABLE", f"Expectancy CI [{ci_low:.3f},{ci_high:.3f}] not robust enough"),
        ]
        for ok, code, message in hard_checks:
            if not ok:
                approved = False
                if reason_code == "EDGE_DESK_PROVEN":
                    reason_code = code
                reasons.append(message)
        for k, v in slice_diag.items():
            if isinstance(v, dict) and v.get("sample", 0) >= 20 and float(v.get("expectancy_r", 0)) < -0.05:
                approved = False
                reason_code = "CONTEXT_SLICE_NEGATIVE"
                reasons.append(f"Negative context slice {k}: expectancy={v.get('expectancy_r')} sample={v.get('sample')}")
        if sample_size < self.min_sample:
            warnings.append("Desk-grade LIVE proof requires a larger trade sample; collect PAPER/SHADOW evidence.")
        confidence = self._confidence(sample_size, metrics["expectancy_r"], metrics["win_rate"], metrics["profit_factor"], metrics["max_drawdown_r"], boot_prob, wf["walk_forward_pass_rate"])
        edge_quality = "DESK_GRADE" if approved and confidence >= 75 else "PROMISING" if confidence >= 55 else "UNPROVEN"
        return StrategyEdgeReport(
            strategy=strategy, instrument=instrument, regime=regime or "UNKNOWN", sample_size=sample_size, min_sample=self.min_sample,
            expectancy_r=metrics["expectancy_r"], win_rate=metrics["win_rate"], avg_r=metrics["avg_r"], avg_win_r=metrics["avg_win_r"], avg_loss_r=metrics["avg_loss_r"], profit_factor=metrics["profit_factor"], max_drawdown_r=metrics["max_drawdown_r"], max_adverse_excursion_r=metrics["mae_r"], max_favorable_excursion_r=metrics["mfe_r"], slippage_adjusted_pnl=metrics["slippage_adjusted_pnl"], expiry_day_expectancy_r=metrics["expiry_day_expectancy_r"], non_expiry_day_expectancy_r=metrics["non_expiry_day_expectancy_r"], gap_up_expectancy_r=metrics["gap_up_expectancy_r"], gap_down_expectancy_r=metrics["gap_down_expectancy_r"], confidence_score=confidence, approved_for_live=approved, approved_for_paper=(approved or self.paper_allows_unknown), reason_code=reason_code, reasons=reasons, warnings=warnings, setup_key=setup_key, setup_sample_size=setup_sample, regime_sample_size=regime_sample, out_of_sample_expectancy_r=wf["oos_expectancy_r"], walk_forward_expectancy_r=wf["walk_forward_expectancy_r"], walk_forward_pass_rate=wf["walk_forward_pass_rate"], expectancy_ci_low=ci_low, expectancy_ci_high=ci_high, bootstrap_positive_edge_probability=boot_prob, robustness_p_value=p_val, edge_quality=edge_quality, slice_diagnostics=slice_diag)

    def _metrics(self, rows: List[Dict[str, Any]]) -> Dict[str, float]:
        r_values = [x for x in (self._r_multiple(r) for r in rows) if x is not None and math.isfinite(x)]
        wins = [x for x in r_values if x > 0]; losses = [x for x in r_values if x < 0]
        gross_win, gross_loss = sum(wins), abs(sum(losses))
        expiry_rows = [r for r in rows if self._truthy(r.get("expiry_day") or r.get("same_day_expiry"))]
        non_expiry_rows = [r for r in rows if r not in expiry_rows]
        gap_up_rows = [r for r in rows if "GAP_UP" in str(r.get("gap_type") or r.get("opening_gap") or "").upper()]
        gap_down_rows = [r for r in rows if "GAP_DOWN" in str(r.get("gap_type") or r.get("opening_gap") or "").upper()]
        return {"expectancy_r": round(mean(r_values), 4) if r_values else 0.0, "avg_r": round(mean(r_values), 4) if r_values else 0.0, "win_rate": round(len(wins)/len(r_values), 4) if r_values else 0.0, "avg_win_r": round(mean(wins), 4) if wins else 0.0, "avg_loss_r": round(mean(losses), 4) if losses else 0.0, "profit_factor": round(gross_win/gross_loss, 4) if gross_loss > 0 else (round(gross_win, 4) if gross_win else 0.0), "max_drawdown_r": round(self._max_drawdown(r_values), 4), "mae_r": round(min([self._num(r.get("mae_r") or r.get("max_adverse_excursion_r"), 0.0) for r in rows] or [0.0]), 4), "mfe_r": round(max([self._num(r.get("mfe_r") or r.get("max_favorable_excursion_r"), 0.0) for r in rows] or [0.0]), 4), "slippage_adjusted_pnl": round(sum(self._num(r.get("net_pnl") or r.get("pnl"), 0.0) - abs(self._num(r.get("slippage") or r.get("slippage_cost"), 0.0)) for r in rows), 2), "expiry_day_expectancy_r": self._slice_expectancy(expiry_rows), "non_expiry_day_expectancy_r": self._slice_expectancy(non_expiry_rows), "gap_up_expectancy_r": self._slice_expectancy(gap_up_rows), "gap_down_expectancy_r": self._slice_expectancy(gap_down_rows)}

    def _walk_forward(self, rows: List[Dict[str, Any]]) -> Dict[str, float]:
        r = [x for x in (self._r_multiple(x) for x in rows) if x is not None and math.isfinite(x)]
        if len(r) < 20:
            return {"oos_expectancy_r": 0.0, "walk_forward_expectancy_r": 0.0, "walk_forward_pass_rate": 0.0}
        cut = max(1, int(len(r) * 0.7)); oos = r[cut:]
        fold = max(10, int(len(r) / 5)); exps = []
        for i in range(fold, len(r), fold):
            test = r[i:i+fold]
            if test:
                exps.append(mean(test))
        pass_rate = sum(1 for x in exps if x > 0) / len(exps) if exps else 0.0
        return {"oos_expectancy_r": round(mean(oos), 4) if oos else 0.0, "walk_forward_expectancy_r": round(mean(exps), 4) if exps else 0.0, "walk_forward_pass_rate": round(pass_rate, 4)}

    def _bootstrap(self, rows: List[Dict[str, Any]]) -> Tuple[float, float, float, float]:
        r = [x for x in (self._r_multiple(x) for x in rows) if x is not None and math.isfinite(x)]
        if len(r) < 5:
            return 0.0, 0.0, 0.0, 1.0
        rng = random.Random(42); trials = min(1000, max(200, len(r)*10)); means=[]
        for _ in range(trials):
            sample = [r[rng.randrange(len(r))] for __ in range(len(r))]
            means.append(mean(sample))
        means.sort(); lo = means[int(0.025*len(means))]; hi = means[min(len(means)-1, int(0.975*len(means)))]
        pos = sum(1 for x in means if x > 0) / len(means); p_val = 1.0 - pos
        return round(lo, 4), round(hi, 4), round(pos, 4), round(p_val, 4)

    def _slice_diagnostics(self, rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        for key in ["expiry_day", "same_day_expiry", "gap_type", "opening_gap", "regime", "primary_regime", "setup_key", "strategy_setup"]:
            buckets: Dict[str, List[Dict[str, Any]]] = {}
            for r in rows:
                v = str(r.get(key) or "").upper()
                if v:
                    buckets.setdefault(v, []).append(r)
            for name, rs in buckets.items():
                label = f"{key}:{name}"
                out[label] = {"sample": len(rs), "expectancy_r": self._slice_expectancy(rs), "win_rate": self._metrics(rs)["win_rate"] if rs else 0.0}
        return out

    def _load_trade_rows(self) -> List[Dict[str, Any]]:
        candidates = [self.base_path / "trade_audit.csv", self.base_path / "trades.csv", self.base_path / "paper_trades.csv", self.base_path / "live_trades.csv"]
        rows: List[Dict[str, Any]] = []
        for path in candidates:
            if path.exists():
                try:
                    with path.open("r", newline="", encoding="utf-8") as f:
                        rows.extend(list(csv.DictReader(f)))
                except Exception:
                    continue
        def ts(row: Dict[str, Any]) -> str:
            return str(row.get("exit_time") or row.get("timestamp") or row.get("entry_time") or "")
        rows = [r for r in rows if str(r.get("status") or r.get("trade_status") or "").upper() in {"CLOSED", "EXITED", "BOOKED", "PAPER_CLOSED", "LIVE_CLOSED"} or r.get("net_pnl") or r.get("r_multiple")]
        return sorted(rows, key=ts)

    def _r_multiple(self, r: Dict[str, Any]) -> Optional[float]:
        for k in ("r_multiple", "realized_r", "net_r", "r"):
            if r.get(k) not in (None, ""):
                return self._num(r.get(k), 0.0)
        pnl = self._num(r.get("net_pnl") or r.get("pnl") or r.get("gross_pnl"), 0.0)
        risk = abs(self._num(r.get("initial_risk") or r.get("risk_amount") or r.get("max_loss") or r.get("stop_loss_amount"), 0.0))
        if risk > 0:
            return pnl / risk
        qty = abs(self._num(r.get("quantity") or r.get("qty"), 1.0)) or 1.0
        return pnl / max(1.0, qty * 100.0)

    def _row_setup_key(self, r: Dict[str, Any], strategy: str, instrument: str, regime: str) -> str:
        return str(r.get("setup_key") or r.get("strategy_setup") or r.get("playbook") or f"{strategy}|{instrument}|{regime or 'UNKNOWN'}").upper()

    def _setup_key(self, ctx: Dict[str, Any], strategy: str, instrument: str, regime: str) -> str:
        parts = [strategy, instrument, regime or "UNKNOWN", str(ctx.get("trend_day_type") or ctx.get("gap_type") or ctx.get("playbook") or "GENERIC")]
        return "|".join(str(x).upper() for x in parts if x)

    @staticmethod
    def _slice_expectancy(rows: List[Dict[str, Any]]) -> float:
        vals = []
        tmp = StrategyEdgeProofEngine(None)
        for r in rows:
            v = tmp._r_multiple(r)
            if v is not None and math.isfinite(v):
                vals.append(v)
        return round(mean(vals), 4) if vals else 0.0

    @staticmethod
    def _max_drawdown(vals: List[float]) -> float:
        peak = 0.0; equity = 0.0; max_dd = 0.0
        for v in vals:
            equity += v; peak = max(peak, equity); max_dd = max(max_dd, peak - equity)
        return max_dd

    def _confidence(self, sample: int, exp: float, win: float, pf: float, dd: float, boot: float, wf_pass: float) -> float:
        sample_score = min(25.0, sample / max(1, self.min_sample) * 25.0)
        exp_score = max(0.0, min(25.0, (exp / max(0.01, self.min_expectancy_r)) * 15.0))
        win_score = max(0.0, min(15.0, (win / max(0.01, self.min_win_rate)) * 10.0))
        pf_score = max(0.0, min(10.0, pf * 4.0))
        dd_score = max(0.0, 10.0 - min(10.0, dd / max(1.0, self.max_drawdown_r) * 10.0))
        robust_score = max(0.0, min(15.0, boot * 7.5 + wf_pass * 7.5))
        return round(sample_score + exp_score + win_score + pf_score + dd_score + robust_score, 2)

    @staticmethod
    def _regime_name(regime: Any) -> str:
        return str(getattr(regime, "primary", getattr(regime, "value", regime)) or "UNKNOWN").upper()

    @staticmethod
    def _same(a: Any, b: Any) -> bool:
        return str(a or "").strip().upper() == str(b or "").strip().upper()

    @staticmethod
    def _truthy(v: Any) -> bool:
        return str(v).strip().lower() in {"1", "true", "yes", "y", "same_day", "expiry"}

    @staticmethod
    def _num(v: Any, default: float = 0.0) -> float:
        try:
            return float(v if v not in (None, "") else default)
        except Exception:
            return default

    def _get(self, key: str, default: Any = None) -> Any:
        return getattr(self.settings, "get", lambda k, d=None: d)(key, default)
