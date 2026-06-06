from optionedge_ai.realtime_dashboard.page_registry import render_dashboard_page
from optionedge_ai.realtime_dashboard.page_renderers.alert_center_page import render_alert_center_page


def test_dashboard_guidance_inner_content_is_not_hidden_page():
    html = render_dashboard_page('dashboardguide', {'selected_symbol': 'NIFTY', 'mode': 'PAPER', 'user_role': 'ADMIN'})
    assert 'id="page-dashboardguide"' in html
    assert 'registryPage' in html
    assert 'id="dashboardguide"' in html
    assert 'class="registryContent dashboardGuidePage"' in html
    assert 'class="page" id="dashboardguide"' not in html
    assert 'Dashboard User Guide / UAT Checklist' in html
    assert 'Quick Start Steps' in html


def test_production_readiness_inner_content_is_not_hidden_page():
    html = render_dashboard_page('productionreadiness', {})
    assert 'id="page-productionreadiness"' in html
    assert 'class="registryContent productionReadinessPage"' in html
    assert 'class="page" id="productionreadiness"' not in html
    assert 'Production Readiness / Freeze Report' in html
    assert 'Phase Completion Matrix' in html


def test_alert_center_uses_professional_card_layout_not_raw_hero():
    html = render_alert_center_page({
        'selected_symbol': 'NIFTY',
        'data_truth_status': 'DATA_MISSING',
        'summary': {'critical_count': 0, 'total_alerts': 0, 'siren_eligible_count': 0},
        'empty_state': {'message': 'No alert rows found.', 'fake_rows': False},
        'siren_metadata': {'sound_profile': 'CRITICAL_PULSE_ALARM_MP3'},
        'safety_contract': {'broker_kite_call': False, 'order_api_call': False},
    })
    assert 'class="registryContent alertCenterPage"' in html
    assert 'alertMetricGrid' in html
    assert 'decisionBanner bad' in html
    assert 'Critical Active Alerts' in html
    assert 'Dashboard did not fabricate' in html or 'dashboard did not fabricate' in html
    assert 'dtjHero' not in html
    assert 'dtjHeader' not in html
