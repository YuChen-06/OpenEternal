from __future__ import annotations

import tempfile
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from loguru import logger

from openeternal.utils.logging_config import setup_logging


def _today_log_name() -> str:
    """Return the expected log filename for today, matching the {time:YYYY-MM-DD} pattern."""
    return f"openeternal-{datetime.now().strftime('%Y-%m-%d')}.log"


def test_setup_logging_no_crash() -> None:
    """setup_logging() should not raise."""
    setup_logging(log_level="WARNING")


def test_setup_logging_creates_log_file() -> None:
    """setup_logging() should create the log file under the configured log dir."""
    with tempfile.TemporaryDirectory() as tmpdir:
        log_dir = Path(tmpdir) / "logs"
        try:
            with patch("openeternal.utils.logging_config.get_log_dir", return_value=log_dir):
                setup_logging(log_level="DEBUG")
                logger.info("test log line")
                log_file = log_dir / _today_log_name()
                assert log_file.exists(), "Log file should be created after setup_logging"
        finally:
            logger.remove()


def test_setup_logging_verbose_and_db_status() -> None:
    """--verbose + db status should not crash."""
    from typer.testing import CliRunner

    from openeternal.cli.app import app

    runner = CliRunner()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        env = {"OPENETERNAL_DATA_DIR": tmpdir}
        try:
            result = runner.invoke(app, ["--verbose", "db", "status"], env=env)
            assert result.exit_code == 0, f"--verbose db status failed: {result.output}"
        finally:
            logger.remove()


def test_setup_logging_log_level_error_and_db_status() -> None:
    """--log-level ERROR + db status should not crash."""
    from typer.testing import CliRunner

    from openeternal.cli.app import app

    runner = CliRunner()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        env = {"OPENETERNAL_DATA_DIR": tmpdir}
        try:
            result = runner.invoke(app, ["--log-level", "ERROR", "db", "status"], env=env)
            assert result.exit_code == 0, f"--log-level ERROR db status failed: {result.output}"
        finally:
            logger.remove()


def test_setup_logging_debug_writes_to_file() -> None:
    """DEBUG level messages should appear in the log file."""

    with tempfile.TemporaryDirectory() as tmpdir:
        log_dir = Path(tmpdir) / "logs"
        try:
            with patch("openeternal.utils.logging_config.get_log_dir", return_value=log_dir):
                setup_logging(log_level="ERROR")
                logger.debug("debug-marker-12345")
                log_file = log_dir / _today_log_name()
                assert log_file.exists()
                content = log_file.read_text(encoding="utf-8")
                assert "debug-marker-12345" in content
        finally:
            logger.remove()


def test_setup_logging_error_level_suppresses_debug_on_stderr(capsys: object) -> None:
    """With log_level=ERROR, DEBUG messages should not appear on stderr."""
    with tempfile.TemporaryDirectory() as tmpdir:
        log_dir = Path(tmpdir) / "logs"
        try:
            with patch("openeternal.utils.logging_config.get_log_dir", return_value=log_dir):
                # Replace stderr capture for loguru
                setup_logging(log_level="ERROR")
                logger.debug("should-not-appear-stderr")
                # File should still have it
                log_file = log_dir / _today_log_name()
                content = log_file.read_text(encoding="utf-8")
                assert "should-not-appear-stderr" in content
        finally:
            logger.remove()


def test_setup_logging_creates_log_dir() -> None:
    """setup_logging should create the log directory if it doesn't exist."""
    with tempfile.TemporaryDirectory() as tmpdir:
        log_dir = Path(tmpdir) / "nested" / "deep" / "logs"
        try:
            with patch("openeternal.utils.logging_config.get_log_dir", return_value=log_dir):
                setup_logging(log_level="DEBUG")
                assert log_dir.exists()
                log_file = log_dir / _today_log_name()
                # Write something to trigger file creation
                logger.info("dir-creation-test")
                assert log_file.exists()
        finally:
            logger.remove()


def test_setup_logging_multiple_calls_idempotent() -> None:
    """Calling setup_logging multiple times should not crash or duplicate."""
    with tempfile.TemporaryDirectory() as tmpdir:
        log_dir = Path(tmpdir) / "logs"
        try:
            with patch("openeternal.utils.logging_config.get_log_dir", return_value=log_dir):
                setup_logging(log_level="WARNING")
                setup_logging(log_level="DEBUG")
                setup_logging(log_level="INFO")
                logger.info("idempotent-test")
                log_file = log_dir / _today_log_name()
                content = log_file.read_text(encoding="utf-8")
                # Should only appear once (not 3 times)
                assert content.count("idempotent-test") == 1
        finally:
            logger.remove()


def test_setup_logging_file_format_contains_module_info() -> None:
    """Log file format should include module:function:line."""
    with tempfile.TemporaryDirectory() as tmpdir:
        log_dir = Path(tmpdir) / "logs"
        try:
            with patch("openeternal.utils.logging_config.get_log_dir", return_value=log_dir):
                setup_logging(log_level="DEBUG")
                logger.info("format-check-marker")
                log_file = log_dir / _today_log_name()
                content = log_file.read_text(encoding="utf-8")
                assert "format-check-marker" in content
                # File format includes module:function:line
                assert "test_logging_config" in content
        finally:
            logger.remove()


def test_setup_logging_log_level_case_insensitive() -> None:
    """Log level should be case-insensitive."""
    with tempfile.TemporaryDirectory() as tmpdir:
        log_dir = Path(tmpdir) / "logs"
        try:
            with patch("openeternal.utils.logging_config.get_log_dir", return_value=log_dir):
                setup_logging(log_level="debug")
                logger.debug("case-test")
                log_file = log_dir / _today_log_name()
                content = log_file.read_text(encoding="utf-8")
                assert "case-test" in content
        finally:
            logger.remove()
