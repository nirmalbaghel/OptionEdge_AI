from __future__ import annotations

from pathlib import Path
from optionedge_ai.logging_store.console_capture import ConsoleCaptureLogger


class DummySettings:
    def __init__(self, base: Path):
        self.base = base

    def get(self, key, default=None):
        data = {
            "logging.console_capture": {
                "enabled": True,
                "include_stdout": True,
                "include_stderr": True,
                "log_dir": str(self.base),
                "use_combined_file": True,
                "combined_prefix": "console_test",
                "print_startup_banner": False,
            }
        }
        return data.get(key, default)


def test_console_capture_writes_stdout_and_stderr(tmp_path, capsys):
    capture = ConsoleCaptureLogger.from_settings(DummySettings(tmp_path))
    capture.install()
    try:
        print("hello stdout capture")
        import sys
        print("hello stderr capture", file=sys.stderr)
    finally:
        capture.close()

    files = list(tmp_path.glob("console_test_*.log"))
    assert files, "console capture log file should be created"
    content = files[0].read_text(encoding="utf-8")
    assert "hello stdout capture" in content
    assert "hello stderr capture" in content
