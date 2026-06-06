from __future__ import annotations

import atexit
import os
import sys
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Optional, TextIO


class _DailyTeeStream:
    """
    Tee stream that writes to the original console stream and a daily log file.

    It is intentionally lightweight and dependency-free because it is installed
    very early in the application runtime. It preserves normal VS Code/terminal
    output while also saving stdout/stderr to disk.
    """

    def __init__(
        self,
        original: TextIO,
        log_dir: Path,
        prefix: str,
        encoding: str = "utf-8",
        max_line_chars: int = 20000,
        include_timestamp: bool = False,
    ) -> None:
        self.original = original
        self.log_dir = log_dir
        self.prefix = prefix
        self.encoding = encoding
        self.max_line_chars = max(1000, int(max_line_chars))
        self.include_timestamp = include_timestamp
        self._lock = threading.RLock()
        self._file: Optional[TextIO] = None
        self._current_date: Optional[str] = None
        self._closed = False
        self.log_dir.mkdir(parents=True, exist_ok=True)

    def _path_for_today(self) -> Path:
        today = datetime.now().strftime("%Y-%m-%d")
        return self.log_dir / f"{self.prefix}_{today}.log"

    def _ensure_file(self) -> TextIO:
        today = datetime.now().strftime("%Y-%m-%d")
        if self._file is None or self._current_date != today:
            if self._file is not None:
                try:
                    self._file.flush()
                    self._file.close()
                except Exception:
                    pass
            path = self._path_for_today()
            self._file = path.open("a", encoding=self.encoding, buffering=1)
            self._current_date = today
        return self._file

    def write(self, data: str) -> int:
        if data is None:
            return 0
        if not isinstance(data, str):
            data = str(data)

        with self._lock:
            # Keep terminal/VS Code behavior unchanged.
            written = self.original.write(data)
            try:
                self.original.flush()
            except Exception:
                pass

            if self._closed:
                return written

            try:
                text = data
                if len(text) > self.max_line_chars:
                    text = text[: self.max_line_chars] + "\n...[console line truncated by OptionEdge_AI console capture]...\n"
                if self.include_timestamp and text.strip():
                    # Prefix non-empty writes. JSON pretty output remains readable
                    # because each write often contains full blocks; partial writes
                    # are still safe.
                    text = f"[{datetime.now().isoformat(timespec='seconds')}] {text}"
                f = self._ensure_file()
                f.write(text)
                f.flush()
            except Exception:
                # Console capture must never break trading/runtime execution.
                pass
            return written

    def flush(self) -> None:
        with self._lock:
            try:
                self.original.flush()
            except Exception:
                pass
            try:
                if self._file is not None:
                    self._file.flush()
            except Exception:
                pass

    def close(self) -> None:
        with self._lock:
            self._closed = True
            try:
                if self._file is not None:
                    self._file.flush()
                    self._file.close()
            except Exception:
                pass
            self._file = None

    def isatty(self) -> bool:
        try:
            return self.original.isatty()
        except Exception:
            return False

    def fileno(self) -> int:
        return self.original.fileno()

    @property
    def encoding(self) -> str:  # type: ignore[override]
        return self._encoding

    @encoding.setter
    def encoding(self, value: str) -> None:
        self._encoding = value

    def __getattr__(self, name: str) -> Any:
        return getattr(self.original, name)


@dataclass
class ConsoleCaptureLogger:
    enabled: bool = True
    include_stdout: bool = True
    include_stderr: bool = True
    log_dir: Path = Path("data/logs/console")
    stdout_prefix: str = "console_stdout"
    stderr_prefix: str = "console_stderr"
    combined_prefix: str = "console"
    use_combined_file: bool = True
    include_timestamp: bool = False
    max_line_chars: int = 20000
    print_startup_banner: bool = True

    _installed: bool = False
    _stdout_tee: Optional[_DailyTeeStream] = None
    _stderr_tee: Optional[_DailyTeeStream] = None
    _original_stdout: Optional[TextIO] = None
    _original_stderr: Optional[TextIO] = None

    @classmethod
    def from_settings(cls, settings: Any) -> "ConsoleCaptureLogger":
        cfg = settings.get("logging.console_capture", {}) or {}
        legacy_enabled = settings.get("logging.console_capture_enabled", None)
        enabled = bool(cfg.get("enabled", legacy_enabled if legacy_enabled is not None else True))
        log_dir = Path(str(cfg.get("log_dir", settings.get("logging.console_log_dir", "data/logs/console"))))
        return cls(
            enabled=enabled,
            include_stdout=bool(cfg.get("include_stdout", True)),
            include_stderr=bool(cfg.get("include_stderr", True)),
            log_dir=log_dir,
            stdout_prefix=str(cfg.get("stdout_prefix", "console_stdout")),
            stderr_prefix=str(cfg.get("stderr_prefix", "console_stderr")),
            combined_prefix=str(cfg.get("combined_prefix", "console")),
            use_combined_file=bool(cfg.get("use_combined_file", True)),
            include_timestamp=bool(cfg.get("include_timestamp", False)),
            max_line_chars=int(cfg.get("max_line_chars", 20000)),
            print_startup_banner=bool(cfg.get("print_startup_banner", True)),
        )

    @property
    def current_log_path(self) -> Path:
        prefix = self.combined_prefix if self.use_combined_file else self.stdout_prefix
        return self.log_dir / f"{prefix}_{datetime.now().strftime('%Y-%m-%d')}.log"

    def install(self) -> "ConsoleCaptureLogger":
        if not self.enabled or self._installed:
            return self

        self.log_dir.mkdir(parents=True, exist_ok=True)
        self._original_stdout = sys.stdout
        self._original_stderr = sys.stderr
        prefix_out = self.combined_prefix if self.use_combined_file else self.stdout_prefix
        prefix_err = self.combined_prefix if self.use_combined_file else self.stderr_prefix

        if self.include_stdout:
            self._stdout_tee = _DailyTeeStream(
                original=sys.stdout,
                log_dir=self.log_dir,
                prefix=prefix_out,
                max_line_chars=self.max_line_chars,
                include_timestamp=self.include_timestamp,
            )
            sys.stdout = self._stdout_tee  # type: ignore[assignment]

        if self.include_stderr:
            self._stderr_tee = _DailyTeeStream(
                original=sys.stderr,
                log_dir=self.log_dir,
                prefix=prefix_err,
                max_line_chars=self.max_line_chars,
                include_timestamp=self.include_timestamp,
            )
            sys.stderr = self._stderr_tee  # type: ignore[assignment]

        self._installed = True
        atexit.register(self.close)
        if self.print_startup_banner:
            print(
                "[OptionEdge_AI] Console capture enabled -> "
                f"{self.current_log_path.as_posix()}"
            )
        return self

    def close(self) -> None:
        if not self._installed:
            return
        try:
            if self._stdout_tee is not None:
                self._stdout_tee.flush()
                self._stdout_tee.close()
            if self._stderr_tee is not None:
                self._stderr_tee.flush()
                self._stderr_tee.close()
        finally:
            if self._original_stdout is not None:
                sys.stdout = self._original_stdout  # type: ignore[assignment]
            if self._original_stderr is not None:
                sys.stderr = self._original_stderr  # type: ignore[assignment]
            self._installed = False
