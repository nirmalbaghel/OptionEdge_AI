from pathlib import Path
from optionedge_ai.backtesting.datewise_replay_service import DatewiseReplayBacktestService


def _write_candles(path: Path, symbol: str = 'NIFTY'):
    path.parent.mkdir(parents=True, exist_ok=True)
    base = 24000 if symbol == 'NIFTY' else 55000
    lines = ['date,open,high,low,close,volume']
    # Strong bearish day with enough pullbacks for proxy trades.
    for i in range(90):
        hh = 9 + (15 + i)//60
        mm = (15 + i) % 60
        o = base - i * 4
        # small counter-pullback every 10 candles
        c = o - 3 + (12 if i % 10 == 5 else 0)
        h = max(o, c) + 10
        l = min(o, c) - 8
        lines.append(f'2026-05-29T{hh:02d}:{mm:02d}:00+05:30,{o},{h},{l},{c},100')
    path.write_text('\n'.join(lines), encoding='utf-8')


def test_backtest_payload_has_common_user_result_and_trade_details(tmp_path):
    hist = tmp_path / 'historical'
    _write_candles(hist / 'NIFTY_2026-05-29_1m_kite.csv', 'NIFTY')
    svc = DatewiseReplayBacktestService(str(hist), str(tmp_path / 'reports'))
    payload = svc.run('NIFTY', '2026-05-29')
    assert payload['status'] == 'OK'
    assert 'common_user_result' in payload
    assert payload['common_user_result'][0]['final_result'] in {'TRADE_TAKEN', 'WAIT_OR_REJECT', 'NO_TRADE'}
    assert 'trade_details' in payload
    assert isinstance(payload['trade_details'], list)
    if payload['trade_details']:
        row = payload['trade_details'][0]
        for key in ['strategy_readable','long_leg','short_leg','entry_index_price','exit_index_price','index_points','net_pnl','pnl_mode','price_detail']:
            assert key in row
        assert row['pnl_mode'] in {'INDEX_PROXY', 'REAL_OPTION_PREMIUM'}


def test_no_data_payload_has_user_result_contract(tmp_path):
    svc = DatewiseReplayBacktestService(str(tmp_path / 'missing'), str(tmp_path / 'reports'))
    payload = svc.run('BANKNIFTY', '2026-05-29')
    assert payload['status'] == 'NO_INTRADAY_DATA'
    assert payload['common_user_result'][0]['final_result'] == 'NO_DATA'
    assert payload['trade_details'] == []
