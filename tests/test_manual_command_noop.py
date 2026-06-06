import json
from optionedge_ai.manual_control.manual_override_controller import ManualOverrideController


def test_empty_manual_command_file_is_noop(tmp_path):
    command = tmp_path / "manual_command.json"
    audit = tmp_path / "manual_command_history.jsonl"
    command.write_text("{}", encoding="utf-8")
    controller = ManualOverrideController(str(command), str(audit), str(tmp_path / "invalid"))
    assert controller.read_pending() is None


def test_blank_command_is_noop(tmp_path):
    command = tmp_path / "manual_command.json"
    audit = tmp_path / "manual_command_history.jsonl"
    command.write_text('{"command":""}', encoding="utf-8")
    controller = ManualOverrideController(str(command), str(audit), str(tmp_path / "invalid"))
    assert controller.read_pending() is None


def test_invalid_command_is_quarantined_not_raised(tmp_path):
    command = tmp_path / "manual_command.json"
    audit = tmp_path / "manual_command_history.jsonl"
    invalid_dir = tmp_path / "invalid"
    command.write_text('{"command":"ABC"}', encoding="utf-8")
    controller = ManualOverrideController(str(command), str(audit), str(invalid_dir))
    assert controller.read_pending() is None
    assert not command.exists()
    assert list(invalid_dir.glob("manual_command_invalid_*.json"))
    assert "UNSUPPORTED_MANUAL_COMMAND" in audit.read_text(encoding="utf-8")
