from pathlib import Path


def test_top_level_telegram_ssl_config_visible():
    text = Path("config/app_config.yaml").read_text(encoding="utf-8")
    telegram_block = text.split("telegram:\n", 1)[1].split("notifications:\n", 1)[0]
    assert "ssl_verify: true" in telegram_block
    assert "use_certifi: true" in telegram_block
    assert "ca_bundle_path: """ in telegram_block


def test_dashboard_no_raw_empty_table_row():
    html = Path("optionedge_ai/realtime_dashboard/html_page.py").read_text(encoding="utf-8")
    assert "No data for selected symbol/range.</td>" not in html
    assert "function fillTable(id,rows,cols,detailType,emptyTitle,emptyMeta,emptyAction)" in html
    assert "metadata_json" in html
    assert "telegram_message_preview" in html
    assert "v11.28.19 final dashboard normalization" in html
