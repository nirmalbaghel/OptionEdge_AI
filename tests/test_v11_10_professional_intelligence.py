
from optionedge_ai.scanner.market_scanner_engine import MarketScannerEngine
from optionedge_ai.indicators.registry.indicator_loader import IndicatorLoader
from optionedge_ai.decision.decision_fusion_engine import DecisionFusionEngine
from optionedge_ai.risk.position_sizing_engine import PositionSizingEngine
from optionedge_ai.backtesting.performance_analyzer import PerformanceAnalyzer


def _candles(n=80):
    rows=[]; price=100.0
    for i in range(n):
        price += 0.4
        rows.append({"timestamp": f"t{i}", "open": price-0.2, "high": price+0.5, "low": price-0.4, "close": price, "volume": 1000+i*10})
    return rows


def test_scanner_indicator_fusion_smoke():
    candles=_candles()
    market={"NIFTY": {"5m": candles, "15m": candles, "30m": candles, "1h": candles, "1d": candles}}
    out=MarketScannerEngine().scan_market(market)
    assert out and out[0]["instrument"] == "NIFTY"
    registry=IndicatorLoader().load()
    sigs=[ind.compute("NIFTY","5m",candles).to_dict() | {"category":"INDICATOR"} for ind in registry.all()]
    fused=DecisionFusionEngine({"min_final_score": 10}).fuse(sigs)
    assert fused.direction in {"BULLISH", "BEARISH", "NEUTRAL"}
    assert fused.trade_grade in {"A+", "A", "B", "C", "REJECT"}


def test_risk_and_backtest_smoke():
    size=PositionSizingEngine().size(100000, 100, 95, 50, max_trade_risk_pct=1, max_lots=2)
    assert size.quantity >= 0
    metrics=PerformanceAnalyzer().analyze([{"net_pnl":100},{"net_pnl":-50},{"net_pnl":150}])
    assert metrics["trades"] == 3
    assert metrics["net_pnl"] == 200
