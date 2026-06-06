from optionedge_ai.option_chain.option_chain_analyzer import OptionChainAnalyzer
from optionedge_ai.greeks.institutional_greeks_engine import InstitutionalGreeksEngine


def _rows():
    rows=[]
    for k in [44000,44100,44200,44300,44400]:
        rows.append({
            'strike': k,
            'ce_bid': max(10, 260-(k-44200)*0.4), 'ce_ask': max(12, 264-(k-44200)*0.4), 'ce_ltp': max(11, 262-(k-44200)*0.4),
            'pe_bid': max(10, 260+(k-44200)*0.4), 'pe_ask': max(12, 264+(k-44200)*0.4), 'pe_ltp': max(11, 262+(k-44200)*0.4),
            'ce_volume': 15000+abs(k-44200), 'pe_volume': 14500+abs(k-44200),
            'ce_oi': 100000 + (k-44200)*12, 'pe_oi': 100000 - (k-44200)*10,
            'ce_prev_oi': 97000 + (k-44200)*12, 'pe_prev_oi': 96500 - (k-44200)*10,
            'ce_prev_ltp': max(10, 258-(k-44200)*0.4), 'pe_prev_ltp': max(10, 258+(k-44200)*0.4),
            'ce_bid_qty': 900, 'ce_ask_qty': 750, 'pe_bid_qty': 800, 'pe_ask_qty': 880,
            'ce_avg_volume': 5000, 'pe_avg_volume': 5000,
        })
    return rows


def test_v6_chain_intelligence_metadata_present():
    snap = OptionChainAnalyzer().build_snapshot('BANKNIFTY', '2026-05-21', 44200, _rows())
    assert 'chain_intelligence' in snap.metadata
    assert snap.metadata['expected_move_low'] is not None
    assert snap.metadata['compression_expansion_state'] in {'EXPANSION','COMPRESSION','NORMAL','UNKNOWN'}
    assert isinstance(snap.metadata['dealer_gamma_exposure'], float)


def test_v6_institutional_greeks_surface_present():
    rows = _rows()
    snap = InstitutionalGreeksEngine().build_full_snapshot('BANKNIFTY', 44200, 44230, {'2026-05-21': rows})
    assert snap.quality_score > 0
    assert snap.expiry_surfaces
    assert isinstance(snap.gamma_exposure_map, list)
    assert isinstance(snap.scenario_results, list)
