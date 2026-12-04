from __future__ import annotations

import importlib.util
import os
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_tracked_data_boundary.py"
SPEC = importlib.util.spec_from_file_location("check_tracked_data_boundary", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def _write(repo: Path, name: str, data: bytes, *, tracked: bool = True) -> Path:
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    if tracked:
        _git(repo, "add", "--force", "--", name)
    return path


@pytest.fixture
def index(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "--quiet")
    return tmp_path


@pytest.mark.parametrize(
    ("path", "category"),
    [
        (".openeternal/synthetic/state.txt", "runtime state"),
        ("mount/test_qdrant_data/synthetic.txt", "runtime state"),
        ("nested/local_media_cursor.json", "runtime state"),
        ("nested/wechat_ingest_state.json", "runtime state"),
        ("local/openeternal.log", "runtime state"),
        ("local/openeternal-2026-11-30.log", "runtime state"),
        ("separate/config.toml", "runtime state"),
        ("separate/mcp_config.json", "runtime state"),
        ("separate/people_aliases.json", "runtime state"),
        ("custom/state/source_reliability.json", "runtime state"),
        (".env", "private environment file"),
        ("web/.env.local", "private environment file"),
        (".env.example.local", "private environment file"),
        ("private/openeternal.DB", "database file or sidecar"),
        ("private/openeternal.db-wal", "database file or sidecar"),
        ("private/openeternal.sqlite3-shm", "database file or sidecar"),
        ("private/sqlite.db-journal", "database file or sidecar"),
        ("private/previous.sqlite.bak", "database file or sidecar"),
        ("private/evidence.jsonl", "evidence or claims export"),
        ("private/evidence-synthetic.csv.gz", "evidence or claims export"),
        ("private/claims.json", "evidence or claims export"),
    ],
)
def test_names_are_rejected_without_logging_name_or_value(
    index: Path, capsys: pytest.CaptureFixture[str], path: str, category: str
) -> None:
    _write(index, path, b"synthetic-private-value")
    assert gate.main(index) == 1
    result = capsys.readouterr()
    assert result.out == f"tracked data boundary: blocked\n  {category}: 1\n"
    assert result.err == ""


def test_sqlite_signature_uses_staged_bytes_and_counts_renamed_paths(
    index: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with closing(sqlite3.connect(index / "synthetic.bin")) as connection:
        connection.execute("CREATE TABLE example (value TEXT)")
        connection.execute("INSERT INTO example VALUES ('synthetic-row')")
        connection.commit()
    path = index / "synthetic.bin"
    _write(index, "directory with a tab\tinside/image.png", path.read_bytes())
    _git(index, "add", "--", "synthetic.bin")
    path.write_text("Harmless replacement not staged", encoding="utf-8")
    assert gate.main(index) == 1
    result = capsys.readouterr()
    assert result.out == "tracked data boundary: blocked\n  SQLite header: 2\n"
    assert result.err == ""


def test_untracked_data_and_unstaged_edits_are_ignored(
    index: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write(index, ".env.example", b"EXAMPLE_SETTING=placeholder")
    _write(index, "web/.env.example", b"EXAMPLE_SETTING=placeholder")
    _write(index, "tests/fixtures/sample.jsonl", b'{"value": "synthetic"}')
    _write(index, "docs/example.txt", b"SQLite format 3")
    _write(index, "private/.env", b"untracked-placeholder", tracked=False)
    _write(index, ".openeternal/store.db", gate.SQLITE_HEADER, tracked=False)
    path = _write(index, "staged.txt", b"synthetic-source")
    path.write_bytes(gate.SQLITE_HEADER)
    assert gate.main(index) == 0
    assert capsys.readouterr().out == "tracked data boundary: passed\n"


def test_missing_index_blob_is_fail_closed_and_values_are_not_logged(
    index: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write(index, "synthetic.txt", b"missing object sentinel")
    oid = subprocess.check_output(
        ["git", "rev-parse", ":synthetic.txt"], cwd=index, text=True
    ).strip()
    index.joinpath(".git", "objects", oid[:2], oid[2:]).unlink()
    assert gate.main(index) == 1
    result = capsys.readouterr()
    assert result.out == "tracked data boundary: could not verify the Git index and blobs\n"
    assert result.err == ""


@pytest.mark.parametrize(
    "suffix",
    ["db", "db3", "sqlite", "sqlite2", "sqlite3", "s3db"],
)
def test_git_ignore_keeps_common_sqlite_artifacts_out_of_staging(
    index: Path, suffix: str
) -> None:
    source = SCRIPT.parents[1] / ".gitignore"
    (index / ".gitignore").write_bytes(source.read_bytes())

    def ignored(path: str) -> bool:
        result = subprocess.run(
            [
                "git",
                "-c",
                f"core.excludesFile={os.devnull}",
                "check-ignore",
                "--quiet",
                "--no-index",
                "--",
                path,
            ],
            cwd=index,
            capture_output=True,
        )
        assert result.returncode in (0, 1), result.stderr
        return result.returncode == 0

    for variant in ("", "-journal", "-wal", "-shm"):
        assert ignored(f"custom/export/data.{suffix}{variant}")
    assert not ignored(f"tests/fixtures/documentation.{suffix}.md")
