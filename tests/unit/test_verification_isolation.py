"""Synthetic canonical regression tests for ISO-001.

These tests intentionally expose the pre-ISO-001 boundary failures. They use
only temporary synthetic roots; no real user data root is involved.
"""

from __future__ import annotations

import asyncio
import os
import sqlite3
from pathlib import Path

import pytest

from openeternal.infrastructure import verification
from openeternal.infrastructure.db.diagnostics import backup_database
from openeternal.infrastructure.paths import get_data_dir


def _make_sqlite_db(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE marker (value TEXT NOT NULL)")
        connection.execute("INSERT INTO marker(value) VALUES ('synthetic')")


def test_db_only_override_must_not_write_backup_to_canonical_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    canonical = tmp_path / "synthetic-canonical"
    shadow_db = tmp_path / "synthetic-shadow" / "data" / "db" / "openeternal.db"
    _make_sqlite_db(shadow_db)
    monkeypatch.setattr(verification, "_CANONICAL_GUARD", (canonical.resolve(),))
    monkeypatch.setenv("OPENETERNAL_DATA_DIR", str(canonical))
    monkeypatch.setenv("OPENETERNAL_DB_PATH", str(shadow_db))

    with pytest.raises(RuntimeError, match="verification.*canonical|canonical.*verification"):
        backup_database()

    assert not (canonical / "exports" / "backups").exists(), (
        "DB-only override leaked backup into canonical data root"
    )


def test_web_startup_retention_must_not_delete_canonical_backup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    canonical = tmp_path / "synthetic-canonical"
    shadow_db = tmp_path / "synthetic-shadow" / "data" / "db" / "openeternal.db"
    _make_sqlite_db(shadow_db)
    backup_dir = canonical / "exports" / "backups"
    backup_dir.mkdir(parents=True)
    newest = backup_dir / "newest.db"
    stale = backup_dir / "canonical-canary.db"
    _make_sqlite_db(newest)
    _make_sqlite_db(stale)
    os.utime(newest, (200, 200))
    os.utime(stale, (100, 100))

    monkeypatch.setenv("OPENETERNAL_DATA_DIR", str(canonical))
    monkeypatch.setenv("OPENETERNAL_DB_PATH", str(shadow_db))
    monkeypatch.setattr(verification, "_CANONICAL_GUARD", (canonical.resolve(),))
    from openeternal.infrastructure.config import AppConfig, BackupConfig

    monkeypatch.setattr(
        "openeternal.infrastructure.config.load_config",
        lambda: AppConfig(backup=BackupConfig(interval_hours=9999, max_backups=1)),
    )

    from web.server.main import auto_backup_on_startup

    asyncio.run(auto_backup_on_startup())

    assert stale.exists(), "startup retention deleted a canonical canary backup"


def test_web_retention_deletes_only_owned_auto_backups(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "shadow-data"
    db = data / "db" / "openeternal.db"
    _make_sqlite_db(db)
    backup_dir = data / "exports" / "backups"
    backup_dir.mkdir(parents=True)
    owned = backup_dir / "openeternal-20200101T000000Z.db"
    foreign = backup_dir / "user-canary.db"
    owned.write_text("owned", encoding="utf-8")
    foreign.write_text("foreign", encoding="utf-8")
    os.utime(owned, (100, 100))
    os.utime(foreign, (100, 100))
    monkeypatch.setenv("OPENETERNAL_DATA_DIR", str(data))
    monkeypatch.setenv("OPENETERNAL_DB_PATH", str(db))
    from openeternal.infrastructure.config import AppConfig, BackupConfig

    monkeypatch.setattr(
        "openeternal.infrastructure.config.load_config",
        lambda: AppConfig(backup=BackupConfig(interval_hours=9999, max_backups=1)),
    )

    from web.server.main import auto_backup_on_startup

    asyncio.run(auto_backup_on_startup())

    assert foreign.exists()
    assert not owned.exists()


def test_isolated_environment_rejects_shadow_inside_canonical(tmp_path: Path) -> None:
    canonical = tmp_path / "canonical"
    with pytest.raises(RuntimeError, match="roots overlap"):
        verification.create_isolated_environment(
            run_root=canonical / "verification-run",
            base_environment={"OPENETERNAL_DATA_DIR": str(canonical)},
        )


def test_isolated_environment_contains_all_workload_paths(tmp_path: Path) -> None:
    isolated = verification.create_isolated_environment(
        run_root=tmp_path / "verification-run",
        base_environment={"OPENETERNAL_DATA_DIR": str(tmp_path / "canonical")},
    )

    verification.assert_isolated_environment(
        isolated.env, shadow=isolated.roots.shadow, artifact=isolated.roots.artifact
    )
    assert Path(isolated.env["OPENETERNAL_DATA_DIR"]).is_relative_to(isolated.roots.shadow)
    assert Path(isolated.env["OPENETERNAL_DB_PATH"]).is_relative_to(isolated.roots.shadow)


def test_shadow_default_survives_data_env_removal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shadow = tmp_path / "verification-run" / "shadow"
    monkeypatch.setenv("OPENETERNAL_VERIFICATION_MODE", "shadow")
    monkeypatch.setenv("OPENETERNAL_SHADOW_ROOT", str(shadow))
    monkeypatch.delenv("OPENETERNAL_DATA_DIR", raising=False)

    assert get_data_dir() == (shadow / "data").resolve()


def test_cleanup_rejects_path_outside_run(tmp_path: Path) -> None:
    run_root = tmp_path / "verification-run"
    outside = tmp_path / "outside.txt"
    outside.write_text("must remain", encoding="utf-8")

    with pytest.raises(RuntimeError, match="outside verification run"):
        verification.remove_owned_path(outside, run_root=run_root)
    assert outside.read_text(encoding="utf-8") == "must remain"


def test_manifest_detects_canonical_mutation(tmp_path: Path) -> None:
    canonical = tmp_path / "canonical"
    canonical.mkdir()
    canary = canonical / "canary.txt"
    canary.write_text("before", encoding="utf-8")

    before = verification.capture_manifest((canonical,))
    canary.write_text("after", encoding="utf-8")
    (canonical / "added.txt").write_text("added", encoding="utf-8")
    after = verification.capture_manifest((canonical,))

    differences = verification.compare_manifests(before, after)
    assert {item["kind"] for item in differences} == {"added", "changed"}
    assert before["digest"] != after["digest"]


def test_manifest_records_missing_root(tmp_path: Path) -> None:
    manifest = verification.capture_manifest((tmp_path / "missing",))

    assert manifest["roots"] == [{"alias": "canonical-0", "exists": False}]
    assert manifest["entries"] == {}
    assert isinstance(manifest["digest"], str)


def test_receipt_is_pass_only_when_manifest_and_commands_pass(tmp_path: Path) -> None:
    canonical = tmp_path / "canonical"
    canonical.mkdir()
    before = verification.capture_manifest((canonical,))
    after = verification.capture_manifest((canonical,))
    isolated = verification.create_isolated_environment(
        run_root=tmp_path / "verification-run",
        base_environment={"OPENETERNAL_DATA_DIR": str(canonical)},
    )

    receipt = verification.build_verification_receipt(
        goal_id="ISO-001",
        roots=isolated.roots,
        commands=[{"argv": ["synthetic"], "result": "pass"}],
        pre_manifest=before,
        post_manifest=after,
        environment=isolated.env,
    )

    assert receipt["verdict"] == "pass"
    assert receipt["canonical_manifest"]["diff_count"] == 0
    assert receipt["environment_contract"]["canonical_path_exposed_to_workload"] is False


def test_receipt_fails_on_manifest_difference(tmp_path: Path) -> None:
    canonical = tmp_path / "canonical"
    canonical.mkdir()
    before = verification.capture_manifest((canonical,))
    (canonical / "mutation.txt").write_text("mutation", encoding="utf-8")
    after = verification.capture_manifest((canonical,))
    isolated = verification.create_isolated_environment(
        run_root=tmp_path / "verification-run",
        base_environment={"OPENETERNAL_DATA_DIR": str(canonical)},
    )

    receipt = verification.build_verification_receipt(
        goal_id="ISO-001",
        roots=isolated.roots,
        commands=[{"argv": ["synthetic"], "result": "pass"}],
        pre_manifest=before,
        post_manifest=after,
        environment=isolated.env,
    )

    assert receipt["verdict"] == "fail"
    assert receipt["canonical_manifest"]["diff_count"] >= 1
