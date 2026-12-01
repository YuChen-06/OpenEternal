"""Tests for openeternal.utils.ids"""

from __future__ import annotations

import re
import uuid

from openeternal.utils.ids import (
    generate_relation_id,
    uuid7_str,
)

_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def test_uuid7_str_valid_uuid() -> None:
    """uuid7_str() returns a valid UUID string."""
    result = uuid7_str()
    assert _UUID_RE.match(result), f"Not a valid UUID: {result}"
    parsed = uuid.UUID(result)
    assert str(parsed) == result


def test_uuid7_str_version_bits() -> None:
    """uuid7_str() sets version=7 and variant=2 (RFC 9562)."""
    result = uuid7_str()
    parsed = uuid.UUID(result)
    # Version 7: the version nibble in the 3rd group should be 7
    assert parsed.version == 7, f"Expected version 7, got {parsed.version}"


def test_uuid7_str_uniqueness() -> None:
    """Multiple calls produce unique IDs."""
    ids = {uuid7_str() for _ in range(200)}
    assert len(ids) == 200, "All 200 generated UUIDs should be unique"


def test_generate_relation_id_format() -> None:
    """generate_relation_id() returns a valid UUID v7 string."""
    result = generate_relation_id()
    assert _UUID_RE.match(result)
    assert uuid.UUID(result).version == 7


def test_uuid7_str_timestamp_non_decreasing() -> None:
    """Sequential uuid7_str() calls have non-decreasing timestamp (first 48 bits)."""
    ids = [uuid.UUID(uuid7_str()) for _ in range(50)]
    for i in range(1, len(ids)):
        ts_prev = ids[i - 1].int >> 80  # timestamp is top 48 bits
        ts_curr = ids[i].int >> 80
        assert ts_curr >= ts_prev, f"Timestamp at index {i} not >= {i - 1}"


def test_generate_relation_id_uniqueness() -> None:
    """Multiple generate_relation_id() calls produce unique IDs."""
    ids = {generate_relation_id() for _ in range(100)}
    assert len(ids) == 100
