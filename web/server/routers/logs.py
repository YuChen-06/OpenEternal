"""Logs API routes — read application logs."""

from __future__ import annotations

import os
import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query

from web.server.deps import ok
from web.server.routers.db import require_admin

router = APIRouter(prefix="/api/logs", tags=["logs"])

_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}

# Pattern to extract level from loguru output lines like:
# 2026-05-22 22:31:22.306 | WARNING  | ...
_LEVEL_RE = re.compile(r"\|\s*(DEBUG|INFO|WARNING|ERROR|CRITICAL)\s*\|")


def _get_log_dir() -> Path:
    """Return the log directory path."""
    from openeternal.infrastructure.paths import get_data_dir

    return get_data_dir() / "logs"


def tail_file(path: Path, n: int) -> list[str]:
    """Read the last *n* lines from *path* without loading the entire file.

    Seeks backwards from EOF, reading in chunks, and splits on newlines.
    Includes safety limits to prevent excessive memory usage on very large files.
    """
    MAX_READ_SIZE = 10 * 1024 * 1024  # 10 MB max
    MAX_ITERATIONS = 10  # Max doublings
    lines: list[str] = []
    try:
        file_size = os.path.getsize(path)
        if file_size == 0:
            return []
        with open(path, "rb") as fh:
            read_size = min(8192, file_size)
            fh.seek(max(0, file_size - read_size))
            tail = fh.read().decode("utf-8", errors="replace")
            lines = tail.splitlines()
            iterations = 0
            while len(lines) < n + 1 and fh.tell() - read_size > 0 and iterations < MAX_ITERATIONS:
                read_size = min(read_size * 2, MAX_READ_SIZE)
                fh.seek(max(0, file_size - read_size))
                tail = fh.read().decode("utf-8", errors="replace")
                lines = tail.splitlines()
                iterations += 1
    except OSError:
        pass
    return lines[-n:] if len(lines) > n else lines


def _get_log_path() -> Path:
    """Return the path to the most recent log file."""
    log_dir = _get_log_dir()
    # Find the most recent daily log file (openeternal-YYYY-MM-DD.log)
    daily_logs = sorted(log_dir.glob("openeternal-*.log"), reverse=True)
    if daily_logs:
        return daily_logs[0]
    # Fallback to legacy single file
    return log_dir / "openeternal.log"


@router.get("", dependencies=[Depends(require_admin)])
def read_logs(
    limit: int = Query(default=100, ge=1, le=10000, description="Max lines to return"),
    level: str | None = Query(
        default=None,
        description="Filter by log level (DEBUG/INFO/WARNING/ERROR)",
    ),
) -> dict[str, object]:
    """Read the last N lines from the application log, optionally filtered by level."""
    if level is not None:
        upper = level.upper()
        if upper not in _LOG_LEVELS:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid level '{level}'. Must be one of: {', '.join(sorted(_LOG_LEVELS))}",
            )

    log_path = _get_log_path()
    if not log_path.exists():
        return ok(lines=[], total=0, path=str(log_path))

    try:
        all_lines = tail_file(log_path, limit if level is None else 100_000)
    except OSError as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to read log file: {e}",
        ) from e

    # Filter by level if requested
    if level is not None:
        upper = level.upper()
        all_lines = [ln for ln in all_lines if _level_matches(ln, upper)]

    # Take the last `limit` lines
    tail = all_lines[-limit:]

    return ok(
        lines=tail,
        total=len(all_lines),
        path=str(log_path),
    )


def _level_matches(line: str, target_level: str) -> bool:
    """Check if a log line matches the target level."""
    m = _LEVEL_RE.search(line)
    return m is not None and m.group(1) == target_level


@router.get("/list", dependencies=[Depends(require_admin)])
def list_log_files() -> dict[str, object]:
    """List all log files with dates and sizes."""
    log_dir = _get_log_dir()
    files = []
    for p in sorted(log_dir.glob("*.log"), reverse=True):
        try:
            stat = p.stat()
            files.append({
                "name": p.name,
                "path": str(p),
                "size_bytes": stat.st_size,
                "modified_at": stat.st_mtime,
            })
        except OSError:
            continue
    return ok(files=files, log_dir=str(log_dir))


@router.post("/clear", dependencies=[Depends(require_admin)])
def clear_current_log() -> dict[str, object]:
    """Clear the current log file contents.

    Uses atomic swap: renames the current file, then re-adds the loguru file sink
    to ensure loguru continues writing to a fresh file.
    """
    log_path = _get_log_path()
    if not log_path.exists():
        return ok(message="No log file to clear")

    try:
        # Rename current file to .cleared suffix (loguru will create a new one)
        cleared_path = log_path.with_suffix(".cleared.log")
        log_path.rename(cleared_path)

        # Re-add loguru file sink to ensure it writes to the new file
        from loguru import logger
        logger.remove()  # Remove all sinks
        # Re-add stderr sink
        import sys
        logger.add(sys.stderr, level="WARNING")
        # Re-add file sink (loguru will create a new file)
        logger.add(
            str(log_path),
            rotation="00:00",
            retention="30 days",
            compression="gz",
            level="DEBUG",
            encoding="utf-8",
        )

        # Delete the cleared file
        cleared_path.unlink(missing_ok=True)
    except OSError as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to clear log file: {e}",
        ) from e

    return ok(message=f"Cleared {log_path.name}")


@router.delete("/{filename}", dependencies=[Depends(require_admin)])
def delete_log_file(filename: str) -> dict[str, object]:
    """Delete a specific log file by name."""
    log_dir = _get_log_dir()
    target = (log_dir / filename).resolve()

    # Security: ensure the resolved path is still inside log_dir
    if not target.is_relative_to(log_dir.resolve()):
        raise HTTPException(status_code=403, detail="Invalid filename")

    if not target.exists():
        raise HTTPException(status_code=404, detail="Log file not found")

    try:
        target.unlink()
    except OSError as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to delete log file: {e}",
        ) from e

    return ok(message=f"Deleted {filename}")
