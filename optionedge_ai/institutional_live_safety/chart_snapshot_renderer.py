from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List

from .models import first, safe_float


class ChartSnapshotRenderer:
    """Creates a lightweight SVG chart snapshot for Telegram/details.

    The renderer uses recent OHLC rows when available and never fabricates
    market prices. If no valid candles are available it produces an explanatory
    SVG. Dashboard summary refreshes may call this in read-only mode so they do
    not create files or block normal dashboard rendering.
    """

    def __init__(self, output_dir: str | Path = "data/reports/chart_snapshots"):
        self.output_dir = Path(output_dir)

    def render_svg(
        self,
        symbol: str,
        candles: Iterable[Dict[str, Any]],
        title: str = "Trade setup snapshot",
        *,
        persist: bool = True,
    ) -> Dict[str, Any]:
        rows = list(candles or [])[-80:]
        svg = self._svg(symbol, rows, title)
        if not persist:
            return {
                "status": "GENERATED_READ_ONLY",
                "symbol": symbol,
                "snapshot_path": "",
                "rows_used": len(rows),
                "mime_type": "image/svg+xml",
                "read_only_dashboard_refresh": True,
            }
        self.output_dir.mkdir(parents=True, exist_ok=True)
        path = self.output_dir / f"{symbol}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_snapshot.svg"
        path.write_text(svg, encoding="utf-8")
        return {
            "status": "CREATED",
            "symbol": symbol,
            "snapshot_path": str(path),
            "rows_used": len(rows),
            "mime_type": "image/svg+xml",
        }

    def _svg(self, symbol: str, rows: List[Dict[str, Any]], title: str) -> str:
        width, height = 900, 420
        if not rows:
            return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
<rect width="100%" height="100%" fill="#0f172a"/><text x="40" y="70" fill="#e2e8f0" font-size="26" font-family="Segoe UI">{self._esc(symbol)} Chart Snapshot</text><text x="40" y="130" fill="#94a3b8" font-size="18" font-family="Segoe UI">No OHLC candles available for this selected symbol/timeframe.</text><text x="40" y="170" fill="#94a3b8" font-size="16" font-family="Segoe UI">Fetch Kite historical data or wait for live candles before requesting chart snapshot.</text></svg>'''

        valid_rows: List[Dict[str, Any]] = []
        highs: List[float] = []
        lows: List[float] = []
        for row in rows:
            high = safe_float(first(row.get("high"), row.get("High"), default=None), None)
            low = safe_float(first(row.get("low"), row.get("Low"), default=None), None)
            if high is None or low is None:
                continue
            if high <= 0 or low <= 0:
                continue
            valid_rows.append(row)
            highs.append(high)
            lows.append(low)
        if not valid_rows or not highs or not lows:
            return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
<rect width="100%" height="100%" fill="#0f172a"/><text x="40" y="70" fill="#e2e8f0" font-size="26" font-family="Segoe UI">{self._esc(symbol)} Chart Snapshot</text><text x="40" y="130" fill="#94a3b8" font-size="18" font-family="Segoe UI">No valid OHLC candles available for this selected symbol/timeframe.</text><text x="40" y="170" fill="#94a3b8" font-size="16" font-family="Segoe UI">Dashboard refresh remains read-only; chart snapshots are generated only when explicitly requested.</text></svg>'''
        rows = valid_rows
        mx, mn = max(highs), min(lows)
        span = max(1.0, mx - mn)

        def y(v: float) -> float:
            return 350 - ((v - mn) / span) * 260

        step = 820 / max(1, len(rows))
        body = []
        for i, r in enumerate(rows):
            o = safe_float(first(r.get("open"), r.get("Open"), default=0))
            h = safe_float(first(r.get("high"), r.get("High"), default=0))
            l = safe_float(first(r.get("low"), r.get("Low"), default=0))
            c = safe_float(first(r.get("close"), r.get("Close"), default=0))
            x = 45 + i * step
            col = "#22c55e" if c >= o else "#ef4444"
            top = min(y(o), y(c))
            bh = max(2, abs(y(o) - y(c)))
            body.append(f'<line x1="{x:.1f}" y1="{y(h):.1f}" x2="{x:.1f}" y2="{y(l):.1f}" stroke="{col}" stroke-width="1.4"/>')
            body.append(f'<rect x="{x-step*.28:.1f}" y="{top:.1f}" width="{max(3, step*.55):.1f}" height="{bh:.1f}" fill="{col}" rx="1"/>')
        last = rows[-1]
        last_close = first(last.get("close"), last.get("Close"), default="")
        return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
<rect width="100%" height="100%" fill="#0f172a"/><text x="40" y="42" fill="#e2e8f0" font-size="24" font-family="Segoe UI">{self._esc(symbol)} - {self._esc(title)}</text><text x="40" y="68" fill="#94a3b8" font-size="14" font-family="Segoe UI">Rows: {len(rows)} | Last close: {self._esc(last_close)}</text><g>{''.join(body)}</g><line x1="40" y1="355" x2="870" y2="355" stroke="#334155"/><text x="40" y="392" fill="#94a3b8" font-size="13" font-family="Segoe UI">Snapshot generated by OptionEdge_AI dashboard context. Use as visual support only; execution still requires gates.</text></svg>'''

    def _esc(self, value: Any) -> str:
        return str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
