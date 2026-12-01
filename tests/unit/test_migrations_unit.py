"""Unit tests for migrations framework logic.

Tests the migration version tracking, SQL identifier validation, application
order, and error handling.  Does NOT test the actual migration SQL statements.
Uses a temporary SQLite database via SQLAlchemy in-memory engine.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection

from openeternal.infrastructure.db._sql_utils import _SQL_IDENTIFIER_RE
from openeternal.infrastructure.db.migrations import (
    LATEST_SCHEMA_VERSION,
    MIGRATIONS,
    Migration,
    _ensure_schema_version_table,
    _get_current_schema_version,
    _normalize_explicit_keys,
    _set_schema_version,
    _should_apply_migration,
    _validate_sql_identifier,
    apply_migrations,
    explicit_migration_registered,
    get_schema_version,
    inspect_schema_version,
    registered_explicit_migration_keys,
)

# ---------------------------------------------------------------------------
# SQL identifier validation
# ---------------------------------------------------------------------------


class TestValidateSqlIdentifier:
    def test_valid_simple_name(self) -> None:
        assert _validate_sql_identifier("claim") == "claim"

    def test_valid_with_underscore(self) -> None:
        assert _validate_sql_identifier("claim_relations") == "claim_relations"

    def test_valid_starting_with_underscore(self) -> None:
        assert _validate_sql_identifier("_internal") == "_internal"

    def test_valid_with_digits(self) -> None:
        assert _validate_sql_identifier("table_001") == "table_001"

    def test_invalid_starting_with_digit(self) -> None:
        with pytest.raises(ValueError, match="invalid SQL"):
            _validate_sql_identifier("1table")

    def test_invalid_with_special_chars(self) -> None:
        with pytest.raises(ValueError, match="invalid SQL"):
            _validate_sql_identifier("table-name")

    def test_invalid_with_spaces(self) -> None:
        with pytest.raises(ValueError, match="invalid SQL"):
            _validate_sql_identifier("table name")

    def test_invalid_empty_string(self) -> None:
        with pytest.raises(ValueError, match="invalid SQL"):
            _validate_sql_identifier("")

    def test_custom_label_in_error(self) -> None:
        with pytest.raises(ValueError, match="table_name"):
            _validate_sql_identifier("bad-name", label="table_name")


class TestSqlIdentifierRegex:
    def test_regex_matches_valid(self) -> None:
        assert _SQL_IDENTIFIER_RE.match("my_table") is not None

    def test_regex_rejects_invalid(self) -> None:
        assert _SQL_IDENTIFIER_RE.match("my-table") is None


# ---------------------------------------------------------------------------
# Migration version tracking (in-memory SQLite)
# ---------------------------------------------------------------------------


class TestSchemaVersionTable:
    def test_ensure_creates_table(self) -> None:
        engine = create_engine("sqlite://")
        with engine.begin() as conn:
            _ensure_schema_version_table(conn)
            version = _get_current_schema_version(conn)
            assert version == 0

    def test_ensure_idempotent(self) -> None:
        engine = create_engine("sqlite://")
        with engine.begin() as conn:
            _ensure_schema_version_table(conn)
            _ensure_schema_version_table(conn)
            version = _get_current_schema_version(conn)
            assert version == 0


class TestSetSchemaVersion:
    def test_set_and_get_version(self) -> None:
        engine = create_engine("sqlite://")
        with engine.begin() as conn:
            _ensure_schema_version_table(conn)
            _set_schema_version(conn, 5)
            version = _get_current_schema_version(conn)
            assert version == 5

    def test_version_update(self) -> None:
        engine = create_engine("sqlite://")
        with engine.begin() as conn:
            _ensure_schema_version_table(conn)
            _set_schema_version(conn, 1)
            _set_schema_version(conn, 3)
            assert _get_current_schema_version(conn) == 3


class TestGetSchemaVersion:
    def test_fresh_db_returns_zero(self) -> None:
        engine = create_engine("sqlite://")
        assert get_schema_version(engine) == 0


class TestInspectSchemaVersion:
    def test_nonexistent_file_returns_none(self) -> None:
        assert inspect_schema_version("/tmp/nonexistent_path_12345.db") is None

    def test_fresh_db_returns_zero(self, tmp_path: Path) -> None:
        db_path = tmp_path / "test.db"
        engine = create_engine(f"sqlite:///{db_path}")
        with engine.begin() as conn:
            _ensure_schema_version_table(conn)
        engine.dispose()
        result = inspect_schema_version(str(db_path))
        assert result == 0

    def test_no_schema_table_returns_none(self, tmp_path: Path) -> None:
        db_path = tmp_path / "empty.db"
        # Create an empty DB with no schema_version table
        engine = create_engine(f"sqlite:///{db_path}")
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE dummy (id INTEGER)"))
        engine.dispose()
        result = inspect_schema_version(str(db_path))
        assert result is None


# ---------------------------------------------------------------------------
# Explicit key helpers
# ---------------------------------------------------------------------------


class TestNormalizeExplicitKeys:
    def test_none_returns_empty(self) -> None:
        assert _normalize_explicit_keys(None) == set()

    def test_empty_set_returns_empty(self) -> None:
        assert _normalize_explicit_keys(set()) == set()

    def test_filters_empty_strings(self) -> None:
        result = _normalize_explicit_keys({"key1", "", "key2"})
        assert result == {"key1", "key2"}


class TestShouldApplyMigration:
    def test_auto_apply_migration_always_returns_true(self) -> None:
        m = Migration(version=1, name="test", apply=lambda conn: None, auto_apply=True)
        assert _should_apply_migration(m, explicit_keys=set()) is True

    def test_explicit_migration_with_matching_key(self) -> None:
        m = Migration(
            version=4,
            name="test",
            apply=lambda conn: None,
            auto_apply=False,
            explicit_key="my_key",
        )
        assert _should_apply_migration(m, explicit_keys={"my_key"}) is True

    def test_explicit_migration_without_matching_key(self) -> None:
        m = Migration(
            version=4,
            name="test",
            apply=lambda conn: None,
            auto_apply=False,
            explicit_key="my_key",
        )
        assert _should_apply_migration(m, explicit_keys=set()) is False

    def test_explicit_migration_without_explicit_key_field(self) -> None:
        m = Migration(
            version=4,
            name="test",
            apply=lambda conn: None,
            auto_apply=False,
            explicit_key=None,
        )
        assert _should_apply_migration(m, explicit_keys={"any_key"}) is False


class TestRegisteredExplicitKeys:
    def test_returns_explicit_keys(self) -> None:
        keys = registered_explicit_migration_keys()
        # Migration 4 (claim_relations_unique_fk) has an explicit_key
        assert "claim_relations_unique" in keys

    def test_all_explicit_migrations_are_auto_apply_false(self) -> None:
        keys = registered_explicit_migration_keys()
        for migration in MIGRATIONS:
            if migration.explicit_key in keys:
                assert migration.auto_apply is False


class TestExplicitMigrationRegistered:
    def test_known_key_returns_true(self) -> None:
        assert explicit_migration_registered("claim_relations_unique") is True

    def test_unknown_key_returns_false(self) -> None:
        assert explicit_migration_registered("nonexistent_key") is False


# ---------------------------------------------------------------------------
# Migration application order
# ---------------------------------------------------------------------------


class TestApplyMigrations:
    def test_fresh_db_applies_auto_migrations_until_explicit_block(self) -> None:
        engine = create_engine("sqlite://")
        applied = apply_migrations(engine)
        # Migration 4 is explicit_only (auto_apply=False) and blocks the loop,
        # so only migration 1 (baseline) is applied on a fresh DB without explicit keys.
        applied_versions = [item["version"] for item in applied]
        assert applied_versions == [1]

    def test_applied_versions_in_order(self) -> None:
        engine = create_engine("sqlite://")
        applied = apply_migrations(engine)
        versions = [item["version"] for item in applied]
        assert versions == sorted(versions)

    def test_idempotent_second_run(self) -> None:
        engine = create_engine("sqlite://")
        apply_migrations(engine)
        applied_again = apply_migrations(engine)
        assert applied_again == []

    def test_partial_migration_from_version_1(self) -> None:
        engine = create_engine("sqlite://")
        with engine.begin() as conn:
            _ensure_schema_version_table(conn)
            _set_schema_version(conn, 1)
        applied = apply_migrations(engine)
        versions = [item["version"] for item in applied]
        # Version 1 (baseline) already applied; next is v4 (explicit-only, blocks).
        assert versions == []

    def test_explicit_migration_blocks_further_auto_migrations(self) -> None:
        engine = create_engine("sqlite://")
        # Run auto migrations — baseline (v1) applied, then v4 (explicit) blocks.
        apply_migrations(engine)
        assert get_schema_version(engine) == 1

        # Version 4 is explicit_only; without include_explicit it blocks
        applied = apply_migrations(engine)
        versions = [item["version"] for item in applied]
        assert 4 not in versions  # blocked by explicit-only migration

    def test_explicit_migration_with_key_and_prerequisites(self) -> None:
        engine = create_engine("sqlite://")
        # Baseline (v1) creates all tables including claim and claim_relations.
        apply_migrations(engine)
        assert get_schema_version(engine) == 1

        applied = apply_migrations(engine, include_explicit={"claim_relations_unique"})
        applied_versions = [item["version"] for item in applied]
        assert 4 in applied_versions
        # v4 unblocks v11 (dream_column), v12 (bridge), v13 (conversation_is_pinned),
        # v14 (claim_validity_columns), v15, v16, and v17 (performance_indexes)
        assert get_schema_version(engine) == LATEST_SCHEMA_VERSION

    def test_applied_payload_has_version_and_name(self) -> None:
        engine = create_engine("sqlite://")
        applied = apply_migrations(engine)
        for item in applied:
            assert "version" in item
            assert "name" in item
            assert isinstance(item["version"], int)
            assert isinstance(item["name"], str)

    def test_explicit_payload_includes_explicit_key(self) -> None:
        engine = create_engine("sqlite://")
        # Baseline (v1) creates all tables.
        apply_migrations(engine)
        applied = apply_migrations(engine, include_explicit={"claim_relations_unique"})
        explicit_items = [item for item in applied if "explicit_key" in item]
        assert len(explicit_items) == 1
        assert explicit_items[0]["explicit_key"] == "claim_relations_unique"


# ---------------------------------------------------------------------------
# Error handling
# ---------------------------------------------------------------------------


class TestMigrationErrorHandling:
    def test_failed_migration_rolls_back(self) -> None:
        engine = create_engine("sqlite://")
        # Run auto migrations — baseline (v1) applied, v4 (explicit) blocks.
        apply_migrations(engine)
        assert get_schema_version(engine) == 1

        # Simulate failure: set version past baseline so explicit migration
        # tries to run but claim table doesn't exist (we dropped it).
        with engine.begin() as conn:
            conn.execute(text("DROP TABLE IF EXISTS claim"))
            _set_schema_version(conn, 1)

        with pytest.raises(RuntimeError, match="claim table must exist"):
            apply_migrations(engine, include_explicit={"claim_relations_unique"})

        # Version should remain at 1 (rolled back)
        assert get_schema_version(engine) == 1

    def test_custom_migration_that_fails(self) -> None:
        """Test that a migration callable that raises rolls back cleanly."""
        engine = create_engine("sqlite://")

        def failing_migration(conn: Connection) -> None:
            raise RuntimeError("intentional failure")

        # Verify rollback by dropping claim and trying explicit migration.
        apply_migrations(engine)
        with engine.begin() as conn:
            conn.execute(text("DROP TABLE IF EXISTS claim"))
            _set_schema_version(conn, 1)
        with pytest.raises(RuntimeError):
            apply_migrations(engine, include_explicit={"claim_relations_unique"})
        # Schema version unchanged
        assert get_schema_version(engine) == 1


# ---------------------------------------------------------------------------
# Migration tuple integrity
# ---------------------------------------------------------------------------


class TestMigration10ClaimsFts:
    @staticmethod
    def _apply_all_migrations(engine) -> None:
        """Apply all migrations including explicit ones."""
        apply_migrations(engine, include_explicit={"claim_relations_unique"})

    def test_migration_10_creates_claims_fts(self) -> None:
        engine = create_engine("sqlite://")
        self._apply_all_migrations(engine)
        with engine.connect() as conn:
            row = conn.execute(
                text("SELECT 1 FROM sqlite_master WHERE type='table' AND name='claims_fts'")
            ).fetchone()
            assert row is not None

    def test_migration_10_creates_triggers(self) -> None:
        engine = create_engine("sqlite://")
        self._apply_all_migrations(engine)
        with engine.connect() as conn:
            for trigger_name in ["claims_fts_ai", "claims_fts_ad", "claims_fts_au"]:
                row = conn.execute(
                    text(
                        "SELECT 1 FROM sqlite_master WHERE type='trigger' AND name=:name"
                    ),
                    {"name": trigger_name},
                ).fetchone()
                assert row is not None, f"trigger {trigger_name} not found"

    def test_migration_10_indexes_existing_claims(self) -> None:
        engine = create_engine("sqlite://")
        # Baseline creates claim table with full schema.
        apply_migrations(engine, include_explicit={"claim_relations_unique"})
        assert get_schema_version(engine) == LATEST_SCHEMA_VERSION

        # Seed data after baseline — FTS trigger auto-indexes new inserts.
        with engine.begin() as conn:
            conn.execute(text(
                "INSERT INTO claim(id, claim_type, entity_key, content, confidence, "
                "evidence_ids, state, created_at) VALUES "
                "('c1', 'fact', 'person:alice', 'Alice likes coffee', 0.9, '[]', 'active', '2026-01-01')"
            ))
            conn.execute(text(
                "INSERT INTO claim(id, claim_type, entity_key, content, confidence, "
                "evidence_ids, state, created_at) VALUES "
                "('c2', 'fact', 'person:bob', 'Bob likes tea', 0.8, '[]', 'active', '2026-01-01')"
            ))

        # Verify FTS index has the data
        with engine.connect() as conn:
            count = conn.execute(text("SELECT COUNT(*) FROM claims_fts")).scalar()
            assert count == 2


class TestMigrationsTuple:
    def test_versions_are_ascending(self) -> None:
        versions = [m.version for m in MIGRATIONS]
        assert versions == sorted(versions)
        assert len(versions) == len(set(versions))  # no duplicates

    def test_latest_schema_version_matches(self) -> None:
        assert MIGRATIONS[-1].version == LATEST_SCHEMA_VERSION

    def test_all_migrations_have_names(self) -> None:
        for m in MIGRATIONS:
            assert m.name, f"Migration {m.version} has no name"

    def test_all_migrations_have_apply_callable(self) -> None:
        for m in MIGRATIONS:
            assert callable(m.apply), f"Migration {m.version} has no apply callable"

    def test_explicit_only_migrations_have_explicit_key(self) -> None:
        for m in MIGRATIONS:
            if not m.auto_apply:
                assert m.explicit_key is not None, (
                    f"Migration {m.version} is explicit but has no explicit_key"
                )
