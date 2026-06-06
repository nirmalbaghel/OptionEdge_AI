from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from datetime import datetime, time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple


def _f(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, "", "None", "null"):
            return default
        return float(value)
    except Exception:
        return default


@dataclass
class HistoricalFetchResult:
    status: str
    instrument: str
    date: str
    data_type: str
    source: str = "KITE_HISTORICAL_DATA"
    file_path: str = ""
    rows: List[Dict[str, Any]] = field(default_factory=list)
    files: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    error: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return dict(self.__dict__)


class KiteHistoricalDataFetcher:
    """Runtime historical-data fetcher for dashboard replay pages.

    Design rule: no manual CSV dependency for normal dashboard use. When local
    replay data is missing, this fetcher downloads what Kite can provide at
    runtime, normalizes it, and stores it under data/historical so all replay
    engines consume a stable, auditable file.

    Kite historical_data provides candle OHLC/volume and OI for derivative
    instruments when requested. Historical bid/ask and Greeks are not supplied
    by Kite historical_data; this class marks bid/ask as conservative estimates
    and leaves IV/Greeks blank unless already present from another recorder.
    """

    INDEX_TOKENS = {
        "NIFTY": 256265,       # NSE:NIFTY 50 index token
        "NIFTY50": 256265,
        "BANKNIFTY": 260105,   # NSE:NIFTY BANK index token
        "NIFTYBANK": 260105,
    }
    INDEX_QUOTE_KEYS = {"NIFTY": "NSE:NIFTY 50", "BANKNIFTY": "NSE:NIFTY BANK"}

    def __init__(self, settings: Any | None = None, base_dir: str = "data/historical") -> None:
        self.settings = settings
        self.base_dir = Path(base_dir)
        self.option_dir = self.base_dir / "options"
        self._kite = None
        self._kite_error = ""

    @classmethod
    def from_settings(cls, settings: Any | None, base_dir: str = "data/historical") -> "KiteHistoricalDataFetcher":
        return cls(settings=settings, base_dir=base_dir)

    def available(self) -> bool:
        return self._get_kite() is not None

    def fetch_index_1m_candles(self, instrument: str, date_value: str) -> HistoricalFetchResult:
        inst = self._normalize_instrument(instrument)
        d = self._parse_date(date_value)
        if not d:
            return HistoricalFetchResult("ERROR", inst, str(date_value), "INDEX_1M", error="Invalid date. Use YYYY-MM-DD.")
        kite = self._get_kite()
        if kite is None:
            return HistoricalFetchResult("KITE_UNAVAILABLE", inst, d, "INDEX_1M", error=self._kite_error or "Kite client unavailable.")
        token, token_source, warnings = self._index_token(kite, inst)
        if not token:
            return HistoricalFetchResult("TOKEN_NOT_FOUND", inst, d, "INDEX_1M", warnings=warnings, error="Index instrument token not found.")
        try:
            rows = self._fetch_candles(kite, int(token), d, "minute", oi=False)
        except Exception as exc:
            return HistoricalFetchResult("FETCH_FAILED", inst, d, "INDEX_1M", warnings=warnings, error=repr(exc))
        if not rows:
            return HistoricalFetchResult("NO_DATA", inst, d, "INDEX_1M", warnings=warnings + ["Kite returned no 1-minute candles for selected symbol/date."], error="No historical candles returned by Kite.")
        # Primary dashboard/backtest input contract: selected symbol + selected date + matching 1m Kite CSV.
        # Keep the explicit _1m_kite suffix so the file is auditable and cannot be confused
        # with hand-edited/imported candles. A legacy alias is also written for older callers.
        path = self.base_dir / f"{inst}_{d}_1m_kite.csv"
        self._write_csv(path, rows, ["date", "open", "high", "low", "close", "volume"])
        legacy_path = self.base_dir / f"{inst}_{d}_1m.csv"
        if legacy_path != path:
            self._write_csv(legacy_path, rows, ["date", "open", "high", "low", "close", "volume"])
        manifest = self.base_dir / d / inst / f"{inst}_{d}_historical_fetch_manifest.json"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "status": "OK",
            "instrument": inst,
            "date": d,
            "token": token,
            "token_source": token_source,
            "rows": len(rows),
            "file": str(path),
            "legacy_file": str(legacy_path),
            "input_contract": "selected symbol + selected date + matching 1m Kite candle CSV",
            "required_columns": ["date", "open", "high", "low", "close", "volume"],
            "data_mode": "INDEX_CANDLE_REPLAY_AVAILABLE",
            "fetched_at": datetime.now().isoformat(timespec="seconds"),
        }
        manifest.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return HistoricalFetchResult("OK", inst, d, "INDEX_1M", file_path=str(path), rows=rows, files=[str(path), str(legacy_path), str(manifest)], warnings=warnings)

    def fetch_option_premiums(self, instrument: str, date_value: str, strike_window: int = 2) -> HistoricalFetchResult:
        inst = self._normalize_instrument(instrument)
        d = self._parse_date(date_value)
        if not d:
            return HistoricalFetchResult("ERROR", inst, str(date_value), "OPTION_PREMIUM_1M", error="Invalid date. Use YYYY-MM-DD.")
        kite = self._get_kite()
        if kite is None:
            return HistoricalFetchResult("KITE_UNAVAILABLE", inst, d, "OPTION_PREMIUM_1M", error=self._kite_error or "Kite client unavailable.")
        idx = self.fetch_index_1m_candles(inst, d)
        if idx.status != "OK" or not idx.rows:
            return HistoricalFetchResult("INDEX_DATA_REQUIRED", inst, d, "OPTION_PREMIUM_1M", warnings=idx.warnings, error=idx.error or "Index candles required before option premium fetch.")
        spot = _f(idx.rows[-1].get("close")) or _f(idx.rows[0].get("close"))
        contracts, contract_warnings = self._select_option_contracts(inst, d, spot, strike_window)
        if not contracts:
            return HistoricalFetchResult("CONTRACTS_NOT_FOUND", inst, d, "OPTION_PREMIUM_1M", warnings=contract_warnings, error="Option contracts not found in instrument master. Run --refresh-instruments with valid Kite credentials.")
        all_rows: List[Dict[str, Any]] = []
        files: List[str] = []
        warnings = contract_warnings + ["Historical bid/ask and Greeks are not provided by Kite historical_data; bid/ask are conservative spread estimates and Greeks are left blank."]
        for c in contracts:
            token = int(_f(c.get("instrument_token")))
            if token <= 0:
                continue
            try:
                candles = self._fetch_candles(kite, token, d, "minute", oi=True)
            except Exception as exc:
                warnings.append(f"Failed option premium fetch for {c.get('tradingsymbol')}: {exc!r}")
                continue
            for r in candles:
                close = _f(r.get("close"))
                spread = max(0.05, close * 0.004)
                row = {
                    "timestamp": r.get("date"),
                    "tradingsymbol": c.get("tradingsymbol"),
                    "strike": c.get("strike"),
                    "option_type": c.get("instrument_type"),
                    "open": r.get("open"),
                    "high": r.get("high"),
                    "low": r.get("low"),
                    "close": r.get("close"),
                    "bid": round(max(0.05, close - spread / 2), 2),
                    "ask": round(close + spread / 2, 2),
                    "oi": r.get("oi", ""),
                    "iv": "",
                    "delta": "",
                    "gamma": "",
                    "theta": "",
                    "vega": "",
                    "data_note": "KITE_HISTORICAL_OHLC_OI_WITH_ESTIMATED_BID_ASK",
                }
                all_rows.append(row)
        if not all_rows:
            return HistoricalFetchResult("NO_OPTION_DATA", inst, d, "OPTION_PREMIUM_1M", warnings=warnings, error="Kite returned no option premium candles for selected contracts.")
        self.option_dir.mkdir(parents=True, exist_ok=True)
        wide = self.option_dir / f"{inst}_{d}_option_premiums.csv"
        fields = ["timestamp", "tradingsymbol", "strike", "option_type", "open", "high", "low", "close", "bid", "ask", "oi", "iv", "delta", "gamma", "theta", "vega", "data_note"]
        self._write_csv(wide, all_rows, fields)
        files.append(str(wide))
        manifest = self.base_dir / d / inst / f"{inst}_{d}_option_premium_fetch_manifest.json"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text(json.dumps({"status":"OK","instrument":inst,"date":d,"contracts":len(contracts),"rows":len(all_rows),"file":str(wide),"warnings":warnings,"fetched_at":datetime.now().isoformat(timespec="seconds")}, indent=2), encoding="utf-8")
        files.append(str(manifest))
        return HistoricalFetchResult("OK", inst, d, "OPTION_PREMIUM_1M", file_path=str(wide), rows=all_rows, files=files, warnings=warnings)

    def _get_kite(self) -> Any | None:
        if self._kite is not None:
            return self._kite
        api_key = self._cfg("broker.api_key", "")
        access_token = self._cfg("broker.access_token", "")
        if not api_key or not access_token:
            self._kite_error = "Missing broker.api_key or broker.access_token. Set KITE_API_KEY and KITE_ACCESS_TOKEN."
            return None
        try:
            from kiteconnect import KiteConnect  # type: ignore
            kite = KiteConnect(api_key=api_key)
            kite.set_access_token(access_token)
            self._kite = kite
            return self._kite
        except Exception as exc:
            self._kite_error = repr(exc)
            return None

    def _index_token(self, kite: Any, instrument: str) -> Tuple[int, str, List[str]]:
        warnings: List[str] = []
        key = self.INDEX_QUOTE_KEYS.get(instrument)
        if key:
            try:
                quote = kite.quote([key]).get(key, {})
                token = int(quote.get("instrument_token") or 0)
                if token:
                    return token, f"quote:{key}", warnings
            except Exception as exc:
                warnings.append(f"Index quote token lookup failed: {exc!r}")
        token = self.INDEX_TOKENS.get(instrument, 0)
        if token:
            warnings.append("Used built-in NSE index token fallback because quote token lookup was unavailable.")
            return token, "built_in_index_token", warnings
        return 0, "NOT_FOUND", warnings

    def _fetch_candles(self, kite: Any, token: int, date_value: str, interval: str, oi: bool = False) -> List[Dict[str, Any]]:
        d = datetime.fromisoformat(date_value).date()
        from_dt = datetime.combine(d, time(9, 15))
        to_dt = datetime.combine(d, time(15, 30))
        candles = kite.historical_data(int(token), from_dt, to_dt, interval, continuous=False, oi=oi)
        rows: List[Dict[str, Any]] = []
        for c in candles or []:
            ts = c.get("date") or c.get("timestamp")
            rows.append({
                "date": ts.isoformat() if hasattr(ts, "isoformat") else str(ts),
                "open": _f(c.get("open")),
                "high": _f(c.get("high")),
                "low": _f(c.get("low")),
                "close": _f(c.get("close")),
                "volume": _f(c.get("volume")),
                **({"oi": _f(c.get("oi"))} if oi else {}),
            })
        rows.sort(key=lambda r: str(r.get("date")))
        return rows

    def _select_option_contracts(self, instrument: str, date_value: str, spot: float, strike_window: int) -> Tuple[List[Dict[str, Any]], List[str]]:
        warnings: List[str] = []
        path = Path(self._cfg("broker.instrument_cache_path", "data/instruments/kite_instruments.csv"))
        if not path.exists():
            return [], [f"Instrument master not found at {path}."]
        rows: List[Dict[str, Any]] = []
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                if str(r.get("exchange", "")).upper() != "NFO":
                    continue
                if str(r.get("instrument_type", "")).upper() not in {"CE", "PE"}:
                    continue
                name_blob = " ".join(str(r.get(k, "")) for k in ("name", "segment", "tradingsymbol")).upper()
                if instrument == "BANKNIFTY":
                    if "BANKNIFTY" not in name_blob:
                        continue
                elif instrument == "NIFTY":
                    if "BANKNIFTY" in name_blob or "NIFTY" not in name_blob:
                        continue
                rows.append(r)
        if not rows:
            return [], ["No matching option contracts found in instrument master."]
        selected_date = datetime.fromisoformat(date_value).date()
        expiries = sorted({str(r.get("expiry", ""))[:10] for r in rows if str(r.get("expiry", ""))[:10] >= selected_date.isoformat()})
        if not expiries:
            expiries = sorted({str(r.get("expiry", ""))[:10] for r in rows if str(r.get("expiry", ""))[:10]})
        expiry = expiries[0] if expiries else ""
        pool = [r for r in rows if str(r.get("expiry", ""))[:10] == expiry]
        strikes = sorted({_f(r.get("strike")) for r in pool if _f(r.get("strike")) > 0})
        if not strikes:
            return [], ["No valid strikes found for selected expiry."]
        atm = min(strikes, key=lambda s: abs(s - spot))
        step = self._infer_step(strikes)
        selected = {s for s in strikes if abs(s - atm) <= step * max(0, int(strike_window))}
        contracts = [r for r in pool if _f(r.get("strike")) in selected and str(r.get("instrument_type", "")).upper() in {"CE", "PE"}]
        contracts.sort(key=lambda r: (_f(r.get("strike")), str(r.get("instrument_type"))))
        warnings.append(f"Fetched option premium candles for nearest expiry {expiry}, ATM reference {atm}, strike window {strike_window}.")
        return contracts, warnings

    def _infer_step(self, strikes: List[float]) -> float:
        diffs = [b - a for a, b in zip(strikes, strikes[1:]) if b > a]
        return min(diffs) if diffs else 50.0

    def _write_csv(self, path: Path, rows: Iterable[Dict[str, Any]], fields: List[str]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="") as fh:
            wr = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
            wr.writeheader()
            for r in rows:
                wr.writerow({k: r.get(k, "") for k in fields})

    def _cfg(self, dotted: str, default: Any = None) -> Any:
        if self.settings is not None and hasattr(self.settings, "get"):
            return self.settings.get(dotted, default)
        return default

    def _parse_date(self, value: Any) -> str:
        try:
            return datetime.fromisoformat(str(value)[:10]).date().isoformat()
        except Exception:
            return ""

    def _normalize_instrument(self, value: Any) -> str:
        s = str(value or "NIFTY").upper().replace(" ", "")
        if s in {"NIFTYBANK", "BANKNIFTY"}:
            return "BANKNIFTY"
        return "NIFTY"
