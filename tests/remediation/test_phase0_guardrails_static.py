
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_required_admin_direct_launch_profile_is_preserved():
    launch = ROOT / ".vscode" / "launch.json"
    assert launch.exists(), "Missing .vscode/launch.json"
    data = json.loads(launch.read_text(encoding="utf-8"))
    profiles = {p.get("name"): p for p in data.get("configurations", [])}
    name = "OptionEdge_AI - Admin Direct Continuous Paper + Dashboard"
    assert name in profiles
    profile = profiles[name]
    assert profile.get("module") == "optionedge_ai.main"
    assert profile.get("console") == "integratedTerminal"
    assert profile.get("justMyCode") is False
    args = profile.get("args", [])
    expected_args = [
        "--config", "config/app_config.yaml", "--with-dashboard",
        "--dashboard-auth-mode", "admin-direct", "--dashboard-landing-page",
        "tradingwarroom", "--runtime-mode", "PAPER", "--auto-start-scan",
    ]
    for item in expected_args:
        assert item in args


def test_phase0_source_map_exists():
    path = ROOT / "docs" / "remediation" / "PHASE_0_SOURCE_MAP_AND_GUARDRAILS.md"
    assert path.exists()
    text = path.read_text(encoding="utf-8")
    for token in [
        "AppOrchestrator.run_cycle",
        "DecisionPipeline.run_once",
        "LiveSnapshotProvider",
        "LiveOptionChainDataTruthEngine",
        "PostDecision",
    ]:
        assert token in text


def test_raw_option_cache_phase1_guardrail_target_is_visible():
    provider = ROOT / "optionedge_ai" / "data" / "live_snapshot_provider.py"
    text = provider.read_text(encoding="utf-8")
    # Phase 1 replaces the old spot-sensitive TTL full-row cache with static-template cache.
    assert "OptionStaticTemplateKey" in text
    assert "LiveQuoteOverlay" in text
    assert "raw_option_rows_cache_hit" in text


def test_no_ltp_as_fake_bid_ask_policy_documented():
    path = ROOT / "docs" / "remediation" / "PHASE_0_SOURCE_MAP_AND_GUARDRAILS.md"
    text = path.read_text(encoding="utf-8")
    assert "Do not use fake bid/ask from LTP" in text
