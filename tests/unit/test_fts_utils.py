"""Tests for FTS5 query sanitization and escaping."""

from __future__ import annotations

import pytest

from openeternal.infrastructure.db.fts_utils import escape_fts5_match, sanitize_fts_query


# ---------------------------------------------------------------------------
# sanitize_fts_query
# ---------------------------------------------------------------------------


class TestSanitizeFtsQuery:
    """Tests for sanitize_fts_query function."""

    def test_strips_single_quotes(self):
        assert sanitize_fts_query("hello'world") == "helloworld"

    def test_strips_multiple_single_quotes(self):
        assert sanitize_fts_query("it's a test") == "its a test"

    def test_empty_string(self):
        assert sanitize_fts_query("") == ""

    def test_no_quotes(self):
        assert sanitize_fts_query("hello world") == "hello world"

    def test_only_quotes(self):
        assert sanitize_fts_query("''''") == ""

    def test_unicode_preserved(self):
        assert sanitize_fts_query("你好世界") == "你好世界"

    def test_special_chars_preserved(self):
        assert sanitize_fts_query('hello"world\\*+') == 'hello"world\\*+'


# ---------------------------------------------------------------------------
# escape_fts5_match
# ---------------------------------------------------------------------------


class TestEscapeFts5Match:
    """Tests for escape_fts5_match function."""

    def test_wraps_in_double_quotes(self):
        result = escape_fts5_match("hello")
        assert result.startswith('"') and result.endswith('"')

    def test_strips_backslash(self):
        """Backslashes should be stripped from FTS5 queries."""
        result = escape_fts5_match("hello\\world")
        assert "\\" not in result
        assert "helloworld" in result

    def test_escapes_double_quotes(self):
        result = escape_fts5_match('say "hello"')
        assert '""' in result

    def test_escapes_wildcard(self):
        result = escape_fts5_match("test*")
        assert "\\*" in result

    def test_escapes_boolean_operators(self):
        result = escape_fts5_match("A AND B OR C NOT D")
        assert "\\AND" in result
        assert "\\OR" in result
        assert "\\NOT" in result

    def test_escapes_column_filter(self):
        result = escape_fts5_match("entity_key:test")
        assert "\\:" in result

    def test_escapes_proximity(self):
        result = escape_fts5_match("hello NEAR world")
        assert "\\NEAR" in result

    def test_injection_attempt_neutralized(self):
        # Attempt FTS5 injection via boolean operator
        injection = '" OR 1=1 --'
        result = escape_fts5_match(injection)
        # Should be safely escaped and quoted
        assert '""' in result  # double quotes escaped
        assert "\\-" in result  # dash escaped

    def test_empty_input(self):
        result = escape_fts5_match("")
        assert result == '""'

    def test_unicode_preserved(self):
        result = escape_fts5_match("你好世界")
        assert "你好世界" in result

    def test_strips_single_quotes_first(self):
        """sanitize_fts_query is called first inside escape_fts5_match."""
        result = escape_fts5_match("it's")
        # single quote is stripped, then rest is escaped
        assert "'" not in result
        assert "its" in result

    def test_plus_sign_escaped(self):
        result = escape_fts5_match("a+b")
        assert "\\+" in result

    def test_caret_escaped(self):
        result = escape_fts5_match("a^b")
        assert "\\^" in result

    def test_parens_escaped(self):
        result = escape_fts5_match("a(b)c")
        assert "\\(" in result
        assert "\\)" in result
