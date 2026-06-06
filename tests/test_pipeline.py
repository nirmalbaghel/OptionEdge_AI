from optionedge_ai.config.settings import Settings
from optionedge_ai.validation.config_validator import ConfigValidator


def test_default_config_requires_real_kite_market_data():
    settings = Settings.load('config/app_config.yaml')
    report = ConfigValidator().validate(settings)
    assert any('requires Kite API key and access token' in f.message for f in report.findings)
    assert settings.get('data.source') == 'KITE'
    assert settings.get('data.allow_demo_fallback') is False


def test_demo_fallback_is_forbidden():
    settings = Settings.load('config/app_config.yaml')
    settings.data['data']['allow_demo_fallback'] = True
    report = ConfigValidator().validate(settings)
    assert not report.approved
    assert any('Demo/sample fallback is not allowed' in f.message for f in report.findings)
