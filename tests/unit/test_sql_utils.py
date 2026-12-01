"""Security tests for _sql_utils.validate_sql_identifier."""

from __future__ import annotations

import pytest

from openeternal.infrastructure.db._sql_utils import validate_sql_identifier


class TestValidateSqlIdentifier:
    """Test SQL injection prevention at the identifier boundary."""

    def test_valid_simple(self) -> None:
        assert validate_sql_identifier("users") == "users"

    def test_valid_with_underscore(self) -> None:
        assert validate_sql_identifier("claim_relations") == "claim_relations"

    def test_valid_starting_with_underscore(self) -> None:
        assert validate_sql_identifier("_internal") == "_internal"

    def test_valid_with_digits(self) -> None:
        assert validate_sql_identifier("table_123") == "table_123"

    def test_injection_semicolon(self) -> None:
        with pytest.raises(ValueError, match="invalid SQL"):
            validate_sql_identifier("users; DROP TABLE users")

    def test_injection_space(self) -> None:
        with pytest.raises(ValueError, match="invalid SQL"):
            validate_sql_identifier("users DROP")

    def test_injection_quotes(self) -> None:
        with pytest.raises(ValueError, match="invalid SQL"):
            validate_sql_identifier("users'--")

    def test_injection_backslash(self) -> None:
        with pytest.raises(ValueError, match="invalid SQL"):
            validate_sql_identifier("users\\")

    def test_injection_null_byte(self) -> None:
        with pytest.raises(ValueError, match="invalid SQL"):
            validate_sql_identifier("users\x00")

    def test_injection_empty_string(self) -> None:
        with pytest.raises(ValueError, match="invalid SQL"):
            validate_sql_identifier("")

    def test_injection_starting_with_digit(self) -> None:
        with pytest.raises(ValueError, match="invalid SQL"):
            validate_sql_identifier("1table")

    def test_injection_dash(self) -> None:
        with pytest.raises(ValueError, match="invalid SQL"):
            validate_sql_identifier("table-name")

    def test_injection_dot(self) -> None:
        with pytest.raises(ValueError, match="invalid SQL"):
            validate_sql_identifier("schema.table")

    def test_injection_star(self) -> None:
        with pytest.raises(ValueError, match="invalid SQL"):
            validate_sql_identifier("*")

    def test_injection_or_true(self) -> None:
        with pytest.raises(ValueError, match="invalid SQL"):
            validate_sql_identifier("' OR '1'='1")

    def test_custom_label(self) -> None:
        with pytest.raises(ValueError, match="invalid SQL table"):
            validate_sql_identifier("bad name", label="table")
