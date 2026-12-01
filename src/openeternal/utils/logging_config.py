from __future__ import annotations

import os
import sys
from datetime import datetime, timezone

from loguru import logger

from openeternal.infrastructure.paths import get_log_dir
from openeternal.utils.json import json_dumps

_FORMAT_STDERR = "{time:HH:mm:ss} | {level: <8} | {message}"
_FORMAT_FILE = (
    "{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {module}:{function}:{line} | {message}"
)

_DEFAULT_LEVEL = "WARNING"


class JSONFormatter:
    """Structured JSON log formatter for production log aggregation."""

    def format(self, record: dict) -> str:  # type: ignore[override]
        log_entry: dict = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record["level"].name,
            "logger": record["name"],
            "message": record["message"],
            "module": record["module"],
            "function": record["function"],
            "line": record["line"],
        }
        if record["exception"] is not None:
            log_entry["exception"] = self.format_exception(record["exception"])
        if record["extra"]:
            log_entry["extra"] = dict(record["extra"])
        return json_dumps(log_entry)

    @staticmethod
    def format_exception(exc: dict) -> str:
        """Format a loguru exception tuple into a string."""
        exc_type = exc.get("type", "")
        exc_value = exc.get("value", "")
        exc_traceback = exc.get("traceback", "")
        parts = [f"{exc_type}: {exc_value}"]
        if exc_traceback:
            parts.append(exc_traceback)
        return "\n".join(parts)


def setup_logging(
    log_level: str | None = None,
    *,
    json_mode: bool = False,
) -> None:
    """Configure loguru sinks for the CLI session.

    Precedence: CLI --log-level > OPENETERNAL_LOG_LEVEL env var > default WARNING.

    - stderr: level controlled by --log-level / --verbose
    - file: .openeternal/logs/openeternal-YYYY-MM-DD.log, DEBUG, daily rotation, 30-day retention

    When *json_mode* is True the stderr sink emits structured JSON lines
    instead of the human-readable format.
    """
    env_level = os.environ.get("OPENETERNAL_LOG_LEVEL", "").strip().upper()
    level = (log_level or env_level or _DEFAULT_LEVEL).upper()

    logger.remove()

    if json_mode:
        formatter = JSONFormatter()
        logger.add(
            sys.stderr,
            level=level,
            format=formatter.format,  # type: ignore[arg-type]
        )
    else:
        logger.add(
            sys.stderr,
            level=level,
            format=_FORMAT_STDERR,
        )

    log_dir = get_log_dir()
    log_file = log_dir / "openeternal-{time:YYYY-MM-DD}.log"
    logger.add(
        str(log_file),
        level="DEBUG",
        format=_FORMAT_FILE,
        rotation="00:00",  # daily rotation at midnight
        retention="30 days",
        compression="gz",  # compress rotated logs
        encoding="utf-8",
    )
