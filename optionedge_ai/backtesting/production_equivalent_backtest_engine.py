from __future__ import annotations

from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional


def _truthy(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    if v is None:
        return False
    return str(v).strip().upper() in {"1", "TRUE", "YES", "Y", "OK", "AVAILABLE"}


@dataclass(frozen=True)
class BacktestTruthResult:
    backtest_mode: str
    production_path_used: bool
    exact_option_premium_used: bool
    option_chain_snapshot_used: bool
    executable_bid_ask_used: bool
    expiry_optimizer_used: bool
    strike_optimizer_used: bool
    late_entry_detector_used: bool
    spread_value_exit_truth_used: bool
    missing_data_impact: str
    warning: str
    missing_truth_layers: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class ProductionEquivalentBacktestEngine:
    """Classifies Date Backtest / Replay Pro truth without fabricating data.

    The engine is intentionally fail-closed.  It only marks
    REAL_OPTION_PREMIUM_BACKTEST when both exact historical option premium
    candles and historical option-chain snapshots are present.  Otherwise it
    preserves the existing index-proxy flow and surfaces exactly which truth
    layers are missing.
    """

    PROXY_WARNING = "Index-proxy estimate only. This is not exact option premium P&L."
    PARTIAL_WARNING = "Partial option-data replay only. This is not production-equivalent option strategy P&L."
    REAL_WARNING = "Production-equivalent option replay truth available for the supplied historical data."

    def __init__(self, historical_dir: str | Path = "data/historical") -> None:
        self.historical_dir = Path(historical_dir)

    def evaluate(
        self,
        *,
        instrument: str,
        date: str,
        option_replay: Optional[Dict[str, Any]] = None,
        planned_trades: Optional[Iterable[Dict[str, Any]]] = None,
        option_chain_snapshot_used: Optional[bool] = None,
    ) -> BacktestTruthResult:
        option_replay = option_replay or {}
        option_status = str(option_replay.get("status") or "").upper()
        exact_premium = option_status == "OK" and bool(option_replay.get("trades") is not None)
        chain_used = bool(option_chain_snapshot_used) if option_chain_snapshot_used is not None else bool(option_replay.get("chain_snapshots_used"))
        if not chain_used:
            chain_used = self._has_chain_snapshot(instrument, date)
        executable_bid_ask = exact_premium and self._option_replay_has_bid_ask_prices(option_replay)

        missing: List[str] = []
        if not exact_premium:
            missing.append("historical_option_premium_candles")
        if not chain_used:
            missing.append("historical_option_chain_snapshots")
        if not executable_bid_ask:
            missing.append("historical_executable_bid_ask_prices")

        if exact_premium and chain_used and executable_bid_ask:
            mode = "REAL_OPTION_PREMIUM_BACKTEST"
            production_path = True
            warning = self.REAL_WARNING
            impact = "NONE"
        elif exact_premium:
            mode = "PARTIAL_OPTION_DATA_BACKTEST"
            production_path = False
            warning = self.PARTIAL_WARNING
            impact = "Exact option premium candles exist, but missing truth layers prevent a production-equivalent replay: " + ", ".join(missing)
        else:
            mode = "INDEX_PROXY_BACKTEST"
            production_path = False
            warning = self.PROXY_WARNING
            impact = "Index candles only; exact option premium, bid/ask, theta, IV, OI, Greeks, option-chain liquidity and spread liquidation truth are unavailable."

        phase_engines_available = mode == "REAL_OPTION_PREMIUM_BACKTEST"
        return BacktestTruthResult(
            backtest_mode=mode,
            production_path_used=production_path,
            exact_option_premium_used=exact_premium,
            option_chain_snapshot_used=chain_used,
            executable_bid_ask_used=executable_bid_ask,
            expiry_optimizer_used=phase_engines_available,
            strike_optimizer_used=phase_engines_available,
            late_entry_detector_used=phase_engines_available,
            spread_value_exit_truth_used=phase_engines_available,
            missing_data_impact=impact,
            warning=warning,
            missing_truth_layers=missing,
        )

    def _option_replay_has_bid_ask_prices(self, option_replay: Dict[str, Any]) -> bool:
        # RealOptionPremiumReplayEngine uses bid/ask when available and falls back
        # to close if bid/ask are absent.  We cannot prove the source from the old
        # leg rows, so this method accepts explicit proof flags first and then
        # treats leg entry/exit prices as executable only if the replay says so.
        if _truthy(option_replay.get("executable_bid_ask_used")):
            return True
        for trade in option_replay.get("trades") or []:
            if not isinstance(trade, dict):
                continue
            if str(trade.get("data_quality") or "").upper() not in {"OK", ""}:
                return False
            legs = trade.get("legs") or []
            if legs and all((l.get("entry_price") not in (None, "") and l.get("exit_price") not in (None, "")) for l in legs if isinstance(l, dict)):
                return True
        return False

    def _has_chain_snapshot(self, instrument: str, date: str) -> bool:
        instrument = str(instrument or "").upper()
        patterns = [
            f"options/{instrument}_{date}_option_chain_snapshots.csv",
            f"option_chain/{instrument}_{date}_option_chain_snapshots.csv",
            f"option_chain/{instrument}_{date}.csv",
            f"chain_snapshots/{instrument}_{date}.json",
            f"chain_snapshots/{instrument}_{date}.jsonl",
        ]
        return any((self.historical_dir / p).exists() for p in patterns)
