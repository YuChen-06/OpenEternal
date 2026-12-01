"""CLI shared utilities."""

from __future__ import annotations

import json
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import typer
from sqlalchemy.orm import Session

from openeternal.infrastructure.db.connection import (
    SessionScope,
)
from openeternal.infrastructure.db.connection import (
    open_session as _infra_open_session,
)
from openeternal.utils.json import json_dumps

# -- Shared CLI option constants --

DB_OPTION = typer.Option(None, "--db", help="SQLite 数据库路径")
JSON_OPTION = typer.Option(False, "--json", help="JSON 输出格式")


def emit_json(data: Any) -> None:
    """Emit a dict as pretty-printed JSON to stdout."""
    typer.echo(json_dumps(data, indent=2))


def not_found_exit(label: str, item_id: str) -> None:
    """Print a 'not found' error and exit with code 1."""
    typer.echo(f"{label} not found: {item_id}", err=True)
    raise typer.Exit(code=1)


def export_to_file(
    out_path: Path,
    rows: list[dict[str, Any]],
    *,
    json_lines: bool = True,
) -> None:
    """Export rows to a JSON or JSONL file.

    ``json_lines=True`` writes one JSON object per line (.jsonl),
    ``json_lines=False`` writes a JSON array (.json).
    """
    if json_lines:
        with out_path.open("w", encoding="utf-8") as f:
            for row in rows:
                f.write(json_dumps(row) + "\n")
    else:
        out_path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    typer.echo(f"Exported {len(rows)} records to {out_path}")


def normalize_time_window(
    *,
    since: str | None,
    until: str | None,
) -> tuple[str | None, str | None]:
    """Normalize and validate time window filters.

    Returns a (since, until) tuple with normalized ISO timestamps.
    Raises ``typer.BadParameter`` on invalid input.
    """
    from openeternal.utils.time import parse_time_filter

    try:
        normalized_since = parse_time_filter(since, is_end=False) if since else None
        normalized_until = parse_time_filter(until, is_end=True) if until else None
    except ValueError as exc:
        raise typer.BadParameter("time filters must be YYYY-MM-DD or ISO timestamps") from exc

    if normalized_since and normalized_until and normalized_since > normalized_until:
        raise typer.BadParameter("--since must be earlier than or equal to --until")

    return normalized_since, normalized_until


def open_session(db_path: str | None = None, *, readonly: bool = False) -> Session:
    """Open a SQLAlchemy session, converting missing-DB errors to typer errors.

    Thin wrapper around ``infrastructure.db.connection.open_session`` that
    turns ``FileNotFoundError`` into ``typer.BadParameter`` so CLI commands
    get a user-friendly message instead of a traceback.
    """
    try:
        return _infra_open_session(db_path, readonly=readonly)
    except FileNotFoundError:
        raise typer.BadParameter("database not found. Check --db path.") from None


@contextmanager
def open_session_scope(
    db_path: str | None = None, *, readonly: bool = False
) -> Generator[Session, None, None]:
    """SessionScope wrapper that converts missing-DB errors to typer errors."""
    try:
        with SessionScope(db_path, readonly=readonly) as session:
            yield session
    except FileNotFoundError:
        raise typer.BadParameter("database not found. Check --db path.") from None
