from optionedge_ai.intelligence.advanced_context import MaxPainContextEngine


def test_max_pain_missing_returns_unpublished_without_fake_value():
    res = MaxPainContextEngine().evaluate(max_pain_context={}, spot=22500)
    assert res.max_pain_status == "UNPUBLISHED"
    assert res.max_pain_value is None
    assert res.max_pain_decision_impact == "NEUTRAL"
    assert "not published" in " ".join(res.max_pain_explanation)


def test_max_pain_published_reliable_magnet_wait_context_not_entry():
    res = MaxPainContextEngine().evaluate(max_pain_context={"max_pain": 22500, "max_pain_status": "PUBLISHED", "max_pain_reliability": 82, "previous_max_pain": 22400}, spot=22520)
    assert res.max_pain_status == "PUBLISHED"
    assert res.expiry_magnet_warning == "YES"
    assert res.writer_defense_zone == "ACTIVE"
    assert res.max_pain_drift == "UP"
    assert res.max_pain_decision_impact in {"WAIT", "BLOCK"}
    assert any("never as direct entry" in x for x in res.max_pain_explanation)
