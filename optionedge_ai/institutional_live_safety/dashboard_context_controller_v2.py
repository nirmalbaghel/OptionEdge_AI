from __future__ import annotations

from typing import Any, Dict


class DashboardContextControllerV2:
    """One dashboard context shared by all pages."""

    def build(self, symbol: str, start: str, end: str, mode: str | None, view: str = "PRO") -> Dict[str, Any]:
        sym = (symbol or "NIFTY").upper()
        if sym == "ALL":
            label = "ALL / COMPARISON"
            scope_note = "Comparison mode: pages may show multiple symbols intentionally."
        else:
            label = sym
            scope_note = "Symbol-locked mode: primary cards and tables are filtered to this symbol."
        return {
            "selected_symbol": sym,
            "symbol_label": label,
            "start_date": start,
            "end_date": end,
            "mode": (mode or "ALL").upper(),
            "view": view.upper(),
            "advanced_debug_default": False,
            "scope_note": scope_note,
            "export_name": f"OptionEdge_AI_{sym}_{start}_{end}_{(mode or 'ALL').upper()}_report.xlsx",
        }
