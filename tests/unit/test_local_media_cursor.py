from __future__ import annotations

import json
import os
from pathlib import Path

from openeternal.adapters.local_media.cursor import (
    RootCursor,
    _normalize_cursor_payload,
    _sanitize_seen_files,
    get_default_cursor_path,
    load_root_cursor,
    save_root_cursor,
)


def test_load_root_cursor_reads_legacy_file_index_format(tmp_path: Path) -> None:
    cursor_path = tmp_path / "cursor.json"
    cursor_path.write_text(
        json.dumps(
            {
                "roots": {
                    "D:/Photos": {
                        "last_scan_time": "2026-04-03T00:00:00Z",
                        "last_file_index": 12,
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    cursor = load_root_cursor(str(cursor_path), "D:/Photos")

    assert cursor.last_scan_time == "2026-04-03T00:00:00Z"
    assert cursor.last_file_index == 12
    assert cursor.seen_files == {}


def test_save_root_cursor_persists_seen_files(tmp_path: Path) -> None:
    cursor_path = tmp_path / "cursor.json"

    save_root_cursor(
        str(cursor_path),
        root="D:/Photos",
        last_scan_time="2026-04-03T00:00:00Z",
        last_file_index=3,
        seen_files={"D:/Photos/a.jpg": "sig-a", "D:/Photos/b.jpg": "sig-b"},
    )

    cursor = load_root_cursor(str(cursor_path), "D:/Photos")

    assert cursor.last_scan_time == "2026-04-03T00:00:00Z"
    assert cursor.last_file_index == 3
    assert cursor.seen_files == {
        "D:/Photos/a.jpg": "sig-a",
        "D:/Photos/b.jpg": "sig-b",
    }


def test_save_root_cursor_filters_pytest_temp_roots_from_runtime_state(
    tmp_path: Path,
    monkeypatch,
) -> None:
    data_dir = tmp_path / ".openeternal"
    monkeypatch.setenv("OPENETERNAL_DATA_DIR", str(data_dir))
    cursor_path = get_default_cursor_path()
    pytest_root = os.fspath(
        tmp_path / "pytest-of-user" / "pytest-12" / "test_iter_local_media" / "Photos"
    )

    save_root_cursor(
        cursor_path,
        root="D:/Photos",
        last_scan_time="2026-04-03T00:00:00Z",
        last_file_index=1,
        seen_files={"D:/Photos/a.jpg": "sig-a"},
    )
    save_root_cursor(
        cursor_path,
        root=pytest_root,
        last_scan_time="2026-04-03T00:00:00Z",
        last_file_index=1,
        seen_files={os.path.join(pytest_root, "IMG_0001.jpg"): "sig-test"},
    )

    payload = json.loads(Path(cursor_path).read_text(encoding="utf-8"))

    assert payload["roots"] == {
        "D:/Photos": {
            "last_scan_time": "2026-04-03T00:00:00Z",
            "last_file_index": 1,
            "seen_files": {"D:/Photos/a.jpg": "sig-a"},
        }
    }


def test_load_root_cursor_file_not_found_returns_default(tmp_path: Path) -> None:
    """load_root_cursor on non-existent file returns default RootCursor."""
    cursor = load_root_cursor(str(tmp_path / "missing.json"), "D:/Photos")
    assert cursor.last_scan_time is None
    assert cursor.last_file_index == 0
    assert cursor.seen_files == {}


def test_load_root_cursor_invalid_json_returns_default(tmp_path: Path) -> None:
    """load_root_cursor on malformed JSON returns default RootCursor."""
    cursor_path = tmp_path / "bad.json"
    cursor_path.write_text("not valid json{{", encoding="utf-8")
    cursor = load_root_cursor(str(cursor_path), "D:/Photos")
    assert cursor.last_scan_time is None
    assert cursor.last_file_index == 0
    assert cursor.seen_files == {}


def test_sanitize_seen_files_non_dict_returns_empty() -> None:
    """_sanitize_seen_files with non-dict input returns empty dict."""
    assert _sanitize_seen_files("not a dict", filter_test_only=False) == {}
    assert _sanitize_seen_files(None, filter_test_only=False) == {}
    assert _sanitize_seen_files([1, 2], filter_test_only=False) == {}


def test_sanitize_seen_files_filters_empty_and_non_string_keys() -> None:
    """_sanitize_seen_files filters out empty strings and non-string keys."""
    raw = {
        "valid.jpg": "sig-ok",
        "": "sig-empty-key",
        "no_value.jpg": "",
        123: "sig-int-key",
    }
    result = _sanitize_seen_files(raw, filter_test_only=False)
    assert result == {"valid.jpg": "sig-ok"}


def test_normalize_cursor_payload_non_dict_returns_empty_roots() -> None:
    """_normalize_cursor_payload with non-dict payload returns version + empty roots."""
    result = _normalize_cursor_payload("/tmp/cursor.json", "not a dict")
    assert result["version"] == 2
    assert result["roots"] == {}


def test_normalize_cursor_payload_negative_last_file_index_clamped() -> None:
    """_normalize_cursor_payload clamps negative last_file_index to 0."""
    payload = {
        "roots": {
            "D:/Photos": {
                "last_scan_time": "2026-01-01T00:00:00Z",
                "last_file_index": -5,
                "seen_files": {},
            }
        }
    }
    result = _normalize_cursor_payload("/tmp/cursor.json", payload)
    assert result["roots"]["D:/Photos"]["last_file_index"] == 0


def test_root_cursor_dataclass_defaults() -> None:
    """RootCursor dataclass has correct default values."""
    rc = RootCursor(last_scan_time=None, last_file_index=0)
    assert rc.last_scan_time is None
    assert rc.last_file_index == 0
    assert rc.seen_files == {}
