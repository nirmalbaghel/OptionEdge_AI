from __future__ import annotations
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List
import struct
import zlib

from .models import ChartSnapshotResult
from .support_resistance_overlay import SupportResistanceOverlay
from .pattern_annotation_engine import PatternAnnotationEngine

def _f(v: Any, default: float=0.0)->float:
    try:
        if v in (None,"","None","null"):
            return default
        return float(v)
    except Exception:
        return default

class ChartSnapshotGenerator:
    """Generates actual Telegram-ready chart images from runtime candle data.

    No dummy/fake chart is created. If live/runtime candles are unavailable, it
    returns NO_DATA so Telegram can fall back to text-only without showing a path.
    """
    def __init__(self, output_dir: str = "data/snapshots/telegram", width: int = 1280, height: int = 720) -> None:
        self.output_dir = Path(output_dir)
        self.width = int(width); self.height = int(height)
        self.sr = SupportResistanceOverlay(); self.patterns = PatternAnnotationEngine()

    def generate(self, *, symbol: str, candles: List[Dict[str, Any]] | None, event_type: str = "SETUP", entry: float | None = None, stop_loss: float | None = None, target: float | None = None, pattern_events: Iterable[Dict[str, Any]] | None = None, timeframe: str = "5m", caption: str = "") -> ChartSnapshotResult:
        rows = list(candles or [])
        if len(rows) < 5:
            return ChartSnapshotResult("NO_DATA", str(symbol).upper(), reason="Not enough live candles for chart snapshot.", rows_used=len(rows))
        try:
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
            from matplotlib.patches import Rectangle
        except Exception as exc:
            return self._generate_png_fallback(
                symbol=symbol,
                rows=rows,
                event_type=event_type,
                entry=entry,
                stop_loss=stop_loss,
                target=target,
                timeframe=timeframe,
                reason=f"matplotlib unavailable: {exc}",
            )
        sym = str(symbol or "UNKNOWN").upper()
        rows = rows[-80:]
        sr = self.sr.detect(rows)
        annotations = self.patterns.normalize(pattern_events)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = self.output_dir / f"{sym}_{event_type}_{stamp}.png"
        fig, ax = plt.subplots(figsize=(self.width/100, self.height/100), dpi=100)
        ax.set_title(f"OptionEdge_AI • {sym} • {timeframe} • {event_type}", fontsize=14, fontweight="bold")
        x = list(range(len(rows)))
        prices = []
        for i, c in enumerate(rows):
            o,h,l,cl = _f(c.get("open")), _f(c.get("high")), _f(c.get("low")), _f(c.get("close"))
            prices += [h,l]
            up = cl >= o
            color = "#039855" if up else "#d92d20"
            ax.plot([i,i],[l,h], color=color, linewidth=1.2)
            y = min(o,cl); body = abs(cl-o) or max((h-l)*0.05, 0.05)
            ax.add_patch(Rectangle((i-0.32, y), 0.64, body, facecolor=color, edgecolor=color, alpha=0.85))
        def hline(val, label, color, ls="--"):
            if val and _f(val)>0:
                ax.axhline(_f(val), color=color, linestyle=ls, linewidth=1.2, alpha=0.85)
                ax.text(len(rows)-1, _f(val), f" {label}: {_f(val):.2f}", va="center", fontsize=9, color=color, bbox=dict(facecolor="white", alpha=0.65, edgecolor="none"))
        hline(sr.get("support"), "Support", "#2454d6")
        hline(sr.get("resistance"), "Resistance", "#7a2ee6")
        hline(entry, "Entry", "#039855", "-")
        hline(stop_loss, "SL", "#d92d20", "-")
        hline(target, "Target", "#dc6803", "-")
        for ann in annotations:
            price = _f(ann.get("price"))
            if price <= 0 and rows:
                price = _f(rows[-1].get("close"))
            ax.scatter([len(rows)-1], [price], s=46)
            ax.text(len(rows)-1, price, f" {ann.get('label')}", fontsize=9, va="bottom")
        if caption:
            ax.text(0.01, 0.02, str(caption)[:180], transform=ax.transAxes, fontsize=10, bbox=dict(facecolor="white", alpha=0.72, edgecolor="#d9e1ec"))
        labels = [str(r.get("time") or r.get("timestamp") or r.get("date") or "")[-8:] for r in rows]
        step = max(1, len(rows)//8)
        ax.set_xticks(x[::step]); ax.set_xticklabels(labels[::step], rotation=0, fontsize=8)
        ax.set_ylabel("Price")
        ax.grid(True, alpha=0.18)
        fig.tight_layout()
        fig.savefig(path)
        plt.close(fig)
        return ChartSnapshotResult("OK", sym, str(path), rows_used=len(rows), support=float(sr.get("support") or 0.0), resistance=float(sr.get("resistance") or 0.0), metadata={"timeframe": timeframe, "event_type": event_type})

    def _generate_png_fallback(
        self,
        *,
        symbol: str,
        rows: List[Dict[str, Any]],
        event_type: str,
        entry: float | None,
        stop_loss: float | None,
        target: float | None,
        timeframe: str,
        reason: str,
    ) -> ChartSnapshotResult:
        sym = str(symbol or "UNKNOWN").upper()
        rows = rows[-80:]
        sr = self.sr.detect(rows)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = self.output_dir / f"{sym}_{event_type}_{stamp}.png"
        width = max(320, int(self.width))
        height = max(240, int(self.height))
        bg = (248, 250, 252)
        grid = (226, 232, 240)
        axis = (71, 85, 105)
        green = (3, 152, 85)
        red = (217, 45, 32)
        blue = (36, 84, 214)
        purple = (122, 46, 230)
        amber = (220, 104, 3)
        pixels = bytearray(bg * (width * height))
        pad_left, pad_right, pad_top, pad_bottom = 56, 28, 28, 42
        plot_w = max(1, width - pad_left - pad_right)
        plot_h = max(1, height - pad_top - pad_bottom)
        prices: list[float] = []
        for row in rows:
            prices.extend([_f(row.get("high")), _f(row.get("low")), _f(row.get("open")), _f(row.get("close"))])
        for value in (entry, stop_loss, target, sr.get("support"), sr.get("resistance")):
            if _f(value) > 0:
                prices.append(_f(value))
        lo, hi = min(prices), max(prices)
        if hi <= lo:
            hi = lo + 1.0

        def xy(idx: int, price: float) -> tuple[int, int]:
            x = pad_left + int(round((idx / max(1, len(rows) - 1)) * plot_w))
            y = pad_top + int(round((hi - price) / max(0.01, hi - lo) * plot_h))
            return x, y

        def put(x: int, y: int, color: tuple[int, int, int]) -> None:
            if 0 <= x < width and 0 <= y < height:
                off = (y * width + x) * 3
                pixels[off:off + 3] = bytes(color)

        def line(x0: int, y0: int, x1: int, y1: int, color: tuple[int, int, int]) -> None:
            dx = abs(x1 - x0)
            dy = -abs(y1 - y0)
            sx = 1 if x0 < x1 else -1
            sy = 1 if y0 < y1 else -1
            err = dx + dy
            while True:
                put(x0, y0, color)
                if x0 == x1 and y0 == y1:
                    break
                e2 = 2 * err
                if e2 >= dy:
                    err += dy
                    x0 += sx
                if e2 <= dx:
                    err += dx
                    y0 += sy

        def rect(x0: int, y0: int, x1: int, y1: int, color: tuple[int, int, int]) -> None:
            xa, xb = sorted((x0, x1))
            ya, yb = sorted((y0, y1))
            for yy in range(max(0, ya), min(height, yb + 1)):
                for xx in range(max(0, xa), min(width, xb + 1)):
                    put(xx, yy, color)

        for i in range(6):
            y = pad_top + int(i * plot_h / 5)
            line(pad_left, y, width - pad_right, y, grid)
        line(pad_left, pad_top, pad_left, height - pad_bottom, axis)
        line(pad_left, height - pad_bottom, width - pad_right, height - pad_bottom, axis)
        candle_half = max(2, min(8, int(plot_w / max(1, len(rows)) * 0.32)))
        for idx, row in enumerate(rows):
            o, h, l, cl = _f(row.get("open")), _f(row.get("high")), _f(row.get("low")), _f(row.get("close"))
            x, yh = xy(idx, h)
            _, yl = xy(idx, l)
            _, yo = xy(idx, o)
            _, yc = xy(idx, cl)
            color = green if cl >= o else red
            line(x, yh, x, yl, color)
            rect(x - candle_half, min(yo, yc), x + candle_half, max(yo, yc) or min(yo, yc) + 1, color)

        for value, color in (
            (sr.get("support"), blue),
            (sr.get("resistance"), purple),
            (entry, green),
            (stop_loss, red),
            (target, amber),
        ):
            val = _f(value)
            if val > 0:
                _, y = xy(len(rows) - 1, val)
                line(pad_left, y, width - pad_right, y, color)

        raw = bytearray()
        stride = width * 3
        for y in range(height):
            raw.append(0)
            raw.extend(pixels[y * stride:(y + 1) * stride])

        def chunk(kind: bytes, data: bytes) -> bytes:
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

        png = (
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
            + chunk(b"IEND", b"")
        )
        path.write_bytes(png)
        return ChartSnapshotResult(
            "OK",
            sym,
            str(path),
            rows_used=len(rows),
            support=float(sr.get("support") or 0.0),
            resistance=float(sr.get("resistance") or 0.0),
            metadata={"timeframe": timeframe, "event_type": event_type, "renderer": "STDLIB_PNG_FALLBACK", "fallback_reason": reason},
        )
