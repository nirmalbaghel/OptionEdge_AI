from __future__ import annotations

import csv
import json
import math
import os
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, build_opener, HTTPCookieProcessor
import http.cookiejar


def _now() -> datetime:
    return datetime.now()


def _today() -> date:
    return date.today()


def _num(value: Any, default: float = 0.0) -> float:
    if value is None:
        return default
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if math.isnan(float(value)):
            return default
        return float(value)
    text = str(value).replace(',', '').replace('%', '').replace('₹', '').strip()
    if text in {'', '-', 'NA', 'N/A', 'None', 'null'}:
        return default
    try:
        return float(text)
    except Exception:
        return default


def _safe_str(value: Any) -> str:
    return '' if value is None else str(value).strip()


@dataclass
class SourceUpdateStatus:
    name: str
    status: str
    path: str = ''
    rows: int = 0
    message: str = ''
    source_url: str = ''
    updated_at: str = field(default_factory=lambda: _now().isoformat(timespec='seconds'))


@dataclass
class ExternalContextUpdateResult:
    status: str
    updated: bool
    skipped: bool = False
    reason: str = ''
    updated_at: str = field(default_factory=lambda: _now().isoformat(timespec='seconds'))
    sources: List[SourceUpdateStatus] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            'status': self.status,
            'updated': self.updated,
            'skipped': self.skipped,
            'reason': self.reason,
            'updated_at': self.updated_at,
            'sources': [s.__dict__ for s in self.sources],
        }


class _HttpClient:
    """Small standard-library HTTP client with NSE cookie bootstrap support."""

    def __init__(self, timeout_seconds: int = 12):
        self.timeout = int(timeout_seconds or 12)
        self.jar = http.cookiejar.CookieJar()
        self.opener = build_opener(HTTPCookieProcessor(self.jar))
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122 Safari/537.36',
            'Accept': 'application/json,text/csv,text/plain,*/*',
            'Accept-Language': 'en-US,en;q=0.9',
            'Connection': 'keep-alive',
        }
        self._nse_bootstrapped = False

    def bootstrap_nse(self) -> None:
        if self._nse_bootstrapped:
            return
        try:
            self.get_text('https://www.nseindia.com/', headers={'Accept': 'text/html,*/*'})
        except Exception:
            pass
        self._nse_bootstrapped = True

    def get_text(self, url: str, headers: Optional[Dict[str, str]] = None) -> str:
        h = dict(self.headers)
        if headers:
            h.update(headers)
        req = Request(url, headers=h, method='GET')
        with self.opener.open(req, timeout=self.timeout) as resp:
            return resp.read().decode('utf-8-sig', errors='replace')

    def get_json(self, url: str, headers: Optional[Dict[str, str]] = None) -> Any:
        return json.loads(self.get_text(url, headers=headers))


