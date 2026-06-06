from optionedge_ai.notifications.telegram_ssl import build_telegram_ssl_context


def test_telegram_ssl_context_defaults_to_verified_context():
    ctx = build_telegram_ssl_context({})
    assert ctx is not None
    assert ctx.check_hostname is True
    assert ctx.verify_mode.name == 'CERT_REQUIRED'


def test_telegram_ssl_context_supports_explicit_certifi_flag():
    ctx = build_telegram_ssl_context({'ssl_verify': True, 'use_certifi': True})
    assert ctx is not None
    assert ctx.check_hostname is True
