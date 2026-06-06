from __future__ import annotations

import json
import math
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from optionedge_ai.contracts.enums import OptionType
from optionedge_ai.greeks.black_scholes import BlackScholesEngine
from optionedge_ai.greeks.implied_volatility_solver import ImpliedVolatilitySolver
from optionedge_ai.greeks.market_calendar import MarketCalendar
from optionedge_ai.logging_store.csv_store import CsvStore
from optionedge_ai.core.data_truth_envelope import OptionQuoteFreshnessClassifier, QuoteTruthSummary
from optionedge_ai.core.quote_truth_status import DataTruthStatus


def _f(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, "", "None", "null", "—"):
            return default
        return float(value)
    except Exception:
        return default


def _i(value: Any, default: int = 0) -> int:
    try:
        if value in (None, "", "None", "null", "—"):
            return default
        return int(float(value))
    except Exception:
        return default


def _s(value: Any) -> str:
    return "" if value is None else str(value)


def _iso_now() -> str:
    return datetime.now().isoformat(timespec="seconds")


@dataclass
class LiveOptionChainGateResult:
    approved: bool
    status: str
    source: str
    instrument: str
    expiry: str
    spot: float
    atm_strike: float | None
    observed_rows: int
    expected_min_rows: int
    required_depth_each_side: int
    has_oi: bool
    has_bid_ask: bool
    has_greeks: bool
    stale_rows: int = 0
    excluded_non_selected_count: int = 0
    fatal_quote_row_count: int = 0
    trade_eligible_data_truth: bool = False
    quote_truth_status: str = "UNKNOWN"
    selected_leg_truth_status: str = "UNKNOWN"
    non_selected_row_truth_status: str = "UNKNOWN"
    data_truth_blocking_layer: str = ""
    data_truth_blocking_reason: str = ""
    quote_truth_summary: Dict[str, Any] = field(default_factory=dict)
    stale_quote_diagnostics_sample: List[Dict[str, Any]] = field(default_factory=list)
    excluded_quote_rows_sample: List[Dict[str, Any]] = field(default_factory=list)
    full_chain_health: str = "UNKNOWN"
    atm_band_health: str = "UNKNOWN"
    selected_leg_health: str = "NOT_SELECTED_PRE_STRATEGY"
    missing_depth_row_count: int = 0
    missing_depth_sample: List[Dict[str, Any]] = field(default_factory=list)
    invalid_spread_count: int = 0
    depth_status_by_side: Dict[str, int] = field(default_factory=dict)
    atm_band_missing_depth_count: int = 0
    atm_band_invalid_spread_count: int = 0
    selected_leg_missing_depth_count: int = 0
    fatal: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        out = asdict(self)
        out["fatal"] = "; ".join(self.fatal)
        out["warnings"] = "; ".join(self.warnings)
        out["missing_depth_sample"] = json.dumps(self.missing_depth_sample, default=str, ensure_ascii=False)
        out["depth_status_by_side"] = json.dumps(self.depth_status_by_side, default=str, ensure_ascii=False)
        out["quote_truth_summary"] = json.dumps(self.quote_truth_summary, default=str, ensure_ascii=False)
        out["stale_quote_diagnostics_sample"] = json.dumps(self.stale_quote_diagnostics_sample, default=str, ensure_ascii=False)
        out["excluded_quote_rows_sample"] = json.dumps(self.excluded_quote_rows_sample, default=str, ensure_ascii=False)
        return out


@dataclass
class UnifiedOptionChainSnapshot:
    timestamp: str
    instrument: str
    expiry: str
    spot: float
    atm_strike: float | None
    data_status: str
    data_source: str
    gate: LiveOptionChainGateResult
    rows: List[Dict[str, Any]]
    summary: Dict[str, Any]