class ExternalContextAutoUpdater:
    """Auto-refreshes institutional/global context files used by OptionEdge_AI.

    The dashboard can display these files, but the actual trading engine also reads
    them through ProfessionalContextEngine. This updater is therefore called at
    startup and/or before dashboard refresh so the user does not have to update
    daily CSV files manually.

    Official NSE endpoints occasionally change or throttle. The updater is built
    as a resilient best-effort layer: it downloads what is available, writes a
    status JSON, and never overwrites the last good file with an empty file.
    """

    def __init__(self, settings: Any):
        self.settings = settings
        cfg = settings.get('auto_context_update', {}) if hasattr(settings, 'get') else {}
        self.cfg: Dict[str, Any] = cfg or {}
        self.enabled = bool(self.cfg.get('enabled', True))
        self.run_on_start = bool(self.cfg.get('run_on_start', True))
        self.run_before_cycle = bool(self.cfg.get('run_before_cycle', True))
        self.run_on_dashboard_refresh = bool(self.cfg.get('run_on_dashboard_refresh', False))
        self.min_interval = int(self.cfg.get('min_interval_minutes', 60))
        self.timeout = float(self.cfg.get('timeout_seconds', 2))
        self.lookback_days = int(self.cfg.get('lookback_days', 10))
        self.max_total_seconds = float(self.cfg.get('max_total_seconds', 12))
        self._deadline: float = 0.0
        self.fail_silently = bool(self.cfg.get('fail_silently', True))
        self.output_dir = Path(self.cfg.get('output_dir', settings.get('storage.csv.base_path', 'data/logs') if hasattr(settings, 'get') else 'data/logs'))
        self.config_dir = Path(self.cfg.get('config_mirror_dir', 'config'))
        self.status_path = Path(self.cfg.get('status_path', 'data/state/external_context_update_status.json'))
        self.http = _HttpClient(self.timeout)

        self.cash_path = Path(settings.get('institutional_activity.cash_path', str(self.config_dir / 'fii_dii_cash.csv')) if hasattr(settings, 'get') else str(self.config_dir / 'fii_dii_cash.csv'))
        self.deriv_path = Path(settings.get('institutional_activity.derivatives_path', str(self.config_dir / 'participant_derivatives.csv')) if hasattr(settings, 'get') else str(self.config_dir / 'participant_derivatives.csv'))
        self.global_path = Path(settings.get('global_context.us_market_path', str(self.config_dir / 'global_context.csv')) if hasattr(settings, 'get') else str(self.config_dir / 'global_context.csv'))
        self.events_path = Path(settings.get('news_events.manual_calendar_path', str(self.config_dir / 'manual_events.csv')) if hasattr(settings, 'get') else str(self.config_dir / 'manual_events.csv'))

    def refresh_if_due(self, force: bool = False, reason: str = 'scheduled') -> ExternalContextUpdateResult:
        if not self.enabled:
            return ExternalContextUpdateResult('DISABLED', False, True, 'auto_context_update.enabled=false')
        if not force and not self._due():
            last = self._read_status()
            return ExternalContextUpdateResult('SKIPPED_NOT_DUE', False, True, f'Last update still within {self.min_interval} minutes; reason={reason}', sources=self._status_sources(last))
        return self.refresh_now(reason=reason)

    def refresh_now(self, reason: str = 'manual') -> ExternalContextUpdateResult:
        sources: List[SourceUpdateStatus] = []
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.status_path.parent.mkdir(parents=True, exist_ok=True)
        started = time.time()
        self._deadline = started + max(3.0, self.max_total_seconds)
        try:
            self.http.bootstrap_nse()
            sources.append(self._update_fii_dii_cash())
            if time.time() - started < self.max_total_seconds:
                sources.append(self._update_participant_derivatives())
            else:
                sources.append(SourceUpdateStatus('participant_derivatives', 'SKIPPED_TIME_BUDGET', str(self.deriv_path), self._count_csv_rows(self.deriv_path), 'Skipped to keep trading startup/dashboard responsive'))
            if time.time() - started < self.max_total_seconds:
                sources.append(self._update_global_context())
            else:
                sources.append(SourceUpdateStatus('global_context', 'SKIPPED_TIME_BUDGET', str(self.global_path), self._count_csv_rows(self.global_path), 'Skipped to keep trading startup/dashboard responsive'))
            if time.time() - started < self.max_total_seconds:
                sources.append(self._update_manual_events())
            else:
                sources.append(SourceUpdateStatus('manual_events', 'SKIPPED_TIME_BUDGET', str(self.events_path), self._count_csv_rows(self.events_path), 'Skipped to keep trading startup/dashboard responsive'))
            ok = any(s.status in {'UPDATED', 'UNCHANGED_LAST_GOOD'} for s in sources)
            status = 'UPDATED' if any(s.status == 'UPDATED' for s in sources) else 'NO_NEW_DATA'
            result = ExternalContextUpdateResult(status, updated=ok, skipped=False, reason=reason, sources=sources)
        except Exception as exc:
            if not self.fail_silently:
                raise
            result = ExternalContextUpdateResult('ERROR', False, False, f'{type(exc).__name__}: {exc}', sources=sources)
        self._write_status(result)
        return result

    def _due(self) -> bool:
        status = self._read_status()
        ts = status.get('updated_at') or status.get('last_attempt_at')
        if not ts:
            return True
        try:
            last = datetime.fromisoformat(str(ts).replace('Z', '+00:00')).replace(tzinfo=None)
        except Exception:
            return True
        return (_now() - last) >= timedelta(minutes=max(1, self.min_interval))

    def _read_status(self) -> Dict[str, Any]:
        try:
            if self.status_path.exists():
                return json.loads(self.status_path.read_text(encoding='utf-8'))
        except Exception:
            return {}
        return {}

    def _write_status(self, result: ExternalContextUpdateResult) -> None:
        payload = result.to_dict()
        payload['last_attempt_at'] = _now().isoformat(timespec='seconds')
        self.status_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding='utf-8')

    def _status_sources(self, status: Dict[str, Any]) -> List[SourceUpdateStatus]:
        out: List[SourceUpdateStatus] = []
        for item in status.get('sources', []) or []:
            if isinstance(item, dict):
                out.append(SourceUpdateStatus(**{k: item.get(k) for k in SourceUpdateStatus.__dataclass_fields__.keys() if k in item}))
        return out

    # ------------------------ FII/DII cash ------------------------
    def _update_fii_dii_cash(self) -> SourceUpdateStatus:
        url = str(self.cfg.get('fii_dii_cash_url') or 'https://www.nseindia.com/api/fiidiiTradeReact')
        try:
            data = self.http.get_json(url, headers={'Referer': 'https://www.nseindia.com/reports/fii-dii'})
            rows = self._normalize_fii_dii_cash(data)
            if not rows:
                return self._last_good('fii_dii_cash', self.cash_path, 'NSE response had no FII/DII rows', url)
            self._write_rows_to_targets('fii_dii_cash.csv', self.cash_path, rows)
            return SourceUpdateStatus('fii_dii_cash', 'UPDATED', str(self.cash_path), len(rows), 'Auto-fetched NSE FII/DII cash data', url)
        except Exception as exc:
            return self._last_good('fii_dii_cash', self.cash_path, f'NSE fetch failed: {type(exc).__name__}: {exc}', url)

    def _normalize_fii_dii_cash(self, data: Any) -> List[Dict[str, Any]]:
        raw_rows: List[Dict[str, Any]] = []
        if isinstance(data, list):
            raw_rows = [r for r in data if isinstance(r, dict)]
        elif isinstance(data, dict):
            for key in ('data', 'rows', 'fiiDiiData', 'content'):
                if isinstance(data.get(key), list):
                    raw_rows = [r for r in data[key] if isinstance(r, dict)]
                    break
            if not raw_rows and data:
                raw_rows = [data]
        grouped: Dict[str, Dict[str, Any]] = {}
        for r in raw_rows:
            cat = _safe_str(r.get('category') or r.get('name') or r.get('type') or r.get('participant')).upper()
            dt = _safe_str(r.get('date') or r.get('tradeDate') or r.get('Date') or _today().isoformat())
            net = _num(r.get('netValue') or r.get('net') or r.get('net_value') or r.get('netBuySell') or r.get('Net Value'))
            buy = _num(r.get('buyValue') or r.get('buy') or r.get('grossPurchase') or r.get('Gross Purchase'))
            sell = _num(r.get('sellValue') or r.get('sell') or r.get('grossSales') or r.get('Gross Sales'))
            key = dt
            row = grouped.setdefault(key, {'date': dt, 'source': 'NSE_AUTO', 'updated_at': _now().isoformat(timespec='seconds')})
            if 'FII' in cat or 'FPI' in cat:
                row['fii_cash'] = net; row['fii_buy'] = buy; row['fii_sell'] = sell
            elif 'DII' in cat:
                row['dii_cash'] = net; row['dii_buy'] = buy; row['dii_sell'] = sell
        rows = list(grouped.values())
        for row in rows:
            row.setdefault('fii_cash', 0.0); row.setdefault('dii_cash', 0.0)
        return rows[-30:]

    # ------------------------ Participant derivatives ------------------------
    def _update_participant_derivatives(self) -> SourceUpdateStatus:
        configured = str(self.cfg.get('participant_derivatives_url') or '').strip()
        urls = [configured] if configured else self._participant_oi_candidate_urls()
        last_error = ''
        attempted: List[str] = []
        for url in urls:
            if not url or url in attempted:
                continue
            attempted.append(url)
            if self._deadline and time.time() >= self._deadline:
                last_error = 'time budget exhausted before all candidate archive dates were checked'
                break
            try:
                text = self.http.get_text(url, headers={'Referer': 'https://www.nseindia.com/all-reports-derivatives'})
                rows = self._normalize_participant_oi_csv(text, source_url=url)
                if rows:
                    self._write_rows_to_targets('participant_derivatives.csv', self.deriv_path, rows)
                    return SourceUpdateStatus('participant_derivatives', 'UPDATED', str(self.deriv_path), len(rows), 'Auto-fetched NSE participant-wise open interest using latest available archive date', url)
                last_error = f'Downloaded participant OI file but no usable rows found: {url}'
            except HTTPError as exc:
                last_error = f'HTTPError {exc.code} for {url}'
                continue
            except Exception as exc:
                last_error = f'{type(exc).__name__}: {exc} for {url}'
                continue
        attempted_sample = attempted[:5]
        msg = (
            f'Participant OI fetch failed after {len(attempted)} archive candidates. '
            f'Last error: {last_error}. Tried sample: {attempted_sample}. '
            'This context is optional; trading must not block on NSE archive 404.'
        )
        return self._last_good('participant_derivatives', self.deriv_path, msg, attempted[0] if attempted else '')

    def _participant_oi_candidate_urls(self) -> List[str]:
        urls: List[str] = []
        templates = []
        configured_tpl = str(self.cfg.get('participant_derivatives_url_template') or '').strip()
        if configured_tpl:
            templates.append(configured_tpl)
        templates.extend([
            'https://nsearchives.nseindia.com/content/nsccl/fao_participant_oi_{ddmmyyyy}.csv',
            'https://archives.nseindia.com/content/nsccl/fao_participant_oi_{ddmmyyyy}.csv',
        ])
        seen = set()
        for i in range(max(1, self.lookback_days)):
            d = _today() - timedelta(days=i)
            # NSE participant OI archive is published only for trading days.
            # Skip weekends to avoid wasting startup budget on predictable 404s.
            if d.weekday() >= 5:
                continue
            ddmmyyyy = d.strftime('%d%m%Y')
            yyyymmdd = d.strftime('%Y%m%d')
            for base_tpl in templates:
                try:
                    url = base_tpl.format(ddmmyyyy=ddmmyyyy, yyyymmdd=yyyymmdd, date=d.isoformat())
                except Exception:
                    continue
                if url not in seen:
                    seen.add(url)
                    urls.append(url)
        return urls

    def _normalize_participant_oi_csv(self, text: str, source_url: str = "") -> List[Dict[str, Any]]:
        # NSE files may contain leading notes before the real header.
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        header_idx = 0
        for i, ln in enumerate(lines):
            if 'Client Type' in ln or 'Participant' in ln or 'Future Index Long' in ln:
                header_idx = i
                break
        reader = csv.DictReader(lines[header_idx:])
        parsed = [r for r in reader if any(_safe_str(v) for v in r.values())]
        if not parsed:
            return []
        aggregate = {
            'date': _today().isoformat(),
            'source': 'NSE_AUTO_PARTICIPANT_OI',
            'source_url': source_url,
            'updated_at': _now().isoformat(timespec='seconds'),
            'fii_index_futures_net': 0.0,
            'fii_index_options_net': 0.0,
            'client_index_options_net': 0.0,
            'proprietary_index_options_net': 0.0,
        }
        participant_rows: List[Dict[str, Any]] = []
        for r in parsed:
            low = {str(k).strip().lower(): v for k, v in r.items() if k is not None}
            p = _safe_str(low.get('client type') or low.get('participant') or low.get('clienttype') or low.get('category')).upper()
            if not p or p in {'TOTAL', 'GRAND TOTAL'}:
                continue
            fut_net = _num(low.get('future index long') or low.get('index futures long')) - _num(low.get('future index short') or low.get('index futures short'))
            opt_net = (
                _num(low.get('option index call long') or low.get('index options call long'))
                + _num(low.get('option index put short') or low.get('index options put short'))
                - _num(low.get('option index call short') or low.get('index options call short'))
                - _num(low.get('option index put long') or low.get('index options put long'))
            )
            participant_rows.append({'participant': p, 'index_futures_net': fut_net, 'index_options_net': opt_net})
            if 'FII' in p or 'FPI' in p:
                aggregate['fii_index_futures_net'] += fut_net
                aggregate['fii_index_options_net'] += opt_net
            elif 'CLIENT' in p:
                aggregate['client_index_options_net'] += opt_net
            elif 'PRO' in p:
                aggregate['proprietary_index_options_net'] += opt_net
        aggregate['participant_rows_json'] = json.dumps(participant_rows, ensure_ascii=False)
        return [aggregate]

    # ------------------------ Global context ------------------------
    def _update_global_context(self) -> SourceUpdateStatus:
        cfg_symbols = self.cfg.get('global_yahoo_symbols') or {
            'US_MARKET': '^GSPC',
            'CRUDE_OIL': 'CL=F',
            'DOLLAR_INDEX': 'DX-Y.NYB',
            'BOND_YIELD': '^TNX',
            'INDIA_VIX': '^INDIAVIX',
            'GIFT_NIFTY': '^NSEI',
        }
        rows: List[Dict[str, Any]] = []
        for name, symbol in dict(cfg_symbols).items():
            if self._deadline and time.time() >= self._deadline:
                break
            row = self._fetch_yahoo_chart_row(str(name), str(symbol))
            if row:
                rows.append(row)
        if rows:
            self._write_rows_to_targets('global_context.csv', self.global_path, rows)
            return SourceUpdateStatus('global_context', 'UPDATED', str(self.global_path), len(rows), 'Auto-fetched global context from configured market symbols', 'query1.finance.yahoo.com')
        return self._last_good('global_context', self.global_path, 'No global context symbols could be fetched', 'query1.finance.yahoo.com')

    def _fetch_yahoo_chart_row(self, name: str, symbol: str) -> Dict[str, Any]:
        url = f'https://query1.finance.yahoo.com/v8/finance/chart/{quote(symbol)}?range=5d&interval=1d'
        try:
            data = self.http.get_json(url, headers={'Referer': 'https://finance.yahoo.com/'})
            result = (((data or {}).get('chart') or {}).get('result') or [None])[0]
            if not result:
                return {}
            closes = (((result.get('indicators') or {}).get('quote') or [{}])[0].get('close') or [])
            closes = [_num(c, None) for c in closes]
            closes = [c for c in closes if c is not None and c > 0]
            if not closes:
                return {}
            value = closes[-1]
            previous = closes[-2] if len(closes) >= 2 else value
            change_pct = ((value - previous) / previous) * 100 if previous else 0.0
            return {
                'date': _today().isoformat(),
                'name': name,
                'symbol': symbol,
                'value': round(value, 4),
                'previous': round(previous, 4),
                'change_pct': round(change_pct, 4),
                'source': 'YAHOO_AUTO',
                'updated_at': _now().isoformat(timespec='seconds'),
            }
        except Exception:
            return {}

    # ------------------------ Events ------------------------
    def _update_manual_events(self) -> SourceUpdateStatus:
        # Events are not universally available from a public free official API.
        # If a URL is configured, the updater downloads it. Otherwise it keeps the
        # last file and records source-not-configured so users are not forced into
        # daily manual editing, but the system also does not invent events.
        url = str(self.cfg.get('manual_events_url') or self.cfg.get('economic_calendar_url') or '').strip()
        if not url:
            return self._last_good('manual_events', self.events_path, 'No economic/manual-events URL configured; preserving last good events file', '')
        try:
            text = self.http.get_text(url)
            rows = self._normalize_events_csv(text)
            if not rows:
                return self._last_good('manual_events', self.events_path, 'Events source returned no usable rows', url)
            self._write_rows_to_targets('manual_events.csv', self.events_path, rows)
            return SourceUpdateStatus('manual_events', 'UPDATED', str(self.events_path), len(rows), 'Auto-downloaded configured event calendar', url)
        except Exception as exc:
            return self._last_good('manual_events', self.events_path, f'Events fetch failed: {type(exc).__name__}: {exc}', url)

    def _normalize_events_csv(self, text: str) -> List[Dict[str, Any]]:
        try:
            rows = list(csv.DictReader(text.splitlines()))
        except Exception:
            rows = []
        out: List[Dict[str, Any]] = []
        for r in rows:
            dt = _safe_str(r.get('date') or r.get('Date'))
            tm = _safe_str(r.get('time') or r.get('Time') or '09:15')
            title = _safe_str(r.get('title') or r.get('event') or r.get('name') or r.get('Event'))
            impact = _safe_str(r.get('impact') or r.get('Impact') or 'MEDIUM').upper()
            if dt and title:
                out.append({'date': dt, 'time': tm[:5], 'title': title, 'impact': impact, 'source': r.get('source') or 'AUTO_EVENTS_URL'})
        return out[-250:]

    # ------------------------ helpers ------------------------
    def _last_good(self, name: str, path: Path, message: str, url: str) -> SourceUpdateStatus:
        rows = self._count_csv_rows(path)
        status = 'UNCHANGED_LAST_GOOD' if rows else 'MISSING_NO_DATA'
        return SourceUpdateStatus(name, status, str(path), rows, message, url)

    def _count_csv_rows(self, path: Path) -> int:
        try:
            if not path.exists():
                return 0
            with path.open('r', encoding='utf-8-sig', newline='') as f:
                return max(0, sum(1 for _ in csv.DictReader(f)))
        except Exception:
            return 0

    def _write_rows_to_targets(self, filename: str, primary_path: Path, rows: List[Dict[str, Any]]) -> None:
        targets = [primary_path, self.output_dir / filename]
        # Keep config and data/logs mirrored even when the primary path is one of them.
        if primary_path != self.config_dir / filename:
            targets.append(self.config_dir / filename)
        seen: set[str] = set()
        for target in targets:
            key = str(target.resolve()) if target.is_absolute() else str(target)
            if key in seen:
                continue
            seen.add(key)
            self._write_csv(target, rows)

    def _write_csv(self, path: Path, rows: List[Dict[str, Any]]) -> None:
        if not rows:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        fields: List[str] = []
        for row in rows:
            for k in row.keys():
                if k not in fields:
                    fields.append(k)
        tmp = path.with_suffix(path.suffix + '.tmp')
        with tmp.open('w', encoding='utf-8', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
            writer.writeheader(); writer.writerows(rows)
        os.replace(tmp, path)
