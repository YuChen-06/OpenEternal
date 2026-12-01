"""Tests for openeternal.infrastructure.paths"""

from __future__ import annotations

from pathlib import Path

import pytest

from openeternal.infrastructure.paths import (
    get_data_dir,
    get_db_dir,
    get_exports_dir,
    get_log_dir,
    get_qdrant_path,
    get_sources_dir,
    get_sqlite_db_path,
    get_state_dir,
)


def test_get_data_dir_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Default data dir is .openeternal relative to cwd."""
    monkeypatch.delenv("OPENETERNAL_DATA_DIR", raising=False)
    # get_data_dir uses cwd-relative ".openeternal", so we just check it returns a Path
    result = get_data_dir()
    assert isinstance(result, Path)
    assert result.exists()


def test_get_data_dir_env_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """OPENETERNAL_DATA_DIR env var overrides the default."""
    target = tmp_path / "custom_data"
    monkeypatch.setenv("OPENETERNAL_DATA_DIR", str(target))
    result = get_data_dir()
    assert result == target
    assert result.exists()


def test_get_db_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """get_db_dir returns a 'db' subdirectory under data dir."""
    monkeypatch.setenv("OPENETERNAL_DATA_DIR", str(tmp_path / "data"))
    result = get_db_dir()
    assert result.name == "db"
    assert result.parent.name == "data"
    assert result.exists()


def test_get_log_dir_creates_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """get_log_dir creates the 'logs' subdirectory."""
    monkeypatch.setenv("OPENETERNAL_DATA_DIR", str(tmp_path / "data"))
    result = get_log_dir()
    assert result.name == "logs"
    assert result.exists()


def test_get_state_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """get_state_dir returns a 'state' subdirectory under data dir."""
    monkeypatch.setenv("OPENETERNAL_DATA_DIR", str(tmp_path / "data"))
    result = get_state_dir()
    assert result.name == "state"
    assert result.exists()


def test_get_sqlite_db_path_cli_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """CLI-provided db path takes precedence."""
    db_file = tmp_path / "custom.db"
    result = get_sqlite_db_path(str(db_file))
    assert result == db_file.resolve()


def test_get_sqlite_db_path_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Default sqlite path is under data_dir/db/openeternal.db."""
    monkeypatch.setenv("OPENETERNAL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("OPENETERNAL_DB_PATH", raising=False)
    result = get_sqlite_db_path(None)
    assert result.name == "openeternal.db"
    assert "db" in result.parts


def test_get_sqlite_db_path_env_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """OPENETERNAL_DB_PATH env var overrides the default."""
    custom = tmp_path / "env_override.db"
    monkeypatch.setenv("OPENETERNAL_DB_PATH", str(custom))
    result = get_sqlite_db_path(None)
    assert result == custom.resolve()


def test_get_exports_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """get_exports_dir returns an 'exports' subdirectory under data dir."""
    monkeypatch.setenv("OPENETERNAL_DATA_DIR", str(tmp_path / "data"))
    result = get_exports_dir()
    assert result.name == "exports"
    assert result.exists()


def test_get_sources_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """get_sources_dir returns a 'sources' subdirectory under data dir."""
    monkeypatch.setenv("OPENETERNAL_DATA_DIR", str(tmp_path / "data"))
    result = get_sources_dir()
    assert result.name == "sources"
    assert result.exists()


def test_get_qdrant_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """get_qdrant_path returns a qdrant-related subdirectory under data dir."""
    monkeypatch.setenv("OPENETERNAL_DATA_DIR", str(tmp_path / "data"))
    result = get_qdrant_path()
    assert result.exists()
