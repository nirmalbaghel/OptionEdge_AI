from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List

from optionedge_ai.core.quote_truth_status import DataTruthStatus, QuoteTruthStatus


def _float(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, "", "None", "null", "—"):
            return default
        return float(value)
    except Exception:
        return default


@dataclass(frozen=True)
class QuoteRowTruth:
    strike: Any
    side: str
    tradingsymbol: str
    instrument_token: Any
    status: str
    relevance: str
    trade_blocking: bool
    excluded: bool
    age_seconds: float
    bid_present: bool
    ask_present: bool
    bid_qty: int
    ask_qty: int
    spread: float | None
    reason: str
    action: str
    timestamp_source: str = ""
    quote_timestamp: str = ""
    quote_received_at: str = ""
    exchange_timestamp: str = ""
    last_trade_time: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class QuoteTruthSummary:
    data_truth_status: str
    quote_truth_status: str
    selected_leg_truth_status: str
    non_selected_row_truth_status: str
    trade_eligible_data_truth: bool
    stale_selected_count: int = 0
    stale_non_selected_count: int = 0
    excluded_non_selected_count: int = 0
    fatal_quote_row_count: int = 0
    quote_retry_count: int = 0
    quote_retry_success_count: int = 0
    fresh_executable_count: int = 0
    fresh_non_executable_count: int = 0
    atm_candidate_retry_required_count: int = 0
    blocking_layer: str = ""
    blocking_reason: str = ""
    stale_quote_diagnostics_sample: List[Dict[str, Any]] = field(default_factory=list)
    excluded_quote_rows_sample: List[Dict[str, Any]] = field(default_factory=list)
    row_truth: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class OptionQuoteFreshnessClassifier:
    """Dependency-light selected/candidate/non-selected quote truth classifier.

    This class intentionally lives below the live snapshot provider and decision
    pipeline.  It must not import dashboard, app orchestrator, broker, or alert
    modules because quote truth is used in both PAPER and LIVE paths.
    """

    def __init__(
        self,
        *,
        selected_max_age_seconds: float = 5.0,
        non_selected_max_age_seconds: float = 30.0,
        require_selected_bid_ask: bool = True,
        require_selected_bid_ask_quantity: bool = True,
    ) -> None:
        self.selected_max_age_seconds = float(selected_max_age_seconds or 5.0)
        self.non_selected_max_age_seconds = float(non_selected_max_age_seconds or 30.0)
        self.require_selected_bid_ask = bool(require_selected_bid_ask)
        self.require_selected_bid_ask_quantity = bool(require_selected_bid_ask_quantity)

    def classify(self, *, rows: List[Dict[str, Any]], atm: float | None, atm_band_strikes_per_side: int = 2) -> QuoteTruthSummary:
        if not rows:
            return QuoteTruthSummary(
                data_truth_status=DataTruthStatus.NO_CHAIN_DATA.value,
                quote_truth_status=QuoteTruthStatus.MISSING_QUOTE_FATAL.value,
                selected_leg_truth_status=QuoteTruthStatus.SELECTED_LEG_EXECUTABLE_BLOCKED.value,
                non_selected_row_truth_status="NO_ROWS",
                trade_eligible_data_truth=False,
                fatal_quote_row_count=1,
                blocking_layer="OPTION_CHAIN_QUOTE_TRUTH",
                blocking_reason="No live option-chain rows available",
            )

        required_ids = {id(r) for r in self._atm_band_rows(rows, atm, atm_band_strikes_per_side)}
        row_truth: List[QuoteRowTruth] = []
        for row in rows:
            relevance = "ATM_CANDIDATE" if id(row) in required_ids else "NON_SELECTED"
            for side in ("ce", "pe"):
                row_truth.append(self._classify_side(row, side, relevance))

        fatal_rows = [r for r in row_truth if r.trade_blocking]
        stale_selected = [r for r in row_truth if r.relevance == "ATM_CANDIDATE" and r.status in {QuoteTruthStatus.ATM_CANDIDATE_RETRY_REQUIRED.value, QuoteTruthStatus.ATM_CANDIDATE_FATAL.value, QuoteTruthStatus.STALE_SELECTED_FATAL.value}]
        stale_non_selected = [r for r in row_truth if r.status == QuoteTruthStatus.STALE_BUT_NON_SELECTED.value]
        excluded_non_selected = [r for r in row_truth if r.excluded and r.relevance == "NON_SELECTED"]
        fresh_exec = [r for r in row_truth if r.status in {QuoteTruthStatus.FRESH_EXECUTABLE.value, QuoteTruthStatus.SELECTED_LEG_EXECUTABLE_OK.value}]
        fresh_non_exec = [r for r in row_truth if r.status == QuoteTruthStatus.FRESH_NON_EXECUTABLE.value]
        atm_retry = [r for r in row_truth if r.status == QuoteTruthStatus.ATM_CANDIDATE_RETRY_REQUIRED.value]

        if fatal_rows:
            status = DataTruthStatus.LIVE_PARTIAL_EXECUTION_BLOCKED.value
            quote_status = QuoteTruthStatus.SELECTED_LEG_EXECUTABLE_BLOCKED.value
            selected_status = QuoteTruthStatus.SELECTED_LEG_EXECUTABLE_BLOCKED.value
            blocking_layer = "SELECTED_LEG_QUOTE_TRUTH"
            blocking_reason = "; ".join(dict.fromkeys([r.reason for r in fatal_rows if r.reason]))
            trade_eligible = False
        elif excluded_non_selected or stale_non_selected:
            status = DataTruthStatus.LIVE_DEGRADED_NON_EXECUTABLE.value
            quote_status = QuoteTruthStatus.NON_SELECTED_ROW_EXCLUDED.value
            selected_status = QuoteTruthStatus.SELECTED_LEG_EXECUTABLE_OK.value
            blocking_layer = ""
            blocking_reason = ""
            trade_eligible = True
        else:
            status = DataTruthStatus.LIVE_FULL.value
            quote_status = QuoteTruthStatus.SELECTED_LEG_EXECUTABLE_OK.value
            selected_status = QuoteTruthStatus.SELECTED_LEG_EXECUTABLE_OK.value
            blocking_layer = ""
            blocking_reason = ""
            trade_eligible = True

        sample_stale = [r.to_dict() for r in (stale_selected + stale_non_selected)[:10]]
        sample_excluded = [r.to_dict() for r in excluded_non_selected[:10]]
        return QuoteTruthSummary(
            data_truth_status=status,
            quote_truth_status=quote_status,
            selected_leg_truth_status=selected_status,
            non_selected_row_truth_status=("DEGRADED_EXCLUDED" if excluded_non_selected else "OK"),
            trade_eligible_data_truth=trade_eligible,
            stale_selected_count=len(stale_selected),
            stale_non_selected_count=len(stale_non_selected),
            excluded_non_selected_count=len(excluded_non_selected),
            fatal_quote_row_count=len(fatal_rows),
            quote_retry_count=len(atm_retry),
            quote_retry_success_count=0,
            fresh_executable_count=len(fresh_exec),
            fresh_non_executable_count=len(fresh_non_exec),
            atm_candidate_retry_required_count=len(atm_retry),
            blocking_layer=blocking_layer,
            blocking_reason=blocking_reason,
            stale_quote_diagnostics_sample=sample_stale,
            excluded_quote_rows_sample=sample_excluded,
            row_truth=[r.to_dict() for r in row_truth],
        )

    def _classify_side(self, row: Dict[str, Any], side: str, relevance: str) -> QuoteRowTruth:
        age = _float(row.get(f"{side}_quote_freshness"), 999999.0)
        bid = _float(row.get(f"{side}_bid"), 0.0)
        ask = _float(row.get(f"{side}_ask"), 0.0)
        bid_qty = int(_float(row.get(f"{side}_bid_qty"), _float(row.get(f"{side}_buy_quantity"), 0.0)))
        ask_qty = int(_float(row.get(f"{side}_ask_qty"), _float(row.get(f"{side}_sell_quantity"), 0.0)))
        quote_missing = bool(row.get(f"{side}_quote_missing"))
        depth_status = str(row.get(f"{side}_depth_status") or "OK").upper()
        bid_present = bid > 0
        ask_present = ask > 0
        spread = round(ask - bid, 4) if bid_present and ask_present else None
        has_qty = bid_qty > 0 and ask_qty > 0
        ts_source = str(row.get(f"{side}_quote_timestamp_source") or "")
        max_age = self.selected_max_age_seconds if relevance == "ATM_CANDIDATE" else self.non_selected_max_age_seconds
        stale = quote_missing or age > max_age
        missing_bid_ask = (not bid_present) or (not ask_present) or depth_status not in {"OK", "LIVE_FULL"}
        missing_qty = self.require_selected_bid_ask_quantity and not has_qty

        status: str
        trade_blocking = False
        excluded = False
        action = "ALLOW"
        reason = "OK"
        if relevance == "ATM_CANDIDATE":
            if quote_missing:
                status = QuoteTruthStatus.MISSING_QUOTE_FATAL.value
                trade_blocking = True
                action = "BLOCK_TRADE"
                reason = "Required ATM/candidate quote missing"
            elif age > self.selected_max_age_seconds:
                status = QuoteTruthStatus.ATM_CANDIDATE_FATAL.value
                trade_blocking = True
                action = "BLOCK_TRADE"
                reason = f"Required ATM/candidate quote stale: {age:.1f}s > {self.selected_max_age_seconds:.1f}s"
            elif self.require_selected_bid_ask and missing_bid_ask:
                status = QuoteTruthStatus.MISSING_BID_ASK_FATAL.value
                trade_blocking = True
                action = "BLOCK_TRADE"
                reason = "Required ATM/candidate bid/ask missing or invalid"
            elif missing_qty:
                status = QuoteTruthStatus.MISSING_BID_ASK_FATAL.value
                trade_blocking = True
                action = "BLOCK_TRADE"
                reason = "Required ATM/candidate bid/ask quantity missing"
            else:
                status = QuoteTruthStatus.SELECTED_LEG_EXECUTABLE_OK.value
        else:
            if stale:
                status = QuoteTruthStatus.STALE_BUT_NON_SELECTED.value
                excluded = True
                action = "EXCLUDE_ROW_CONTINUE_SCAN"
                reason = "STALE_BUT_NON_SELECTED"
            elif missing_bid_ask:
                status = QuoteTruthStatus.ILLQUID_NON_SELECTED_EXCLUDED.value
                excluded = True
                action = "EXCLUDE_ROW_CONTINUE_SCAN"
                reason = "NON_SELECTED_BID_ASK_MISSING_OR_INVALID"
            else:
                status = QuoteTruthStatus.FRESH_NON_EXECUTABLE.value

        return QuoteRowTruth(
            strike=row.get("strike"),
            side=side.upper(),
            tradingsymbol=str(row.get(f"{side}_tradingsymbol") or ""),
            instrument_token=row.get(f"{side}_instrument_token"),
            status=status,
            relevance=relevance,
            trade_blocking=trade_blocking,
            excluded=excluded,
            age_seconds=round(age, 3) if age < 999999.0 else age,
            bid_present=bid_present,
            ask_present=ask_present,
            bid_qty=bid_qty,
            ask_qty=ask_qty,
            spread=spread,
            reason=reason,
            action=action,
            timestamp_source=ts_source,
            quote_timestamp=str(row.get(f"{side}_quote_timestamp") or ""),
            quote_received_at=str(row.get(f"{side}_quote_received_at") or ""),
            exchange_timestamp=str(row.get(f"{side}_exchange_timestamp") or ""),
            last_trade_time=str(row.get(f"{side}_last_trade_time") or ""),
        )

    def _atm_band_rows(self, rows: List[Dict[str, Any]], atm: float | None, strikes_per_side: int) -> List[Dict[str, Any]]:
        if not rows:
            return []
        if atm is None:
            return rows
        strikes = sorted({_float(r.get("strike"), 0.0) for r in rows if _float(r.get("strike"), 0.0) > 0})
        if not strikes:
            return rows
        diffs = [b - a for a, b in zip(strikes, strikes[1:]) if b > a]
        step = min(diffs) if diffs else 50.0
        band_width = step * max(0, int(strikes_per_side or 0))
        return [r for r in rows if abs(_float(r.get("strike"), 0.0) - float(atm)) <= band_width]
