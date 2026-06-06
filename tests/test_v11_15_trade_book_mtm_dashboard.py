import json
from pathlib import Path

from optionedge_ai.realtime_dashboard.data_service import RealtimeDashboardDataService


def test_dashboard_trade_book_reads_position_state_and_filters_symbol(tmp_path: Path):
    positions = tmp_path / "positions"
    positions.mkdir()
    (positions / "open_positions.json").write_text(json.dumps([
        {
            "trade_id": "T1",
            "decision_id": "D1",
            "snapshot_id": "S1",
            "instrument": "BANKNIFTY",
            "strategy": "bear_put_spread",
            "mode": "PAPER",
            "status": "OPEN",
            "entry_time": "2026-05-21T13:00:00",
            "entry_price": 100.0,
            "open_quantity": 30,
            "initial_quantity": 30,
            "current_stop": 80.0,
            "target": 130.0,
            "legs": [
                {"transaction": "BUY", "entry_price": 120.0, "last_price": 140.0},
                {"transaction": "SELL", "entry_price": 20.0, "last_price": 25.0}
            ],
            "scale_out_completed": []
        },
        {
            "trade_id": "T2",
            "instrument": "NIFTY",
            "strategy": "bull_call_spread",
            "mode": "PAPER",
            "status": "OPEN",
            "entry_time": "2026-05-21T13:01:00",
            "entry_price": 50.0,
            "open_quantity": 50,
            "initial_quantity": 50,
            "legs": []
        }
    ]), encoding="utf-8")
    svc = RealtimeDashboardDataService(
        db_url=f"sqlite:///{tmp_path / 'missing.db'}",
        csv_base_path=str(tmp_path / "logs"),
        dashboard_config={"position_state_path": str(positions / "open_positions.json")},
    )
    payload = svc.dashboard_payload("2026-05-21", "2026-05-21", None, "BANKNIFTY")
    rows = payload["tables"]["open_positions"]
    assert len(rows) == 1
    assert rows[0]["instrument"] == "BANKNIFTY"
    assert rows[0]["current_price"] == 115.0
    assert rows[0]["unrealized_pnl"] == 450.0
