"""Shared SQL utilities for infrastructure/db modules."""

from __future__ import annotations

import re
from collections.abc import Iterable

_SQL_IDENTIFIER_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")


def validate_sql_identifier(name: str, *, label: str = "identifier") -> str:
    """Validate that *name* is a safe SQL identifier (no injection)."""
    if not _SQL_IDENTIFIER_RE.match(name):
        raise ValueError(f"invalid SQL {label}: {name!r}")
    return name


def merge_unique_values(*iterables: Iterable[str]) -> list[str]:
    """Merge multiple iterables, preserving order and deduplicating."""
    merged: list[str] = []
    seen: set[str] = set()
    for it in iterables:
        for v in it:
            normalized = str(v)
            if normalized not in seen:
                seen.add(normalized)
                merged.append(normalized)
    return merged


def json_text_value_like_pattern(value: str) -> str:
    """Create a LIKE pattern for JSON text value matching."""
    escaped = (
        str(value).replace("\\", "\\\\").replace('"', '\\"').replace("%", "\\%").replace("_", "\\_")
    )
    return f'%"{escaped}"%'
