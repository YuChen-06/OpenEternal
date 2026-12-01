"""FTS5 security utilities.

Security function — single source. See RULES.md §security.
"""

from __future__ import annotations


def sanitize_fts_query(query: str) -> str:
    """Strip single quotes from user input to prevent FTS5 injection."""
    return query.replace("'", "")


def escape_fts5_match(query: str) -> str:
    """Escape special FTS5 characters for safe MATCH query construction.

    This is the second layer of defense after sanitize_fts_query().
    Wraps the result in double quotes for phrase matching.
    """
    # First layer: strip single quotes
    sanitized = sanitize_fts_query(query)

    # Second layer: escape FTS5 special characters
    escaped = sanitized
    # Strip backslashes first -- they conflict with double-quote escaping
    # inside FTS5 phrase syntax and have no user-meaningful search value.
    escaped = escaped.replace("\\", "")
    escaped = escaped.replace('"', '""')  # double quotes (inside phrase)
    escaped = escaped.replace("*", "\\*")  # wildcard
    escaped = escaped.replace("+", "\\+")  # proximity
    escaped = escaped.replace("-", "\\-")  # not operator
    escaped = escaped.replace("^", "\\^")  # boost
    escaped = escaped.replace("(", "\\(")  # phrase
    escaped = escaped.replace(")", "\\)")  # phrase
    escaped = escaped.replace(":", "\\:")  # column filter

    # Case-insensitive boolean operator escaping
    # Use word boundary matching to avoid corrupting words like "SANDAL".
    # Use a lambda replacement to avoid re.sub interpreting backslash
    # sequences in the replacement string.
    import re

    for op in ["AND", "OR", "NOT", "NEAR"]:
        escaped = re.sub(
            r"\b" + op + r"\b",
            lambda m, _op=op: "\\" + _op,  # type: ignore[misc]
            escaped,
            flags=re.IGNORECASE,
        )

    # Wrap in double quotes for phrase matching
    return f'"{escaped}"'
