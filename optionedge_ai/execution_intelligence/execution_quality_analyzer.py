from __future__ import annotations
from typing import Any, Dict
from .models import ExecutionQualityReport, now_iso


def _num(x: Any, default: float = 0.0) -> float:
    try:
        if x in (None, "", "None", "null"):
            return default
        return float(x)
    except Exception:
        return default


class ExecutionQualityAnalyzer:
    def build_report(self, *, plan: Any, smart_decision: Any, result: Any) -> ExecutionQualityReport:
        data = result.__dict__ if hasattr(result, "__dict__") else (result if isinstance(result, dict) else {})
        expected = _num(getattr(smart_decision, "expected_fill_price", 0.0), 0.0)
        actual = _num(data.get("avg_entry") or data.get("entry_price") or data.get("actual_fill_price") or 0.0, 0.0) or None
        if actual is None and data.get("receipts"):
            try:
                prices = [float(r.get("average_price")) for r in data.get("receipts") if isinstance(r, dict) and r.get("average_price")]
                actual = sum(prices)/len(prices) if prices else None
            except Exception:
                actual = None
        slippage = None if actual is None or expected == 0 else round((actual - expected) / max(abs(expected), 0.01) * 100.0, 4)
        quality = float(getattr(smart_decision, "quality_score", 0.0) or 0.0)
        if slippage is not None:
            quality = max(0.0, min(100.0, quality - max(0.0, abs(slippage) - float(getattr(smart_decision, "expected_slippage_pct", 0.0))) * 8.0))
        return ExecutionQualityReport(
            timestamp=now_iso(),
            decision_id=getattr(plan, "decision_id", "NO_DECISION"),
            trade_id=str(data.get("trade_id") or "NO_TRADE"),
            instrument=getattr(plan, "instrument", "UNKNOWN"),
            strategy=getattr(plan, "strategy_name", "UNKNOWN"),
            status=str(data.get("status") or data.get("execution_status") or "UNKNOWN"),
            execution_style=getattr(smart_decision, "execution_style", "UNKNOWN"),
            expected_fill_price=expected,
            actual_fill_price=actual,
            slippage_pct=slippage,
            fill_quality_score=round(quality, 2),
            retry_count=int(data.get("retry_count") or 0),
            partial_fill_status=str(data.get("partial_fill_status") or data.get("status") or "UNKNOWN"),
            leg_repair_status=str(data.get("leg_repair_status") or ("REQUIRED" if data.get("failures") else "NOT_REQUIRED")),
            order_ids=list(data.get("order_ids") or []),
            notes=list(data.get("recovery_actions") or data.get("remarks") or []),
        )
