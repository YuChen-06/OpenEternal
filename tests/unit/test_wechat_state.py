"""Unit tests for wechat_chat/state.py -- state persistence and file signatures."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from openeternal.adapters.wechat_chat.state import (
    WECHAT_INGEST_STATE_VERSION,
    build_wechat_file_signature,
    build_wechat_relative_path,
    load_wechat_file_signatures,
    merge_wechat_file_signatures,
    save_wechat_file_signatures,
    select_wechat_processed_signatures,
)

# ---------------------------------------------------------------------------
# load_wechat_file_signatures
# ---------------------------------------------------------------------------


def test_load_returns_empty_dict_when_file_missing() -> None:
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "nonexistent.json")
        result = load_wechat_file_signatures(state_path=path, root="root1")
        assert result == {}


def test_load_returns_empty_dict_for_invalid_json() -> None:
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "state.json")
        path_obj = Path(path)
        path_obj.write_text("not valid json{{{", encoding="utf-8")
        result = load_wechat_file_signatures(state_path=path, root="root1")
        assert result == {}


def test_load_returns_empty_dict_for_non_dict_json() -> None:
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "state.json")
        Path(path).write_text(json.dumps([1, 2, 3]), encoding="utf-8")
        result = load_wechat_file_signatures(state_path=path, root="root1")
        assert result == {}


def test_load_returns_signatures_for_matching_root() -> None:
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "state.json")
        data = {
            "version": WECHAT_INGEST_STATE_VERSION,
            "roots": {
                "rootA": {"files": {"a.txt": "sig_a", "b.txt": "sig_b"}},
                "rootB": {"files": {"c.txt": "sig_c"}},
            },
        }
        Path(path).write_text(json.dumps(data), encoding="utf-8")
        result = load_wechat_file_signatures(state_path=path, root="rootA")
        assert result == {"a.txt": "sig_a", "b.txt": "sig_b"}


def test_load_returns_empty_for_missing_root() -> None:
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "state.json")
        data = {"version": 1, "roots": {"rootA": {"files": {"a.txt": "sig_a"}}}}
        Path(path).write_text(json.dumps(data), encoding="utf-8")
        result = load_wechat_file_signatures(state_path=path, root="rootB")
        assert result == {}


def test_load_filters_non_string_entries() -> None:
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "state.json")
        data = {
            "version": 1,
            "roots": {
                "root1": {
                    "files": {
                        "good.txt": "sig1",
                        "": "sig2",  # empty key
                        "bad.txt": 123,  # non-string value
                    }
                }
            },
        }
        Path(path).write_text(json.dumps(data), encoding="utf-8")
        result = load_wechat_file_signatures(state_path=path, root="root1")
        assert result == {"good.txt": "sig1"}


# ---------------------------------------------------------------------------
# save_wechat_file_signatures
# ---------------------------------------------------------------------------


def test_save_creates_file_and_parent_dirs() -> None:
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "sub", "deep", "state.json")
        save_wechat_file_signatures(
            state_path=path,
            root="root1",
            signatures={"a.txt": "sig1"},
        )
        assert os.path.exists(path)
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        assert data["version"] == WECHAT_INGEST_STATE_VERSION
        assert data["roots"]["root1"]["files"]["a.txt"] == "sig1"


def test_save_preserves_other_roots() -> None:
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "state.json")
        save_wechat_file_signatures(
            state_path=path,
            root="rootA",
            signatures={"a.txt": "sig_a"},
        )
        save_wechat_file_signatures(
            state_path=path,
            root="rootB",
            signatures={"b.txt": "sig_b"},
        )
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        assert "rootA" in data["roots"]
        assert "rootB" in data["roots"]
        assert data["roots"]["rootA"]["files"]["a.txt"] == "sig_a"
        assert data["roots"]["rootB"]["files"]["b.txt"] == "sig_b"


def test_save_sorts_signatures_by_key() -> None:
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "state.json")
        save_wechat_file_signatures(
            state_path=path,
            root="r1",
            signatures={"z.txt": "s1", "a.txt": "s2", "m.txt": "s3"},
        )
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        keys = list(data["roots"]["r1"]["files"].keys())
        assert keys == ["a.txt", "m.txt", "z.txt"]


def test_save_overwrites_same_root() -> None:
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "state.json")
        save_wechat_file_signatures(
            state_path=path,
            root="r1",
            signatures={"a.txt": "old_sig"},
        )
        save_wechat_file_signatures(
            state_path=path,
            root="r1",
            signatures={"a.txt": "new_sig"},
        )
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        assert data["roots"]["r1"]["files"]["a.txt"] == "new_sig"


# ---------------------------------------------------------------------------
# build_wechat_file_signature
# ---------------------------------------------------------------------------


def test_build_file_signature_contains_mtime_and_size() -> None:
    with tempfile.TemporaryDirectory() as td:
        fp = os.path.join(td, "test.txt")
        Path(fp).write_text("hello world", encoding="utf-8")
        sig = build_wechat_file_signature(Path(fp))
        parts = sig.split(":")
        assert len(parts) == 2
        assert parts[1].isdigit()  # size
        assert int(parts[0]) > 0  # mtime_ns


# ---------------------------------------------------------------------------
# build_wechat_relative_path
# ---------------------------------------------------------------------------


def test_build_relative_path_returns_relative() -> None:
    result = build_wechat_relative_path(root="/a/b", path="/a/b/c/d.txt")
    assert result == os.path.normpath("c/d.txt") or result == "c/d.txt"


def test_build_relative_path_returns_absolute_when_not_under_root() -> None:
    result = build_wechat_relative_path(root="/a/b", path="/x/y/z.txt")
    # When not relative, returns the resolved target path
    assert "z.txt" in result


# ---------------------------------------------------------------------------
# select_wechat_processed_signatures
# ---------------------------------------------------------------------------


def test_select_processed_signatures_matches_known() -> None:
    result = select_wechat_processed_signatures(
        root="/data",
        selected_paths=["/data/a.txt", "/data/b.txt"],
        current_signatures={"a.txt": "sig_a", "b.txt": "sig_b", "c.txt": "sig_c"},
    )
    assert "a.txt" in result
    assert "b.txt" in result
    assert "c.txt" not in result


def test_select_processed_signatures_skips_unknown() -> None:
    result = select_wechat_processed_signatures(
        root="/data",
        selected_paths=["/data/unknown.txt"],
        current_signatures={"a.txt": "sig_a"},
    )
    assert result == {}


# ---------------------------------------------------------------------------
# merge_wechat_file_signatures
# ---------------------------------------------------------------------------


def test_merge_prefers_processed_over_current() -> None:
    result = merge_wechat_file_signatures(
        known_signatures={"a.txt": "old"},
        current_signatures={"a.txt": "current"},
        processed_signatures={"a.txt": "processed"},
    )
    assert result["a.txt"] == "processed"


def test_merge_keeps_current_when_known_matches() -> None:
    result = merge_wechat_file_signatures(
        known_signatures={"a.txt": "same"},
        current_signatures={"a.txt": "same"},
        processed_signatures={},
    )
    assert result["a.txt"] == "same"


def test_merge_keeps_known_when_not_processed_and_not_matching() -> None:
    result = merge_wechat_file_signatures(
        known_signatures={"a.txt": "known"},
        current_signatures={"a.txt": "different"},
        processed_signatures={},
    )
    assert result["a.txt"] == "known"


def test_merge_drops_files_not_in_current() -> None:
    result = merge_wechat_file_signatures(
        known_signatures={"gone.txt": "sig"},
        current_signatures={},
        processed_signatures={},
    )
    assert "gone.txt" not in result


def test_merge_result_is_sorted() -> None:
    result = merge_wechat_file_signatures(
        known_signatures={},
        current_signatures={"z.txt": "s1", "a.txt": "s2"},
        processed_signatures={},
    )
    keys = list(result.keys())
    assert keys == sorted(keys)
