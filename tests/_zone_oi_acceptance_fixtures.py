from __future__ import annotations

from optionedge_ai.realtime_dashboard.zone_oi_flow_intelligence import build_zone_oi_flow_intelligence


def sample_zone_oi_payload(symbol: str = "NIFTY", *, missing_core: bool = False) -> dict:
    base = 24000 if symbol == "NIFTY" else 52000
    candles = [] if missing_core else [
        {"symbol": symbol, "timestamp": f"2026-05-31 09:{15+i:02d}:00", "open": base+i, "high": base+i+20, "low": base+i-10, "close": base+i+12, "volume": 1000+i*50, "timeframe": "5m"}
        for i in range(20)
    ]
    options = [] if missing_core else [
        {"symbol": symbol, "timestamp": "2026-05-31 09:35:00", "underlying_price": base+20, "strike": base, "instrument_type": "CE", "oi": 1000, "oi_change": 120, "volume": 650, "ltp": 120, "bid_ask_spread_pct": 2, "liquidity_score": 82, "max_pain": base, "max_pain_status": "PUBLISHED", "max_pain_reliability": 82, "india_vix": 14, "india_vix_status": "PUBLISHED", "vix_source_reliability": 90, "atm_iv": 13}
    ]
    context = [] if missing_core else [
        {"symbol": symbol, "timestamp": "2026-05-31 09:35:00", "vwap": base, "cpr_top": base-20, "cpr_bottom": base-80, "cpr_pivot": base-50, "or_high": base+10, "or_low": base-100, "poc": base, "vah": base+50, "val": base-50, "india_vix": 14, "india_vix_status": "PUBLISHED"}
    ]
    decisions = [] if missing_core else [
        {"symbol": symbol, "strategy": "bull_call_spread", "expected_move": 150, "premium": 40, "theta_decay_score": 20, "iv_crush_score": 20, "rr_to_next_zone": 1.8, "paper_live_common_path": True, "available_capital": 200000, "max_loss": 1200}
    ]
    return build_zone_oi_flow_intelligence(selected_symbol=symbol, candle_rows=candles, option_rows=options, context_rows=context, decision_rows=decisions)