class LiveOptionChainDataTruthEngine:
    """Broker-backed option-chain source of truth for decisions, dashboard and reports.

    This layer intentionally does not synthesize missing strikes or market values.
    It enriches the same Kite quote rows used by the decision pipeline with OI
    change, IV, Greeks, PCR/Max Pain and quality metadata, then persists those
    rows for the dashboard and Excel report. If the chain is missing/partial, the
    gate is marked not approved so execution can be blocked upstream.
    """

    def __init__(self, settings: Any, base_log_path: str | Path | None = None) -> None:
        self.settings = settings
        self.base_log_path = self._normalize_base_log_path(base_log_path or self._get("storage.csv.base_path", "data/logs"))
        self.state_path = Path(str(self._get("option_chain.data_truth_state_path", "data/state/live_option_chain_previous.json")))
        self.store = CsvStore(str(self.base_log_path))
        self.iv_solver = ImpliedVolatilitySolver()
        self.calendar = MarketCalendar(self._get("greeks.holidays", []))
        self.rate = float(self._get("greeks.risk_free_rate", 0.065))
        self.fallback_iv = float(self._get("greeks.fallback_iv", 0.18))
        self.required_depth_each_side = int(self._get("option_chain.required_depth_each_side", self._get("option_chain.strike_window", 8)))
        self.min_rows = int(self._get("option_chain.min_rows", max(8, self.required_depth_each_side)))
        self.max_stale_seconds = float(self._get("risk.stale_feed_seconds", 5.0))
        self.allow_config_fallback_iv = bool(self._get("quant_scenario.allow_config_fallback_iv", False))
        self.allow_last_trade_time_as_quote_freshness = bool(self._get("data.allow_last_trade_time_as_quote_timestamp", False))
        self.quote_truth_classifier = OptionQuoteFreshnessClassifier(
            selected_max_age_seconds=float(self._get("quote_truth.selected_leg_max_age_seconds", self.max_stale_seconds)),
            non_selected_max_age_seconds=float(self._get("quote_truth.non_selected_row_max_age_seconds", 30.0)),
            require_selected_bid_ask=bool(self._get("quote_truth.require_selected_bid_ask", True)),
            require_selected_bid_ask_quantity=bool(self._get("quote_truth.require_selected_bid_ask_quantity", False)),
        )
        self._previous_state = self._load_state()

    def _get(self, key: str, default: Any = None) -> Any:
        try:
            return self.settings.get(key, default)
        except Exception:
            return default

    def _normalize_base_log_path(self, raw_path: Any) -> Path:
        raw = str(raw_path or "data/logs")
        normalized = raw.replace("\\", "/")
        if normalized == "/tmp" or normalized.startswith("/tmp/"):
            suffix = normalized.removeprefix("/tmp").lstrip("/")
            return Path(tempfile.gettempdir()) / suffix
        return Path(raw)

    def build_from_raw_rows(
        self,
        *,
        instrument: str,
        expiry: str,
        spot: float,
        rows: List[Dict[str, Any]],
        source: str = "KITE_REST_QUOTE",
        snapshot_id: str = "NO_SNAPSHOT",
        persist: bool = True,
    ) -> UnifiedOptionChainSnapshot:
        timestamp = _iso_now()
        enriched: List[Dict[str, Any]] = []
        rows = sorted([dict(r) for r in (rows or []) if r.get("strike") not in (None, "")], key=lambda r: _f(r.get("strike")))
        atm = self._atm_strike(rows, spot)
        for raw in rows:
            enriched.append(self._enrich_row(raw, instrument, expiry, spot, atm, timestamp, source, snapshot_id))
        summary = self._summary(instrument, expiry, spot, atm, enriched, timestamp, source, snapshot_id)
        gate = self._evaluate_gate(instrument, expiry, spot, atm, enriched, source)
        data_status = gate.status
        for r in enriched:
            r["unified_data_status"] = data_status
            r["unified_data_gate_approved"] = gate.approved
            r["unified_data_gate_reason"] = "; ".join(gate.fatal or gate.warnings)
            r["pcr"] = summary.get("pcr", "")
            r["max_pain"] = summary.get("max_pain", "")
            r["atm_iv"] = summary.get("atm_iv", "")
            r["iv_percentile"] = summary.get("iv_percentile", "")
        snapshot = UnifiedOptionChainSnapshot(timestamp, instrument.upper(), expiry, spot, atm, data_status, source, gate, enriched, summary)
        if persist:
            self.persist(snapshot)
            self._save_state_from_rows(enriched)
        return snapshot

    def persist(self, snapshot: UnifiedOptionChainSnapshot) -> None:
        summary = dict(snapshot.summary)
        summary.update({
            "timestamp": snapshot.timestamp,
            "instrument": snapshot.instrument,
            "expiry": snapshot.expiry,
            "spot": snapshot.spot,
            "atm_strike": snapshot.atm_strike or "",
            "data_status": snapshot.data_status,
            "data_source": snapshot.data_source,
            "gate_approved": snapshot.gate.approved,
            "gate_reason": "; ".join(snapshot.gate.fatal or snapshot.gate.warnings),
        })
        self.store.append("option_chain_snapshot", summary)
        self.store.append("live_option_chain_summary", summary)
        self.store.append("option_data_truth_gate", snapshot.gate.to_dict())
        for r in snapshot.rows:
            self.store.append("live_option_chain", r)
            self.store.append("option_chain", r)
            self.store.append("option_quotes", r)
            # Long-running websocket pipelines can also write ticks here; REST
            # snapshots are logged with the same schema so dashboard/reporting
            # never falls back to trade legs silently.
            self.store.append("option_chain_ticks", r)

    def _enrich_row(self, row: Dict[str, Any], instrument: str, expiry: str, spot: float, atm: float | None, timestamp: str, source: str, snapshot_id: str) -> Dict[str, Any]:
        strike = _f(row.get("strike"), 0.0)
        out = dict(row)
        out.update({
            "timestamp": timestamp,
            "instrument": instrument.upper(),
            "underlying": instrument.upper(),
            "expiry": str(expiry)[:10],
            "spot": round(spot, 2) if spot else "",
            "atm_strike": int(atm) if atm and float(atm).is_integer() else (atm or ""),
            "is_atm": bool(atm and strike == float(atm)),
            "data_source": source,
            "snapshot_id": snapshot_id,
            "decision_data_source": "UNIFIED_LIVE_OPTION_CHAIN_DATA_TRUTH",
        })
        for side, opt_type in (("ce", OptionType.CE), ("pe", OptionType.PE)):
            self._enrich_side(out, side, opt_type, instrument, expiry, spot, strike)
        out["call_ltp"] = out.get("ce_ltp")
        out["put_ltp"] = out.get("pe_ltp")
        out["call_oi"] = out.get("ce_oi")
        out["put_oi"] = out.get("pe_oi")
        out["call_oi_change"] = out.get("ce_oi_change")
        out["put_oi_change"] = out.get("pe_oi_change")
        out["call_oi_change_pct"] = out.get("ce_oi_change_pct")
        out["put_oi_change_pct"] = out.get("pe_oi_change_pct")
        out["call_iv"] = out.get("ce_iv")
        out["put_iv"] = out.get("pe_iv")
        out["call_delta"] = out.get("ce_delta")
        out["put_delta"] = out.get("pe_delta")
        out["call_gamma"] = out.get("ce_gamma")
        out["put_gamma"] = out.get("pe_gamma")
        out["call_theta"] = out.get("ce_theta")
        out["put_theta"] = out.get("pe_theta")
        out["call_vega"] = out.get("ce_vega")
        out["put_vega"] = out.get("pe_vega")
        out["row_has_oi"] = bool(_f(out.get("ce_oi"), 0.0) or _f(out.get("pe_oi"), 0.0))
        out["row_has_bid_ask"] = self._has_bid_ask(out)
        out["row_has_live_greeks"] = self._has_live_greeks(out)
        out["row_has_greeks"] = out["row_has_live_greeks"]
        out["row_quality"] = self._row_status(out)
        out["data_quality"] = out["row_quality"]
        return out

    def _enrich_side(self, out: Dict[str, Any], side: str, opt_type: OptionType, instrument: str, expiry: str, spot: float, strike: float) -> None:
        ltp = _f(out.get(f"{side}_ltp"), 0.0)
        bid = _f(out.get(f"{side}_bid"), 0.0)
        ask = _f(out.get(f"{side}_ask"), 0.0)
        mid = _f(out.get(f"{side}_mid"), 0.0)
        if mid <= 0 and bid > 0 and ask > 0:
            mid = (bid + ask) / 2.0
        executable_depth = bid > 0 and ask > 0 and ask >= bid
        depth_status = str(out.get(f"{side}_depth_status") or ("OK" if executable_depth else "MISSING")).upper()
        # Institutional remediation: do not price IV/Greeks from LTP when the
        # executable bid/ask truth is missing.  LTP remains visible as market
        # information, but Greeks are marked unsafe/not executable so dashboard,
        # reports, and decision gates cannot present LTP-derived values as
        # executable option-chain truth.
        if not executable_depth or depth_status != "OK":
            mid = 0.0
        out[f"{side}_mid"] = round(mid, 4) if mid else ""
        oi = _f(out.get(f"{side}_oi"), 0.0)
        key = self._state_key(instrument, expiry, strike, side.upper())
        prev_oi = _f((self._previous_state.get(key) or {}).get("oi"), 0.0)
        oi_change = oi - prev_oi if prev_oi or oi else 0.0
        oi_change_pct = round((oi_change / prev_oi) * 100.0, 4) if prev_oi else ""
        out[f"{side}_prev_oi"] = round(prev_oi, 2) if prev_oi else ""
        out[f"{side}_oi_change"] = round(oi_change, 2) if prev_oi else ""
        out[f"{side}_oi_change_pct"] = oi_change_pct
        out[f"{side}_quote_freshness"] = self._quote_freshness(out, side)
        out[f"{side}_quote_freshness_source"] = out.get(f"{side}_quote_timestamp_source") or ("last_trade_time_degraded" if self.allow_last_trade_time_as_quote_freshness and out.get(f"{side}_last_trade_time") else "quote_timestamp_or_received_at")
        if not executable_depth or depth_status != "OK":
            out[f"{side}_iv"] = ""
            out[f"{side}_iv_source"] = "UNSAFE_DEPTH_NOT_EXECUTABLE"
            out[f"{side}_greeks_status"] = "UNSAFE_DEPTH_NOT_EXECUTABLE"
            out[f"{side}_delta"] = ""
            out[f"{side}_gamma"] = ""
            out[f"{side}_theta"] = ""
            out[f"{side}_vega"] = ""
            out[f"{side}_rho"] = ""
            return
        t_years = self._time_to_expiry(expiry)
        iv = _f(out.get(f"{side}_iv"), 0.0)
        market_price = mid
        if iv > 1.5:  # incoming percent format
            iv_decimal = iv / 100.0
        else:
            iv_decimal = iv
        if iv_decimal <= 0 and market_price > 0 and spot > 0 and strike > 0:
            iv_decimal = self.iv_solver.solve(market_price, spot, strike, t_years, self.rate, opt_type)
        if iv_decimal <= 0:
            iv_decimal = self.fallback_iv
            out[f"{side}_iv_source"] = "FALLBACK_CONFIG"
            out[f"{side}_greeks_status"] = "UNSAFE_FALLBACK_IV" if not self.allow_config_fallback_iv else "CONFIG_FALLBACK_IV_ALLOWED"
        else:
            out[f"{side}_iv_source"] = "SOLVED_FROM_EXECUTABLE_BID_ASK_MID" if _f(out.get(f"{side}_iv"), 0) <= 0 else "SOURCE_FIELD"
            out[f"{side}_greeks_status"] = "LIVE_EXECUTABLE_BID_ASK"
        if out.get(f"{side}_greeks_status") == "UNSAFE_FALLBACK_IV":
            out[f"{side}_iv"] = ""
            out[f"{side}_delta"] = ""
            out[f"{side}_gamma"] = ""
            out[f"{side}_theta"] = ""
            out[f"{side}_vega"] = ""
            out[f"{side}_rho"] = ""
            return
        greeks = BlackScholesEngine.greeks(spot, strike, t_years, self.rate, iv_decimal, opt_type)
        out[f"{side}_iv"] = round(iv_decimal * 100.0, 4)
        out[f"{side}_delta"] = round(greeks.delta, 6)
        out[f"{side}_gamma"] = round(greeks.gamma, 8)
        out[f"{side}_theta"] = round(greeks.theta, 6)
        out[f"{side}_vega"] = round(greeks.vega, 6)
        out[f"{side}_rho"] = round(greeks.rho, 6)

    def _time_to_expiry(self, expiry: str) -> float:
        try:
            return max(self.calendar.year_fraction_to_expiry(str(expiry)[:10]), 1.0 / 365.0)
        except Exception:
            try:
                d = datetime.fromisoformat(str(expiry)[:10]).date()
                return max((d - date.today()).days / 365.0, 1.0 / 365.0)
            except Exception:
                return 1.0 / 365.0

    def _parse_quote_time(self, raw: Any) -> datetime | None:
        if raw in (None, "", "None", "null"):
            return None
        try:
            if isinstance(raw, datetime):
                dt = raw
            else:
                dt = datetime.fromisoformat(str(raw).strip().replace("Z", "+00:00"))
            # Normalize to a naive local/UTC-neutral timestamp for age comparison.
            # The upstream provider already strips timezone after converting Kite
            # aware timestamps; this keeps older report rows parseable too.
            return dt.replace(tzinfo=None)
        except Exception:
            return None

    def _quote_freshness(self, row: Dict[str, Any], side: str) -> float:
        # Quote/depth freshness must be based on the quote snapshot time, not
        # last_trade_time.  Options can quote continuously while the last actual
        # trade is minutes old; using last_trade_time created false stale rows.
        candidates = [
            row.get(f"{side}_quote_timestamp"),
            row.get(f"{side}_exchange_timestamp"),
            row.get(f"{side}_quote_received_at"),
            row.get("quote_timestamp"),
            row.get("quote_received_at"),
        ]
        if self.allow_last_trade_time_as_quote_freshness:
            candidates.append(row.get(f"{side}_last_trade_time"))
        for raw in candidates:
            dt = self._parse_quote_time(raw)
            if dt is not None:
                return max(0.0, (datetime.now() - dt).total_seconds())
        return 999999.0

    def _summary(self, instrument: str, expiry: str, spot: float, atm: float | None, rows: List[Dict[str, Any]], timestamp: str, source: str, snapshot_id: str) -> Dict[str, Any]:
        ce_oi = sum(_f(r.get("ce_oi"), 0.0) for r in rows)
        pe_oi = sum(_f(r.get("pe_oi"), 0.0) for r in rows)
        pcr = round(pe_oi / ce_oi, 4) if ce_oi else ""
        max_pain = self._max_pain(rows)
        atm_iv = self._atm_iv(rows, atm)
        support = self._strongest(rows, "pe_oi", below_atm=True, atm=atm)
        resistance = self._strongest(rows, "ce_oi", below_atm=False, atm=atm)
        depth_diag = self._depth_diagnostics(rows, atm)
        return {
            "timestamp": timestamp,
            "instrument": instrument.upper(),
            "expiry": expiry,
            "source": source,
            "snapshot_id": snapshot_id,
            "spot": round(spot, 2) if spot else "",
            "atm_strike": int(atm) if atm and float(atm).is_integer() else (atm or ""),
            "observed_strike_rows": len(rows),
            "ce_oi_total": round(ce_oi, 2),
            "pe_oi_total": round(pe_oi, 2),
            "pcr": pcr,
            "max_pain": max_pain or "",
            "atm_iv": atm_iv or "",
            "iv_percentile": self._iv_percentile(atm_iv),
            "support_zone": support or "",
            "resistance_zone": resistance or "",
            "missing_depth_row_count": depth_diag["missing_depth_row_count"],
            "missing_depth_sample": json.dumps(depth_diag["missing_depth_sample"], default=str, ensure_ascii=False),
            "invalid_spread_count": depth_diag["invalid_spread_count"],
            "depth_status_by_side": json.dumps(depth_diag["depth_status_by_side"], default=str, ensure_ascii=False),
            "full_chain_health": depth_diag["full_chain_health"],
            "atm_band_health": depth_diag["atm_band_health"],
            "selected_leg_health": "NOT_SELECTED_PRE_STRATEGY",
        }

    def _evaluate_gate(self, instrument: str, expiry: str, spot: float, atm: float | None, rows: List[Dict[str, Any]], source: str) -> LiveOptionChainGateResult:
        fatal: List[str] = []
        warnings: List[str] = []
        has_oi = any(_f(r.get("ce_oi"), 0.0) or _f(r.get("pe_oi"), 0.0) for r in rows)
        depth_diag = self._depth_diagnostics(rows, atm)
        require_full_chain_depth = bool(self._get("option_chain.require_full_chain_depth", False))
        has_bid_ask = depth_diag["atm_band_health"] == "OK" and depth_diag["atm_band_invalid_spread_count"] == 0
        required_rows = self._atm_band_rows(rows, atm)
        has_greeks = bool(required_rows) and all(self._has_live_greeks(r) for r in required_rows)
        full_chain_has_greeks = bool(rows) and all(self._has_live_greeks(r) for r in rows)
        fallback_iv_rows = [r for r in required_rows if self._uses_fallback_iv(r)]

        # Phase 2: quote truth is selected/candidate aware.  Pre-strategy selected
        # legs are not yet known, so the ATM band is treated as the strict
        # executable candidate universe.  Far/non-selected stale or illiquid rows
        # are excluded/degraded instead of being escalated to a full-symbol fatal.
        atm_band_side_count = self._atm_band_strikes_per_side()
        quote_summary: QuoteTruthSummary = self.quote_truth_classifier.classify(rows=rows, atm=atm, atm_band_strikes_per_side=atm_band_side_count)
        quote_summary_dict = quote_summary.to_dict()
        self._annotate_quote_truth_rows(rows, quote_summary_dict)

        if spot <= 0:
            fatal.append("Invalid broker-backed spot price")
        if not rows:
            fatal.append("No broker-backed live option-chain rows captured")
        if len(rows) < self.min_rows:
            fatal.append(f"Insufficient live option-chain ladder: {len(rows)} < {self.min_rows}")
        if not has_oi:
            fatal.append("Open Interest missing from live option-chain rows")
        if depth_diag["atm_band_health"] != "OK":
            fatal.append("DATA_UNSAFE_BID_ASK_DEPTH_MISSING: ATM-band executable bid/ask depth missing or invalid")
        elif require_full_chain_depth and depth_diag["full_chain_health"] != "OK":
            fatal.append("DATA_UNSAFE_BID_ASK_DEPTH_MISSING: full-chain executable bid/ask depth missing or invalid")
        elif depth_diag["full_chain_health"] != "OK":
            warnings.append("Full-chain bid/ask depth is partial; execution gate is using conservative ATM-band truth.")
        if not has_greeks:
            fatal.append("Broker-price/source IV/Greeks could not be calculated for required ATM/candidate option-chain rows")
            if not self.allow_config_fallback_iv:
                fatal.append("Config fallback IV not allowed or not usable; live execution requires solved/source IV")
        elif not full_chain_has_greeks:
            warnings.append("Full-chain Greeks are partial outside the required ATM/candidate universe; non-selected rows remain degraded/excluded.")
        if fallback_iv_rows and not self.allow_config_fallback_iv:
            fatal.append(f"Config fallback IV used for {len(fallback_iv_rows)} rows; live execution requires solved/source IV")

        if quote_summary.data_truth_status in {DataTruthStatus.LIVE_PARTIAL_EXECUTION_BLOCKED.value, DataTruthStatus.LIVE_UNSAFE_FATAL.value, DataTruthStatus.NO_CHAIN_DATA.value}:
            if quote_summary.blocking_reason:
                fatal.append(quote_summary.blocking_reason)
        elif quote_summary.data_truth_status == DataTruthStatus.LIVE_DEGRADED_NON_EXECUTABLE.value:
            warnings.append(
                f"Non-selected option quote rows degraded/excluded: stale={quote_summary.stale_non_selected_count}, excluded={quote_summary.excluded_non_selected_count}"
            )

        status = quote_summary.data_truth_status
        if not rows:
            status = DataTruthStatus.NO_CHAIN_DATA.value
        elif fatal:
            status = DataTruthStatus.LIVE_PARTIAL_EXECUTION_BLOCKED.value
        elif quote_summary.data_truth_status == DataTruthStatus.LIVE_FULL.value and depth_diag["full_chain_health"] == "OK":
            status = DataTruthStatus.LIVE_FULL.value
        elif quote_summary.data_truth_status == DataTruthStatus.LIVE_DEGRADED_NON_EXECUTABLE.value:
            status = DataTruthStatus.LIVE_DEGRADED_NON_EXECUTABLE.value
        else:
            status = DataTruthStatus.LIVE_DEGRADED_NON_EXECUTABLE.value

        approved = not fatal and status in {DataTruthStatus.LIVE_FULL.value, DataTruthStatus.LIVE_DEGRADED_NON_EXECUTABLE.value}
        if fatal:
            warnings.append("Execution must remain blocked/wait until selected executable option-chain truth is clean.")
        self._emit_quote_truth_log(instrument, quote_summary_dict, status, approved)
        return LiveOptionChainGateResult(
            approved=approved,
            status=status,
            source=source,
            instrument=instrument.upper(),
            expiry=expiry,
            spot=round(spot, 2) if spot else 0.0,
            atm_strike=atm,
            observed_rows=len(rows),
            expected_min_rows=self.min_rows,
            required_depth_each_side=self.required_depth_each_side,
            has_oi=has_oi,
            has_bid_ask=has_bid_ask,
            has_greeks=has_greeks,
            stale_rows=quote_summary.stale_selected_count,
            excluded_non_selected_count=quote_summary.excluded_non_selected_count,
            fatal_quote_row_count=quote_summary.fatal_quote_row_count,
            trade_eligible_data_truth=quote_summary.trade_eligible_data_truth,
            quote_truth_status=quote_summary.quote_truth_status,
            selected_leg_truth_status=quote_summary.selected_leg_truth_status,
            non_selected_row_truth_status=quote_summary.non_selected_row_truth_status,
            data_truth_blocking_layer=quote_summary.blocking_layer,
            data_truth_blocking_reason=quote_summary.blocking_reason,
            quote_truth_summary=quote_summary_dict,
            stale_quote_diagnostics_sample=quote_summary.stale_quote_diagnostics_sample,
            excluded_quote_rows_sample=quote_summary.excluded_quote_rows_sample,
            full_chain_health=depth_diag["full_chain_health"],
            atm_band_health=depth_diag["atm_band_health"],
            selected_leg_health="NOT_SELECTED_PRE_STRATEGY",
            missing_depth_row_count=depth_diag["missing_depth_row_count"],
            missing_depth_sample=depth_diag["missing_depth_sample"],
            invalid_spread_count=depth_diag["invalid_spread_count"],
            depth_status_by_side=depth_diag["depth_status_by_side"],
            atm_band_missing_depth_count=depth_diag["atm_band_missing_depth_count"],
            atm_band_invalid_spread_count=depth_diag["atm_band_invalid_spread_count"],
            selected_leg_missing_depth_count=quote_summary.fatal_quote_row_count,
            fatal=list(dict.fromkeys([f for f in fatal if f])),
            warnings=list(dict.fromkeys([w for w in warnings if w])),
        )

    def _annotate_quote_truth_rows(self, rows: List[Dict[str, Any]], quote_summary: Dict[str, Any]) -> None:
        by_key: Dict[tuple[Any, str], Dict[str, Any]] = {}
        for item in quote_summary.get("row_truth", []) or []:
            by_key[(item.get("strike"), str(item.get("side") or "").lower())] = item
        for row in rows or []:
            for side in ("ce", "pe"):
                truth = by_key.get((row.get("strike"), side), {})
                row[f"{side}_quote_truth_status"] = truth.get("status", "UNKNOWN")
                row[f"{side}_quote_truth_relevance"] = truth.get("relevance", "UNKNOWN")
                row[f"{side}_quote_truth_trade_blocking"] = bool(truth.get("trade_blocking"))
                row[f"{side}_quote_truth_excluded"] = bool(truth.get("excluded"))
                row[f"{side}_quote_truth_reason"] = truth.get("reason", "")
            row["quote_truth_status"] = quote_summary.get("quote_truth_status")
            row["data_truth_status"] = quote_summary.get("data_truth_status")
            row["trade_eligible_data_truth"] = quote_summary.get("trade_eligible_data_truth")

    def _emit_quote_truth_log(self, instrument: str, quote_summary: Dict[str, Any], status: str, approved: bool) -> None:
        payload = {
            "status": "OPTION_QUOTE_FRESHNESS_CLASSIFIED",
            "symbol": instrument.upper(),
            "total_rows": max(0, int(len(quote_summary.get("row_truth", []) or []) / 2)),
            "fresh_executable": quote_summary.get("fresh_executable_count", 0),
            "fresh_non_executable": quote_summary.get("fresh_non_executable_count", 0),
            "stale_selected": quote_summary.get("stale_selected_count", 0),
            "stale_non_selected": quote_summary.get("stale_non_selected_count", 0),
            "atm_candidate_retry_required": quote_summary.get("atm_candidate_retry_required_count", 0),
            "fatal_rows": quote_summary.get("fatal_quote_row_count", 0),
            "excluded_rows": quote_summary.get("excluded_non_selected_count", 0),
            "retry_attempts": quote_summary.get("quote_retry_count", 0),
            "retry_success": quote_summary.get("quote_retry_success_count", 0),
            "data_truth_status": status,
            "trade_eligible_data_truth": approved,
            "blocking_reason": quote_summary.get("blocking_reason", ""),
        }
        try:
            print(json.dumps(payload, ensure_ascii=False), flush=True)
            for item in (quote_summary.get("excluded_quote_rows_sample", []) or [])[:3]:
                print(json.dumps({
                    "status": "OPTION_QUOTE_ROW_EXCLUDED_NON_BLOCKING",
                    "symbol": instrument.upper(),
                    "tradingsymbol": item.get("tradingsymbol"),
                    "strike": item.get("strike"),
                    "side": item.get("side"),
                    "reason": item.get("reason"),
                    "action": item.get("action"),
                    "data_truth_status": status,
                    "trade_blocking": False,
                }, ensure_ascii=False), flush=True)
        except Exception:
            pass

    def _depth_diagnostics(self, rows: List[Dict[str, Any]], atm: float | None) -> Dict[str, Any]:
        missing_rows: List[Dict[str, Any]] = []
        invalid_spread_count = 0
        depth_status_by_side: Dict[str, int] = {}
        atm_band_missing = 0
        atm_band_invalid = 0
        atm_band_rows = self._atm_band_rows(rows, atm)
        atm_row_ids = {id(r) for r in atm_band_rows}

        for r in rows:
            row_missing = False
            row_invalid = False
            for side, label in (("ce", "CE"), ("pe", "PE")):
                status = str(r.get(f"{side}_depth_status") or ("OK" if self._side_has_bid_ask(r, side) else "MISSING")).upper()
                reason = str(r.get(f"{side}_missing_depth_reason") or "")
                depth_status_by_side[f"{label}_{status}"] = depth_status_by_side.get(f"{label}_{status}", 0) + 1
                if status == "INVALID":
                    invalid_spread_count += 1
                    row_invalid = True
                if status != "OK" or not self._side_has_bid_ask(r, side):
                    row_missing = True
                    missing_rows.append(self._missing_depth_sample_row(r, side, label, status, reason))
            if (row_missing or row_invalid) and id(r) in atm_row_ids:
                atm_band_missing += 1
            if row_invalid and id(r) in atm_row_ids:
                atm_band_invalid += 1

        missing_count = len({(m.get("strike"), m.get("side"), m.get("tradingsymbol")) for m in missing_rows})
        full_health = "OK" if missing_count == 0 and invalid_spread_count == 0 and bool(rows) else ("NO_CHAIN_DATA" if not rows else "PARTIAL")
        atm_health = "OK" if atm_band_rows and atm_band_missing == 0 and atm_band_invalid == 0 else ("NO_CHAIN_DATA" if not atm_band_rows else "PARTIAL")
        return {
            "missing_depth_row_count": missing_count,
            "missing_depth_sample": missing_rows[:10],
            "invalid_spread_count": invalid_spread_count,
            "depth_status_by_side": depth_status_by_side,
            "full_chain_health": full_health,
            "atm_band_health": atm_health,
            "atm_band_missing_depth_count": atm_band_missing,
            "atm_band_invalid_spread_count": atm_band_invalid,
        }

    def _atm_band_strikes_per_side(self) -> int:
        raw = self._get("option_chain.atm_band_strikes_per_side", min(2, self.required_depth_each_side))
        try:
            return max(0, int(raw))
        except Exception:
            return max(0, min(2, self.required_depth_each_side))

    def _atm_band_rows(self, rows: List[Dict[str, Any]], atm: float | None) -> List[Dict[str, Any]]:
        if not rows:
            return []
        if atm is None:
            return rows
        strikes = sorted({_f(r.get("strike"), 0.0) for r in rows if _f(r.get("strike"), 0.0) > 0})
        if not strikes:
            return rows
        if len(strikes) >= 2:
            diffs = [b - a for a, b in zip(strikes, strikes[1:]) if b > a]
            step = min(diffs) if diffs else 50.0
        else:
            step = 50.0
        band_width = step * self._atm_band_strikes_per_side()
        return [r for r in rows if abs(_f(r.get("strike"), 0.0) - float(atm)) <= band_width]

    def _missing_depth_sample_row(self, row: Dict[str, Any], side: str, side_label: str, status: str, reason: str) -> Dict[str, Any]:
        return {
            "tradingsymbol": row.get(f"{side}_tradingsymbol") or "",
            "strike": row.get("strike") or "",
            "side": side_label,
            "instrument_token": row.get(f"{side}_instrument_token") or "",
            "ltp_present": _f(row.get(f"{side}_ltp"), 0.0) > 0,
            "depth_buy_present": bool(row.get(f"{side}_depth_buy_present")),
            "depth_sell_present": bool(row.get(f"{side}_depth_sell_present")),
            "quote_timestamp": row.get(f"{side}_quote_timestamp") or row.get(f"{side}_quote_received_at") or "",
            "missing_reason": reason or ("INVALID_DEPTH" if status == "INVALID" else "BID_OR_ASK_MISSING"),
            "depth_status": status,
        }

    def _side_has_bid_ask(self, row: Dict[str, Any], side: str) -> bool:
        return _f(row.get(f"{side}_bid"), 0.0) > 0 and _f(row.get(f"{side}_ask"), 0.0) > 0

    def _has_bid_ask(self, row: Dict[str, Any]) -> bool:
        return self._side_has_bid_ask(row, "ce") and self._side_has_bid_ask(row, "pe") and str(row.get("ce_depth_status") or "OK").upper() == "OK" and str(row.get("pe_depth_status") or "OK").upper() == "OK"

    def _uses_fallback_iv(self, row: Dict[str, Any]) -> bool:
        return str(row.get("ce_iv_source") or "").upper() == "FALLBACK_CONFIG" or str(row.get("pe_iv_source") or "").upper() == "FALLBACK_CONFIG"

    def _has_live_greeks(self, row: Dict[str, Any]) -> bool:
        if self._uses_fallback_iv(row) and not self.allow_config_fallback_iv:
            return False
        return row.get("ce_iv") not in (None, "") and row.get("pe_iv") not in (None, "") and row.get("ce_delta") not in (None, "") and row.get("pe_delta") not in (None, "")

    def _row_status(self, row: Dict[str, Any]) -> str:
        if row.get("row_has_oi") and row.get("row_has_bid_ask") and row.get("row_has_greeks"):
            return "LIVE_FULL"
        if row.get("row_has_oi") or row.get("row_has_bid_ask") or row.get("row_has_greeks"):
            return "LIVE_PARTIAL"
        return "NO_CHAIN_DATA"

    def _atm_strike(self, rows: List[Dict[str, Any]], spot: float) -> float | None:
        strikes = [_f(r.get("strike"), 0) for r in rows if _f(r.get("strike"), 0) > 0]
        if not strikes:
            return None
        base = spot or sorted(strikes)[len(strikes) // 2]
        return min(strikes, key=lambda s: abs(s - base))

    def _max_pain(self, rows: List[Dict[str, Any]]) -> Any:
        strikes = [_f(r.get("strike"), 0.0) for r in rows if _f(r.get("strike"), 0.0)]
        if not strikes:
            return ""
        best, best_loss = None, None
        for s in strikes:
            loss = 0.0
            for r in rows:
                k = _f(r.get("strike"), 0.0)
                loss += max(0.0, s - k) * _f(r.get("ce_oi"), 0.0)
                loss += max(0.0, k - s) * _f(r.get("pe_oi"), 0.0)
            if best_loss is None or loss < best_loss:
                best, best_loss = s, loss
        return int(best) if best is not None and float(best).is_integer() else best

    def _atm_iv(self, rows: List[Dict[str, Any]], atm: float | None) -> Any:
        if atm is None:
            return ""
        vals: List[float] = []
        for r in rows:
            if _f(r.get("strike"), 0.0) == float(atm):
                vals.extend([_f(r.get("ce_iv"), 0.0), _f(r.get("pe_iv"), 0.0)])
        vals = [v for v in vals if v > 0]
        return round(sum(vals) / len(vals), 4) if vals else ""

    def _iv_percentile(self, atm_iv: Any) -> Any:
        # Without a sufficiently long historical IV distribution, expose a transparent
        # rank approximation rather than leaving the dashboard blank. Historical
        # percentile can replace this automatically when volatility_intelligence rows exist.
        v = _f(atm_iv, 0.0)
        if v <= 0:
            return ""
        return round(max(0.0, min(100.0, (v - 10.0) / 70.0 * 100.0)), 2)

    def _strongest(self, rows: List[Dict[str, Any]], field: str, *, below_atm: bool, atm: float | None) -> Any:
        pool = rows
        if atm is not None:
            pool = [r for r in rows if (_f(r.get("strike"), 0) <= atm if below_atm else _f(r.get("strike"), 0) >= atm)] or rows
        best = max(pool, key=lambda r: _f(r.get(field), 0.0), default={})
        strike = _f(best.get("strike"), 0.0)
        return int(strike) if strike and float(strike).is_integer() else strike or ""

    def _state_key(self, instrument: str, expiry: str, strike: float, typ: str) -> str:
        return f"{instrument.upper()}|{str(expiry)[:10]}|{float(strike):.2f}|{typ.upper()}"

    def _load_state(self) -> Dict[str, Dict[str, Any]]:
        try:
            if self.state_path.exists():
                loaded = json.loads(self.state_path.read_text(encoding="utf-8"))
                return loaded if isinstance(loaded, dict) else {}
        except Exception:
            return {}
        return {}

    def _save_state_from_rows(self, rows: List[Dict[str, Any]]) -> None:
        state = dict(self._previous_state)
        for r in rows:
            instrument = str(r.get("instrument") or r.get("underlying") or "").upper()
            expiry = str(r.get("expiry") or "")[:10]
            strike = _f(r.get("strike"), 0.0)
            for side in ("ce", "pe"):
                state[self._state_key(instrument, expiry, strike, side.upper())] = {
                    "oi": _f(r.get(f"{side}_oi"), 0.0),
                    "ltp": _f(r.get(f"{side}_ltp"), 0.0),
                    "timestamp": r.get("timestamp"),
                }
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            self.state_path.write_text(json.dumps(state, default=str, indent=2), encoding="utf-8")
        except Exception:
            pass
