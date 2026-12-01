"""Unit tests for wechat_chat/indexer.py parsing and evidence creation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from openeternal.adapters.wechat_chat.indexer import (
    SKIP_TYPES,
    WECHAT_TYPE_MAP,
    WechatScanStats,
    _canonical_source_file,
    _parse_chatlab_json,
    _parse_chatlab_jsonl,
    _timestamp_to_iso,
    iter_wechat_chat_evidence,
    scan_wechat_db_directory,
    select_changed_wechat_files,
    select_wechat_file_batch,
)
from openeternal.adapters.wechat_chat.state import build_wechat_file_signature

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------


class TestConstants:
    def test_wechat_type_map_contains_text(self) -> None:
        assert WECHAT_TYPE_MAP[0] == "text"

    def test_skip_types_include_system(self) -> None:
        assert 14 in SKIP_TYPES  # system
        assert 15 in SKIP_TYPES  # recall

    def test_skip_types_include_transfer(self) -> None:
        assert 11 in SKIP_TYPES
        assert 12 in SKIP_TYPES


# ---------------------------------------------------------------------------
# _timestamp_to_iso
# ---------------------------------------------------------------------------


class TestTimestampToIso:
    def test_zero_timestamp(self) -> None:
        result = _timestamp_to_iso(0)
        assert result == "1970-01-01T00:00:00Z"

    def test_known_timestamp(self) -> None:
        # 2024-01-01T00:00:00 UTC = 1704067200
        result = _timestamp_to_iso(1704067200)
        assert result == "2024-01-01T00:00:00Z"

    def test_format_uses_z_suffix(self) -> None:
        result = _timestamp_to_iso(1000000000)
        assert result.endswith("Z")
        assert "T" in result


# ---------------------------------------------------------------------------
# _parse_chatlab_json
# ---------------------------------------------------------------------------


class TestParseChatlabJson:
    def test_valid_json_with_meta_and_messages(self) -> None:
        data = {
            "meta": {
                "name": "TestChat",
                "platform": "wechat",
                "type": "private",
                "ownerId": "owner123",
            },
            "messages": [
                {
                    "sender": "alice",
                    "accountName": "Alice",
                    "timestamp": 1704067200,
                    "type": 0,
                    "content": "Hello!",
                    "platformMessageId": "msg-001",
                    "isAt": False,
                    "atList": [],
                },
            ],
        }
        meta, messages = _parse_chatlab_json(data)
        assert meta.name == "TestChat"
        assert meta.platform == "wechat"
        assert meta.chat_type == "private"
        assert meta.owner_id == "owner123"
        assert len(messages) == 1
        assert messages[0].sender == "alice"
        assert messages[0].content == "Hello!"
        assert messages[0].msg_type == 0

    def test_empty_messages_list(self) -> None:
        data = {"meta": {"name": "Chat"}, "messages": []}
        meta, messages = _parse_chatlab_json(data)
        assert meta.name == "Chat"
        assert messages == []

    def test_missing_meta_uses_defaults(self) -> None:
        data = {"messages": []}
        meta, messages = _parse_chatlab_json(data)
        assert meta.name == "Unknown"
        assert meta.platform == "wechat"

    def test_members_populated(self) -> None:
        data = {
            "meta": {"name": "Group"},
            "members": [
                {"platformId": "p1", "accountName": "Alice"},
                {"platformId": "p2", "accountName": "Bob"},
            ],
            "messages": [],
        }
        meta, messages = _parse_chatlab_json(data)
        assert len(meta.members) == 2

    def test_multiple_messages(self) -> None:
        data = {
            "meta": {"name": "Chat"},
            "messages": [
                {
                    "sender": "a",
                    "content": "msg1",
                    "type": 0,
                    "timestamp": 100,
                    "platformMessageId": "m1",
                },
                {
                    "sender": "b",
                    "content": "msg2",
                    "type": 0,
                    "timestamp": 200,
                    "platformMessageId": "m2",
                },
            ],
        }
        _, messages = _parse_chatlab_json(data)
        assert len(messages) == 2


# ---------------------------------------------------------------------------
# _parse_chatlab_jsonl
# ---------------------------------------------------------------------------


class TestParseChatlabJsonl:
    def test_header_and_messages(self) -> None:
        lines = [
            json.dumps(
                {
                    "_type": "header",
                    "meta": {
                        "name": "TestChat",
                        "platform": "wechat",
                        "type": "private",
                        "ownerId": "o1",
                    },
                }
            ),
            json.dumps(
                {
                    "_type": "message",
                    "sender": "alice",
                    "accountName": "Alice",
                    "timestamp": 100,
                    "type": 0,
                    "content": "Hi",
                    "platformMessageId": "m1",
                }
            ),
        ]
        meta, messages = _parse_chatlab_jsonl(lines)
        assert meta.name == "TestChat"
        assert len(messages) == 1
        assert messages[0].content == "Hi"

    def test_member_lines_parsed(self) -> None:
        lines = [
            json.dumps(
                {"_type": "header", "meta": {"name": "Group", "type": "group", "groupId": "g1"}}
            ),
            json.dumps({"_type": "member", "platformId": "p1", "accountName": "Alice"}),
            json.dumps({"_type": "member", "platformId": "p2", "accountName": "Bob"}),
        ]
        meta, messages = _parse_chatlab_jsonl(lines)
        assert meta.group_id == "g1"
        assert len(meta.members) == 2
        assert meta.members[0]["accountName"] == "Alice"

    def test_empty_lines_skipped(self) -> None:
        lines = ["", "  ", json.dumps({"_type": "header", "meta": {"name": "C"}})]
        meta, messages = _parse_chatlab_jsonl(lines)
        assert meta.name == "C"
        assert messages == []

    def test_malformed_json_line_skipped(self) -> None:
        lines = [
            "not valid json",
            json.dumps({"_type": "header", "meta": {"name": "C"}}),
        ]
        meta, messages = _parse_chatlab_jsonl(lines)
        assert meta.name == "C"

    def test_empty_input(self) -> None:
        meta, messages = _parse_chatlab_jsonl([])
        assert meta.name == "Unknown"
        assert messages == []

    def test_group_chat_type_sets_group_id(self) -> None:
        lines = [
            json.dumps(
                {"_type": "header", "meta": {"name": "G", "type": "group", "groupId": "g123"}}
            ),
        ]
        meta, _ = _parse_chatlab_jsonl(lines)
        assert meta.group_id == "g123"

    def test_private_chat_no_group_id(self) -> None:
        lines = [
            json.dumps({"_type": "header", "meta": {"name": "P", "type": "private"}}),
        ]
        meta, _ = _parse_chatlab_jsonl(lines)
        assert meta.group_id is None


# ---------------------------------------------------------------------------
# select_wechat_file_batch
# ---------------------------------------------------------------------------


class TestSelectWechatFileBatch:
    def test_select_all(self) -> None:
        paths = ["a.json", "b.json", "c.json"]
        result = select_wechat_file_batch(paths)
        assert result == ["a.json", "b.json", "c.json"]

    def test_select_with_start_index(self) -> None:
        paths = ["a.json", "b.json", "c.json"]
        result = select_wechat_file_batch(paths, start_index=1)
        assert result == ["b.json", "c.json"]

    def test_select_with_max_files(self) -> None:
        paths = ["a.json", "b.json", "c.json"]
        result = select_wechat_file_batch(paths, max_files=2)
        assert result == ["a.json", "b.json"]

    def test_select_with_start_and_max(self) -> None:
        paths = ["a.json", "b.json", "c.json", "d.json"]
        result = select_wechat_file_batch(paths, start_index=1, max_files=2)
        assert result == ["b.json", "c.json"]

    def test_negative_start_index_raises(self) -> None:
        with pytest.raises(ValueError, match="start_index"):
            select_wechat_file_batch(["a"], start_index=-1)

    def test_max_files_zero_raises(self) -> None:
        with pytest.raises(ValueError, match="max_files"):
            select_wechat_file_batch(["a"], max_files=0)

    def test_empty_paths(self) -> None:
        assert select_wechat_file_batch([]) == []

    def test_start_index_beyond_list(self) -> None:
        assert select_wechat_file_batch(["a"], start_index=10) == []


# ---------------------------------------------------------------------------
# scan_wechat_db_directory
# ---------------------------------------------------------------------------


class TestScanWechatDbDirectory:
    def test_nonexistent_dir_returns_empty(self) -> None:
        result = scan_wechat_db_directory("/tmp/nonexistent_dir_xyz_12345")
        assert result == []

    def test_finds_json_and_jsonl_files(self, tmp_path: Path) -> None:
        (tmp_path / "chat1.json").write_text("{}")
        (tmp_path / "chat2.jsonl").write_text("")
        (tmp_path / "notes.txt").write_text("")
        result = scan_wechat_db_directory(str(tmp_path))
        assert len(result) == 2
        assert any("chat1.json" in f for f in result)
        assert any("chat2.jsonl" in f for f in result)

    def test_sorted_output(self, tmp_path: Path) -> None:
        (tmp_path / "b.json").write_text("{}")
        (tmp_path / "a.jsonl").write_text("")
        result = scan_wechat_db_directory(str(tmp_path))
        # Results should be sorted by path
        paths = [Path(f).name for f in result]
        assert paths == sorted(paths)


# ---------------------------------------------------------------------------
# iter_wechat_chat_evidence - uses real temp files
# ---------------------------------------------------------------------------


def _write_chat_json(path: Path, data: dict[str, Any]) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _write_chat_jsonl(path: Path, lines: list[str]) -> None:
    path.write_text("\n".join(lines), encoding="utf-8")


class TestIterWechatChatEvidence:
    @patch(
        "openeternal.adapters.wechat_chat.indexer.utc_now_iso", return_value="2026-05-07T00:00:00Z"
    )
    def test_text_message_produces_evidence(self, mock_time: Any, tmp_path: Path) -> None:
        chat_file = tmp_path / "chat.json"
        _write_chat_json(
            chat_file,
            {
                "chatlab": True,
                "meta": {
                    "name": "TestChat",
                    "platform": "wechat",
                    "type": "private",
                    "ownerId": "o1",
                },
                "messages": [
                    {
                        "sender": "alice",
                        "accountName": "Alice",
                        "timestamp": 1704067200,
                        "type": 0,
                        "content": "Hello!",
                        "platformMessageId": "msg-001",
                    },
                ],
            },
        )
        results = list(
            iter_wechat_chat_evidence(
                file_paths=[str(chat_file)],
                self_platform_user_ids=set(),
            )
        )
        assert len(results) == 1
        assert results[0].content == "Hello!"
        assert results[0].type == "chat_text"

    @patch(
        "openeternal.adapters.wechat_chat.indexer.utc_now_iso", return_value="2026-05-07T00:00:00Z"
    )
    def test_skip_types_not_emitted(self, mock_time: Any, tmp_path: Path) -> None:
        chat_file = tmp_path / "chat.json"
        _write_chat_json(
            chat_file,
            {
                "chatlab": True,
                "meta": {"name": "TestChat"},
                "messages": [
                    {
                        "sender": "a",
                        "content": "msg",
                        "type": 14,
                        "timestamp": 100,
                        "platformMessageId": "m1",
                    },
                    {
                        "sender": "b",
                        "content": "msg",
                        "type": 15,
                        "timestamp": 100,
                        "platformMessageId": "m2",
                    },
                ],
            },
        )
        stats = WechatScanStats()
        results = list(
            iter_wechat_chat_evidence(
                file_paths=[str(chat_file)],
                self_platform_user_ids=set(),
                stats=stats,
            )
        )
        assert results == []
        assert stats.messages_skipped == 2

    @patch(
        "openeternal.adapters.wechat_chat.indexer.utc_now_iso", return_value="2026-05-07T00:00:00Z"
    )
    def test_empty_content_skipped(self, mock_time: Any, tmp_path: Path) -> None:
        chat_file = tmp_path / "chat.json"
        _write_chat_json(
            chat_file,
            {
                "chatlab": True,
                "meta": {"name": "Chat"},
                "messages": [
                    {
                        "sender": "a",
                        "content": "",
                        "type": 0,
                        "timestamp": 100,
                        "platformMessageId": "m1",
                    },
                    {
                        "sender": "b",
                        "content": "   ",
                        "type": 0,
                        "timestamp": 100,
                        "platformMessageId": "m2",
                    },
                ],
            },
        )
        stats = WechatScanStats()
        results = list(
            iter_wechat_chat_evidence(
                file_paths=[str(chat_file)],
                self_platform_user_ids=set(),
                stats=stats,
            )
        )
        assert results == []
        assert stats.messages_skipped == 2

    def test_missing_file_increments_parse_errors(self) -> None:
        stats = WechatScanStats()
        results = list(
            iter_wechat_chat_evidence(
                file_paths=["/nonexistent/file.json"],
                self_platform_user_ids=set(),
                stats=stats,
            )
        )
        assert results == []
        assert stats.parse_errors == 1

    def test_malformed_json_increments_parse_errors(self, tmp_path: Path) -> None:
        bad_file = tmp_path / "bad.json"
        bad_file.write_text("not json", encoding="utf-8")
        stats = WechatScanStats()
        results = list(
            iter_wechat_chat_evidence(
                file_paths=[str(bad_file)],
                self_platform_user_ids=set(),
                stats=stats,
            )
        )
        assert results == []
        assert stats.parse_errors == 1

    def test_json_without_chatlab_key_skipped(self, tmp_path: Path) -> None:
        bad_file = tmp_path / "bad.json"
        _write_chat_json(bad_file, {"not_chatlab": True})
        stats = WechatScanStats()
        results = list(
            iter_wechat_chat_evidence(
                file_paths=[str(bad_file)],
                self_platform_user_ids=set(),
                stats=stats,
            )
        )
        assert results == []
        assert stats.parse_errors == 1

    @patch(
        "openeternal.adapters.wechat_chat.indexer.utc_now_iso", return_value="2026-05-07T00:00:00Z"
    )
    def test_stats_tracking(self, mock_time: Any, tmp_path: Path) -> None:
        chat_file = tmp_path / "chat.json"
        _write_chat_json(
            chat_file,
            {
                "chatlab": True,
                "meta": {"name": "Chat"},
                "messages": [
                    {
                        "sender": "a",
                        "content": "hello",
                        "type": 0,
                        "timestamp": 100,
                        "platformMessageId": "m1",
                    },
                ],
            },
        )
        stats = WechatScanStats()
        list(
            iter_wechat_chat_evidence(
                file_paths=[str(chat_file)],
                self_platform_user_ids=set(),
                stats=stats,
            )
        )
        assert stats.files_seen == 1
        assert stats.messages_total == 1
        assert stats.evidence_emitted == 1
        assert stats.messages_skipped == 0

    @patch(
        "openeternal.adapters.wechat_chat.indexer.utc_now_iso", return_value="2026-05-07T00:00:00Z"
    )
    def test_self_sender_detected(self, mock_time: Any, tmp_path: Path) -> None:
        chat_file = tmp_path / "chat.json"
        _write_chat_json(
            chat_file,
            {
                "chatlab": True,
                "meta": {"name": "Chat", "platform": "wechat"},
                "messages": [
                    {
                        "sender": "self_id",
                        "accountName": "Me",
                        "content": "hi",
                        "type": 0,
                        "timestamp": 100,
                        "platformMessageId": "m1",
                    },
                ],
            },
        )
        results = list(
            iter_wechat_chat_evidence(
                file_paths=[str(chat_file)],
                self_platform_user_ids={"self_id"},
            )
        )
        assert len(results) == 1
        assert results[0].metadata_json["sender"]["is_self"] is True

    @patch(
        "openeternal.adapters.wechat_chat.indexer.utc_now_iso", return_value="2026-05-07T00:00:00Z"
    )
    def test_jsonl_format_parsed(self, mock_time: Any, tmp_path: Path) -> None:
        chat_file = tmp_path / "chat.jsonl"
        _write_chat_jsonl(
            chat_file,
            [
                json.dumps(
                    {
                        "_type": "header",
                        "meta": {
                            "name": "GroupChat",
                            "platform": "wechat",
                            "type": "group",
                            "groupId": "g1",
                        },
                    }
                ),
                json.dumps(
                    {
                        "_type": "message",
                        "sender": "alice",
                        "accountName": "Alice",
                        "timestamp": 1704067200,
                        "type": 0,
                        "content": "Hello group!",
                        "platformMessageId": "m1",
                    }
                ),
            ],
        )
        results = list(
            iter_wechat_chat_evidence(
                file_paths=[str(chat_file)],
                self_platform_user_ids=set(),
            )
        )
        assert len(results) == 1
        assert results[0].content == "Hello group!"
        assert results[0].metadata_json["group_id"] == "g1"
        assert results[0].source.startswith("wechat:wechat:g1:")

    @patch(
        "openeternal.adapters.wechat_chat.indexer.utc_now_iso", return_value="2026-05-07T00:00:00Z"
    )
    def test_at_list_in_metadata(self, mock_time: Any, tmp_path: Path) -> None:
        chat_file = tmp_path / "chat.json"
        _write_chat_json(
            chat_file,
            {
                "chatlab": True,
                "meta": {"name": "Group"},
                "messages": [
                    {
                        "sender": "alice",
                        "content": "@bob hello",
                        "type": 0,
                        "timestamp": 100,
                        "platformMessageId": "m1",
                        "isAt": True,
                        "atList": ["bob"],
                    },
                ],
            },
        )
        results = list(
            iter_wechat_chat_evidence(
                file_paths=[str(chat_file)],
                self_platform_user_ids=set(),
            )
        )
        assert len(results) == 1
        assert results[0].metadata_json["is_at"] is True
        assert results[0].metadata_json["at_list"] == ["bob"]

    @patch(
        "openeternal.adapters.wechat_chat.indexer.utc_now_iso", return_value="2026-05-07T00:00:00Z"
    )
    def test_unknown_type_maps_to_unknown(self, mock_time: Any, tmp_path: Path) -> None:
        chat_file = tmp_path / "chat.json"
        _write_chat_json(
            chat_file,
            {
                "chatlab": True,
                "meta": {"name": "Chat"},
                "messages": [
                    {
                        "sender": "a",
                        "content": "msg",
                        "type": 999,
                        "timestamp": 100,
                        "platformMessageId": "m1",
                    },
                ],
            },
        )
        results = list(
            iter_wechat_chat_evidence(
                file_paths=[str(chat_file)],
                self_platform_user_ids=set(),
            )
        )
        assert len(results) == 1
        assert results[0].type == "chat_unknown"

    def test_multiple_files(self, tmp_path: Path) -> None:
        for i in range(3):
            _write_chat_json(
                tmp_path / f"chat{i}.json",
                {
                    "chatlab": True,
                    "meta": {"name": f"Chat{i}"},
                    "messages": [
                        {
                            "sender": "a",
                            "content": f"msg{i}",
                            "type": 0,
                            "timestamp": 100,
                            "platformMessageId": f"m{i}",
                        },
                    ],
                },
            )
        stats = WechatScanStats()
        file_paths = [str(tmp_path / f"chat{i}.json") for i in range(3)]
        results = list(
            iter_wechat_chat_evidence(
                file_paths=file_paths,
                self_platform_user_ids=set(),
                stats=stats,
            )
        )
        assert len(results) == 3
        assert stats.files_seen == 3


# ---------------------------------------------------------------------------
# WechatScanStats
# ---------------------------------------------------------------------------


class TestWechatScanStats:
    def test_default_values(self) -> None:
        stats = WechatScanStats()
        assert stats.files_seen == 0
        assert stats.messages_total == 0
        assert stats.messages_skipped == 0
        assert stats.evidence_emitted == 0
        assert stats.parse_errors == 0


# ---------------------------------------------------------------------------
# _canonical_source_file
# ---------------------------------------------------------------------------


class TestCanonicalSourceFile:
    def test_relative_to_project_root(self, tmp_path: Path) -> None:
        from openeternal.infrastructure.paths import get_data_dir

        data_dir = get_data_dir()
        test_file = data_dir / "sources" / "chat" / "wechat" / "test.json"
        result = _canonical_source_file(test_file)
        assert not Path(result).is_absolute() or ".openeternal" in result
        assert "test.json" in result

    def test_absolute_path_outside_project(self, tmp_path: Path) -> None:
        outside = tmp_path / "outside" / "file.json"
        outside.parent.mkdir(parents=True, exist_ok=True)
        outside.write_text("{}")
        result = _canonical_source_file(outside)
        assert "file.json" in result

    def test_returns_string(self) -> None:
        result = _canonical_source_file(Path("/tmp/test.json"))
        assert isinstance(result, str)


# ---------------------------------------------------------------------------
# select_changed_wechat_files
# ---------------------------------------------------------------------------


class TestSelectChangedWechatFiles:
    def test_all_files_new(self, tmp_path: Path) -> None:
        f1 = tmp_path / "a.json"
        f2 = tmp_path / "b.json"
        f1.write_text("{}")
        f2.write_text("{}")
        result = select_changed_wechat_files(
            root_dir=str(tmp_path),
            file_paths=[str(f1), str(f2)],
            known_signatures={},
        )
        assert result.changed_files == 2
        assert result.unchanged_files == 0
        assert len(result.selected_paths) == 2

    def test_all_files_unchanged(self, tmp_path: Path) -> None:
        f1 = tmp_path / "a.json"
        f1.write_text("{}")
        sig = build_wechat_file_signature(f1)
        result = select_changed_wechat_files(
            root_dir=str(tmp_path),
            file_paths=[str(f1)],
            known_signatures={"a.json": sig},
        )
        assert result.changed_files == 0
        assert result.unchanged_files == 1
        assert result.selected_paths == []

    def test_mixed_changed_and_unchanged(self, tmp_path: Path) -> None:
        f1 = tmp_path / "a.json"
        f2 = tmp_path / "b.json"
        f1.write_text("{}")
        f2.write_text("new content")
        sig_a = build_wechat_file_signature(f1)
        result = select_changed_wechat_files(
            root_dir=str(tmp_path),
            file_paths=[str(f1), str(f2)],
            known_signatures={"a.json": sig_a},
        )
        assert result.changed_files == 1
        assert result.unchanged_files == 1
        assert len(result.selected_paths) == 1
        assert "b.json" in result.selected_paths[0]

    def test_current_signatures_populated(self, tmp_path: Path) -> None:
        f1 = tmp_path / "a.json"
        f1.write_text("{}")
        result = select_changed_wechat_files(
            root_dir=str(tmp_path),
            file_paths=[str(f1)],
            known_signatures={},
        )
        assert "a.json" in result.current_signatures
        assert ":" in result.current_signatures["a.json"]

    def test_empty_file_paths(self, tmp_path: Path) -> None:
        result = select_changed_wechat_files(
            root_dir=str(tmp_path),
            file_paths=[],
            known_signatures={},
        )
        assert result.changed_files == 0
        assert result.unchanged_files == 0
        assert result.selected_paths == []

    def test_signature_mismatch_treated_as_changed(self, tmp_path: Path) -> None:
        f1 = tmp_path / "a.json"
        f1.write_text("{}")
        result = select_changed_wechat_files(
            root_dir=str(tmp_path),
            file_paths=[str(f1)],
            known_signatures={"a.json": "wrong:signature"},
        )
        assert result.changed_files == 1
        assert len(result.selected_paths) == 1
