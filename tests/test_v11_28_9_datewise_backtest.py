from pathlib import Path
from optionedge_ai.backtesting.datewise_replay_service import DatewiseReplayBacktestService


def test_datewise_backtest_returns_no_data_when_missing(tmp_path):
    svc = DatewiseReplayBacktestService(historical_dir=str(tmp_path), output_dir=str(tmp_path / 'out'))
    payload = svc.run('NIFTY', '2026-05-25')
    assert payload['status'] == 'NO_INTRADAY_DATA'
    assert payload['dashboard_supported'] is True


def test_datewise_backtest_runs_on_local_1m_csv(tmp_path):
    hist = tmp_path / 'hist'
    hist.mkdir()
    path = hist / 'NIFTY_2026-05-25_1m.csv'
    rows = ['date,open,high,low,close,volume']
    price = 23940.0
    for i in range(375):
        hour = 9 + (15 + i) // 60
        minute = (15 + i) % 60
        # controlled bullish day with shallow pullbacks
        price += 0.45
        if i % 37 == 0:
            price -= 6
        o = price - 0.2
        h = price + 2.0
        l = price - 2.0
        c = price
        rows.append(f'2026-05-25 {hour:02d}:{minute:02d}:00,{o:.2f},{h:.2f},{l:.2f},{c:.2f},1000')
    path.write_text('\n'.join(rows), encoding='utf-8')
    svc = DatewiseReplayBacktestService(historical_dir=str(hist), output_dir=str(tmp_path / 'out'))
    payload = svc.run('NIFTY', '2026-05-25')
    assert payload['status'] == 'OK'
    assert payload['summary']['source_candles'] > 300
    assert 'day_type' in payload['day_context']
    assert isinstance(payload['trades'], list)
