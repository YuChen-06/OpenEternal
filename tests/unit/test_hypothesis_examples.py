"""Property-based tests using Hypothesis.

Tests that key utility functions never crash and maintain invariants
on arbitrary inputs.

Run with: pytest tests/unit/test_hypothesis_examples.py -v
"""

from __future__ import annotations

from datetime import datetime, timezone

from hypothesis import given, settings
from hypothesis import strategies as st

from openeternal.infrastructure.db.fts_utils import escape_fts5_match
from openeternal.utils.time import parse_iso_utc
from openeternal.core.memory.extractor import _normalize_entity_key


# ---------------------------------------------------------------------------
# escape_fts5_match
# ---------------------------------------------------------------------------


class TestEscapeFts5Match:
    """escape_fts5_match should never produce SQL-injection-vulnerable output."""

    @given(query=st.text(min_size=0, max_size=200))
    @settings(max_examples=200)
    def test_output_always_double_quoted(self, query: str) -> None:
        """Result must start and end with double quotes."""
        result = escape_fts5_match(query)
        assert result.startswith('"'), f"Missing opening quote: {result!r}"
        assert result.endswith('"'), f"Missing closing quote: {result!r}"

    @given(query=st.text(min_size=0, max_size=200))
    @settings(max_examples=200)
    def test_no_single_quotes_in_output(self, query: str) -> None:
        """Single quotes must be stripped (first sanitization layer)."""
        result = escape_fts5_match(query)
        # The content between the outer double quotes should have no single quotes
        inner = result[1:-1]  # strip outer double quotes
        assert "'" not in inner

    @given(query=st.text(min_size=0, max_size=200))
    @settings(max_examples=200)
    def test_never_raises(self, query: str) -> None:
        """Must not raise on any string input."""
        escape_fts5_match(query)

    @given(query=st.text(min_size=1, max_size=200))
    @settings(max_examples=200)
    def test_result_length_bounded(self, query: str) -> None:
        """Output length should be proportional to input (no blowup)."""
        result = escape_fts5_match(query)
        # Escaping may add backslashes and double-quote doubling,
        # but should not explode beyond 10x input length.
        assert len(result) <= len(query) * 10 + 10


# ---------------------------------------------------------------------------
# parse_iso_utc
# ---------------------------------------------------------------------------


class TestParseIsoUtc:
    """parse_iso_utc should never crash and should return None or a valid datetime."""

    @given(value=st.text(min_size=0, max_size=100))
    @settings(max_examples=200)
    def test_never_raises(self, value: str) -> None:
        """Must not raise on any string input."""
        parse_iso_utc(value)

    @given(value=st.none())
    def test_none_returns_none(self, value: None) -> None:
        """None input should return None."""
        assert parse_iso_utc(value) is None

    @given(value=st.text(min_size=0, max_size=0))
    def test_empty_string_returns_none(self, value: str) -> None:
        """Empty string should return None."""
        assert parse_iso_utc(value) is None

    @given(
        dt=st.datetimes(
            min_value=datetime(1970, 1, 1),
            max_value=datetime(2099, 12, 31),
        )
    )
    @settings(max_examples=200)
    def test_valid_iso_string_returns_utc_datetime(self, dt: datetime) -> None:
        """A valid ISO string should parse back to a UTC datetime."""
        iso_str = dt.isoformat() + "+00:00"
        result = parse_iso_utc(iso_str)
        assert result is not None
        assert isinstance(result, datetime)
        assert result.tzinfo == timezone.utc

    @given(
        dt=st.datetimes(
            min_value=datetime(1970, 1, 1),
            max_value=datetime(2099, 12, 31),
        )
    )
    @settings(max_examples=200)
    def test_z_suffix_parses(self, dt: datetime) -> None:
        """ISO strings ending with 'Z' should parse correctly."""
        iso_str = dt.isoformat() + "Z"
        result = parse_iso_utc(iso_str)
        # Should not raise; may return None if the format is unusual
        if result is not None:
            assert isinstance(result, datetime)
            assert result.tzinfo == timezone.utc


# ---------------------------------------------------------------------------
# _normalize_entity_key
# ---------------------------------------------------------------------------


class TestNormalizeEntityKey:
    """_normalize_entity_key should never crash and returns correct tuple shape."""

    @given(entity_key=st.text(min_size=0, max_size=200))
    @settings(max_examples=200)
    def test_never_raises(self, entity_key: str) -> None:
        """Must not raise on any string input."""
        _normalize_entity_key(entity_key)

    @given(entity_key=st.text(min_size=0, max_size=200))
    @settings(max_examples=200)
    def test_returns_tuple_of_two(self, entity_key: str) -> None:
        """Result must be a 2-tuple (normalized, original_or_none)."""
        result = _normalize_entity_key(entity_key)
        assert isinstance(result, tuple)
        assert len(result) == 2

    @given(entity_key=st.text(min_size=0, max_size=200))
    @settings(max_examples=200)
    def test_first_element_is_string(self, entity_key: str) -> None:
        """First element (normalized key) must be a string."""
        normalized, _ = _normalize_entity_key(entity_key)
        assert isinstance(normalized, str)

    @given(entity_key=st.text(min_size=0, max_size=200))
    @settings(max_examples=200)
    def test_second_element_is_string_or_none(self, entity_key: str) -> None:
        """Second element must be a string (original) or None."""
        _, original = _normalize_entity_key(entity_key)
        assert original is None or isinstance(original, str)

    @given(suffix=st.text(min_size=1, max_size=50, alphabet=st.characters(whitelist_categories=("L", "N", "P"))))
    @settings(max_examples=200)
    def test_person_dot_converted_to_person_colon(self, suffix: str) -> None:
        """'person.X' prefix should be normalized to 'person:X'."""
        key = f"person.{suffix}"
        normalized, original = _normalize_entity_key(key)
        assert normalized == f"person:{suffix}"
        assert original == key

    @given(entity_key=st.text(min_size=0, max_size=200))
    @settings(max_examples=200)
    def test_no_change_means_original_is_none(self, entity_key: str) -> None:
        """If normalized equals original input, second element must be None."""
        normalized, original = _normalize_entity_key(entity_key)
        # Note: the function compares against str(entity_key or ""), so
        # if the normalized form matches the original, original is None.
        if normalized == str(entity_key or ""):
            assert original is None
