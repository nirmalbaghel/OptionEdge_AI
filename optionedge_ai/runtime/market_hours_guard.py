from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, time as dtime
from typing import Any, Dict, Optional

try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover - Python <3.9 fallback not expected here
    ZoneInfo = None  # type: ignore


@dataclass(frozen=True)
class MarketSessionStatus:
    """Current market-session decision used by runtime, alerts and dashboard.

    Dashboard/reporting can remain available after hours, but live scanning and
    trade-decision cycles should be blocked when market-hours enforcement is on.
    """

    now: str
    timezone: str
    market_open_time: str
    market_close_time: str
    is_market_hours: bool
    is_before_open: bool
    is_after_close: bool
    trading_scan_allowed: bool
    dashboard_allowed: bool
    reason: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class MarketHoursGuard:
    """Strict IST-aware market-hours guard.

    Why this exists:
    - Continuous loop previously started at 17:00 and produced chart alerts from
      stale/cached candles.
    - The dashboard is allowed after-hours, but trading scans/alerts should be
      blocked unless the user explicitly allows after-market analysis.
    - Timezone must be explicit. Default is Asia/Kolkata for NSE/BSE trading.
    """

    def __init__(self, settings: Any) -> None:
        self.settings = settings
        self.cfg = settings.get("runtime", {}) or {}
        self.timezone = str(self.cfg.get("market_timezone", "Asia/Kolkata") or "Asia/Kolkata")
        self.market_open_time = str(self.cfg.get("market_open_time", "09:15") or "09:15")
        self.market_close_time = str(self.cfg.get("market_close_time", "15:30") or "15:30")
        self.enforce_market_hours = bool(self.cfg.get("enforce_market_hours", True))
        self.block_scans_outside_market_hours = bool(self.cfg.get("block_scans_outside_market_hours", True))
        self.stop_continuous_after_market_close = bool(self.cfg.get("stop_continuous_after_market_close", True))
        self.allow_after_market_analysis = bool(self.cfg.get("allow_after_market_analysis", False))
        self.allow_dashboard_after_hours = bool(self.cfg.get("allow_dashboard_after_hours", True))
        self.suppress_stale_candle_alerts = bool(self.cfg.get("suppress_stale_candle_alerts_after_close", True))

    def now(self) -> datetime:
        if ZoneInfo is None:
            return datetime.now()
        try:
            return datetime.now(ZoneInfo(self.timezone))
        except Exception:
            return datetime.now()

    def status(self, at: Optional[datetime] = None) -> MarketSessionStatus:
        now_dt = at or self.now()
        open_t = self._parse_time(self.market_open_time, dtime(9, 15))
        close_t = self._parse_time(self.market_close_time, dtime(15, 30))
        now_t = now_dt.time().replace(tzinfo=None)
        before = now_t < open_t
        after = now_t >= close_t
        in_hours = (not before) and (not after)

        if not self.enforce_market_hours:
            allowed = True
            reason = "MARKET_HOURS_ENFORCEMENT_DISABLED"
        elif in_hours:
            allowed = True
            reason = "MARKET_OPEN"
        elif self.allow_after_market_analysis and not self.block_scans_outside_market_hours:
            allowed = True
            reason = "AFTER_MARKET_ANALYSIS_ALLOWED"
        elif before:
            allowed = False
            reason = "BEFORE_MARKET_OPEN"
        else:
            allowed = False
            reason = "MARKET_CLOSED"

        dashboard_allowed = True if self.allow_dashboard_after_hours else in_hours
        return MarketSessionStatus(
            now=now_dt.isoformat(),
            timezone=self.timezone,
            market_open_time=self.market_open_time,
            market_close_time=self.market_close_time,
            is_market_hours=in_hours,
            is_before_open=before,
            is_after_close=after,
            trading_scan_allowed=allowed,
            dashboard_allowed=dashboard_allowed,
            reason=reason,
        )

    def should_start_continuous(self) -> MarketSessionStatus:
        """Return status used before the continuous loop starts."""
        return self.status()

    def should_run_cycle(self) -> MarketSessionStatus:
        """Return status used before every scan cycle."""
        return self.status()

    def should_stop_after_cycle(self) -> bool:
        st = self.status()
        return bool(self.stop_continuous_after_market_close and st.is_after_close and not st.trading_scan_allowed)

    def should_suppress_chart_alerts(self) -> bool:
        st = self.status()
        return bool(
            self.enforce_market_hours
            and self.suppress_stale_candle_alerts
            and not st.is_market_hours
            and not self.allow_after_market_analysis
        )

    @staticmethod
    def _parse_time(value: str, default: dtime) -> dtime:
        try:
            hh, mm = [int(x) for x in str(value).split(":")[:2]]
            return dtime(hh, mm)
        except Exception:
            return default
