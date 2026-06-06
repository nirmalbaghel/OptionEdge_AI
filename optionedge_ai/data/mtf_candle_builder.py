from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Dict, Iterable, List, Mapping, Optional


@dataclass(frozen=True)
class CandleQualityReport:
    timeframe: str
    input_count: int
    output_count: int
    approved: bool
    warnings: List[str]


class MTFCandleBuilder:
    """Build deterministic multi-timeframe candles from lower-timeframe candles/ticks.

    The live snapshot provider normally fetches Kite historical candles directly per
    interval. This builder exists for replay mode, WebSocket aggregation, and broker
    failover paths where only 1-minute candles or tick-normalized bars are available.

    Input rows are plain dicts with at least open/high/low/close and an optional
    date/timestamp key. The builder never fabricates prices; invalid rows are skipped
    and reported through the quality report.
    """

    SUPPORTED_MINUTES = {1, 3, 5, 10, 15, 30, 60}

    def build_from_1m(
        self,
        candles: Iterable[Mapping[str, Any]],
        timeframes: Iterable[str] = ("1m", "3m", "5m", "15m", "30m"),
        max_candles: Optional[int] = None,
    ) -> Dict[str, List[Dict[str, Any]]]:
        normalized = [c for c in (self._normalize(row) for row in candles) if c is not None]
        normalized.sort(key=lambda x: x["timestamp"])
        if max_candles and max_candles > 0:
            normalized = normalized[-max_candles:]
        out: Dict[str, List[Dict[str, Any]]] = {}
        for tf in timeframes:
            minutes = self._parse_timeframe(tf)
            if minutes == 1:
                out[tf] = [self._public(row) for row in normalized]
            else:
                out[tf] = self._resample(normalized, minutes)
        return out

    def quality(self, mtf: Mapping[str, List[Mapping[str, Any]]], min_candles: int = 20) -> List[CandleQualityReport]:
        reports: List[CandleQualityReport] = []
        for tf, candles in mtf.items():
            warnings: List[str] = []
            count = len(candles or [])
            if count < min_candles:
                warnings.append(f"{tf} has only {count} candles; required {min_candles}")
            bad = 0
            for c in candles or []:
                try:
                    if float(c.get("high", 0)) < float(c.get("low", 0)):
                        bad += 1
                    if float(c.get("close", 0)) <= 0:
                        bad += 1
                except Exception:
                    bad += 1
            if bad:
                warnings.append(f"{bad} malformed candles detected")
            reports.append(CandleQualityReport(tf, count, count, not warnings, warnings))
        return reports

    def _resample(self, rows: List[Dict[str, Any]], minutes: int) -> List[Dict[str, Any]]:
        buckets: "OrderedDict[datetime, List[Dict[str, Any]]]" = OrderedDict()
        for row in rows:
            bucket = self._bucket_start(row["timestamp"], minutes)
            buckets.setdefault(bucket, []).append(row)
        out: List[Dict[str, Any]] = []
        for bucket, parts in buckets.items():
            parts.sort(key=lambda x: x["timestamp"])
            out.append({
                "date": bucket.isoformat(),
                "open": parts[0]["open"],
                "high": max(p["high"] for p in parts),
                "low": min(p["low"] for p in parts),
                "close": parts[-1]["close"],
                "volume": sum(p.get("volume", 0.0) for p in parts),
                "source_count": len(parts),
            })
        return out

    def _normalize(self, row: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
        try:
            ts_raw = row.get("date") or row.get("timestamp") or row.get("time")
            ts = self._parse_datetime(ts_raw)
            o = float(row.get("open"))
            h = float(row.get("high"))
            l = float(row.get("low"))
            c = float(row.get("close"))
            v = float(row.get("volume") or 0.0)
            if min(o, h, l, c) <= 0 or h < l:
                return None
            return {"timestamp": ts, "open": o, "high": h, "low": l, "close": c, "volume": v}
        except Exception:
            return None

    def _public(self, row: Mapping[str, Any]) -> Dict[str, Any]:
        return {
            "date": row["timestamp"].isoformat() if isinstance(row.get("timestamp"), datetime) else str(row.get("date", "")),
            "open": float(row["open"]),
            "high": float(row["high"]),
            "low": float(row["low"]),
            "close": float(row["close"]),
            "volume": float(row.get("volume", 0.0)),
        }

    def _parse_timeframe(self, tf: str) -> int:
        value = str(tf).lower().strip().replace("minute", "m").replace("min", "m")
        if value in {"1h", "60m"}:
            return 60
        if value.endswith("m"):
            minutes = int(value[:-1])
        else:
            minutes = int(value)
        if minutes not in self.SUPPORTED_MINUTES:
            raise ValueError(f"Unsupported intraday timeframe: {tf}")
        return minutes

    def _parse_datetime(self, value: Any) -> datetime:
        if isinstance(value, datetime):
            return value.replace(tzinfo=None)
        if value is None:
            raise ValueError("Missing candle timestamp")
        text = str(value).replace("Z", "+00:00")
        parsed = datetime.fromisoformat(text)
        return parsed.replace(tzinfo=None)

    def _bucket_start(self, ts: datetime, minutes: int) -> datetime:
        midnight = ts.replace(hour=0, minute=0, second=0, microsecond=0)
        elapsed = int((ts - midnight).total_seconds() // 60)
        bucket_minute = (elapsed // minutes) * minutes
        return midnight + timedelta(minutes=bucket_minute)
