"""Tests for openeternal.utils.time"""

from __future__ import annotations

from openeternal.utils.time import parse_time_filter, utc_from_timestamp_iso, utc_now_iso


def test_utc_now_iso_format() -> None:
    """utc_now_iso() returns ISO 8601 ending with 'Z'."""
    result = utc_now_iso()
    assert result.endswith("Z"), f"Expected trailing Z, got: {result}"
    # Should not contain microseconds
    assert "." not in result, f"Unexpected microseconds in: {result}"


def test_utc_now_iso_roundtrip() -> None:
    """utc_now_iso() result can be parsed back as a datetime."""
    from datetime import datetime

    result = utc_now_iso()
    dt = datetime.fromisoformat(result.replace("Z", "+00:00"))
    assert dt.tzinfo is not None


def test_utc_from_timestamp_iso_zero() -> None:
    """Timestamp 0 should produce the Unix epoch."""
    result = utc_from_timestamp_iso(0.0)
    assert result == "1970-01-01T00:00:00Z"


def test_utc_from_timestamp_iso_known_value() -> None:
    """A known timestamp produces the expected ISO string."""
    # 2024-01-15 12:40:00 UTC = 1705322400
    result = utc_from_timestamp_iso(1705322400.0)
    assert result == "2024-01-15T12:40:00Z"


def test_parse_time_filter_date_only_start() -> None:
    """Date-only input with is_end=False yields midnight UTC."""
    result = parse_time_filter("2024-06-15", is_end=False)
    assert result == "2024-06-15T00:00:00Z"


def test_parse_time_filter_date_only_end() -> None:
    """Date-only input with is_end=True yields 23:59:59 UTC."""
    result = parse_time_filter("2024-06-15", is_end=True)
    assert result == "2024-06-15T23:59:59Z"


def test_parse_time_filter_full_iso() -> None:
    """Full ISO datetime is normalized to UTC with Z suffix."""
    result = parse_time_filter("2024-06-15T14:30:00+00:00")
    assert result == "2024-06-15T14:30:00Z"


def test_parse_time_filter_z_suffix() -> None:
    """ISO string with Z suffix is handled correctly."""
    result = parse_time_filter("2024-06-15T14:30:00Z")
    assert result == "2024-06-15T14:30:00Z"


def test_parse_time_filter_strips_whitespace() -> None:
    """Leading/trailing whitespace is stripped."""
    result = parse_time_filter("  2024-06-15  ", is_end=False)
    assert result == "2024-06-15T00:00:00Z"


def test_parse_time_filter_invalid_returns_none() -> None:
    """Invalid format returns None."""
    result = parse_time_filter("not-a-date")
    assert result is None


def test_parse_time_filter_empty_returns_none() -> None:
    """Empty or whitespace-only input returns None."""
    assert parse_time_filter("") is None
    assert parse_time_filter("   ") is None
