"""Unit tests for ObsidianMCPIngestAdapter

覆盖：
- ingest() 正常路径与错误路径
- _extract_files() JSON list / dict / plaintext / empty 解析
- _convert_to_evidence() 有内容 / 无内容
- check_available() 各分支
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from openeternal.adapters.obsidian.mcp_adapter import ObsidianMCPIngestAdapter

# ---------------------------------------------------------------------------
# _extract_files
# ---------------------------------------------------------------------------


class TestExtractFiles:
    def test_json_list(self) -> None:
        adapter = ObsidianMCPIngestAdapter()
        result = {"content": [{"type": "text", "text": json.dumps(["a.md", "b.md"])}]}
        assert adapter._extract_files(result) == ["a.md", "b.md"]

    def test_json_dict_files_key(self) -> None:
        adapter = ObsidianMCPIngestAdapter()
        result = {"content": [{"type": "text", "text": json.dumps({"files": ["c.md"]})}]}
        assert adapter._extract_files(result) == ["c.md"]

    def test_plaintext_newline(self) -> None:
        adapter = ObsidianMCPIngestAdapter()
        result = {"content": [{"type": "text", "text": "d.md\ne.md\n"}]}
        assert adapter._extract_files(result) == ["d.md", "e.md"]

    def test_empty_content(self) -> None:
        adapter = ObsidianMCPIngestAdapter()
        assert adapter._extract_files({"content": []}) == []

    def test_no_content_key(self) -> None:
        adapter = ObsidianMCPIngestAdapter()
        assert adapter._extract_files({}) == []

    def test_non_text_items_ignored(self) -> None:
        adapter = ObsidianMCPIngestAdapter()
        result = {"content": [{"type": "image", "data": "base64"}]}
        assert adapter._extract_files(result) == []


# ---------------------------------------------------------------------------
# _convert_to_evidence
# ---------------------------------------------------------------------------


class TestConvertToEvidence:
    def test_empty_content_returns_none(self) -> None:
        adapter = ObsidianMCPIngestAdapter()
        assert adapter._convert_to_evidence("note.md", {"content": []}) is None

    def test_no_text_items_returns_none(self) -> None:
        adapter = ObsidianMCPIngestAdapter()
        assert adapter._convert_to_evidence("note.md", {"content": [{"type": "image"}]}) is None

    def test_valid_content_returns_evidence(self) -> None:
        adapter = ObsidianMCPIngestAdapter()
        read_result = {
            "content": [{"type": "text", "text": "---\ncreated: 2026-01-01\n---\nHello"}]
        }
        with patch("openeternal.adapters.obsidian.mcp_adapter.new_evidence") as mock_ne:
            mock_ne.return_value = MagicMock()
            ev = adapter._convert_to_evidence("note.md", read_result)
            assert ev is not None
            mock_ne.assert_called_once()
            call_kw = mock_ne.call_args
            assert call_kw.kwargs["source"] == "obsidian-mcp:note.md"
            assert call_kw.kwargs["type"] == "obsidian-mcp"
            assert call_kw.kwargs["content"] == "---\ncreated: 2026-01-01\n---\nHello"


# ---------------------------------------------------------------------------
# ingest (async)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestIngest:
    async def test_no_manager_raises(self) -> None:
        adapter = ObsidianMCPIngestAdapter(mcp_manager=None)
        with pytest.raises(RuntimeError, match="MCP manager not initialized"):
            await adapter.ingest()

    async def test_list_error_raises(self) -> None:
        manager = AsyncMock()
        manager.call_tool.return_value = {"isError": True, "content": []}
        adapter = ObsidianMCPIngestAdapter(mcp_manager=manager)
        with pytest.raises(RuntimeError, match="Failed to list files"):
            await adapter.ingest()

    async def test_successful_ingest(self) -> None:
        manager = AsyncMock()
        list_result = {"content": [{"type": "text", "text": json.dumps(["note1.md"])}]}
        read_result = {"content": [{"type": "text", "text": "Hello world"}]}
        manager.call_tool.side_effect = [list_result, read_result]

        adapter = ObsidianMCPIngestAdapter(mcp_manager=manager)
        with patch("openeternal.adapters.obsidian.mcp_adapter.new_evidence") as mock_ne:
            mock_ne.return_value = MagicMock()
            result = await adapter.ingest()
            assert len(result) == 1
            assert manager.call_tool.call_count == 2

    async def test_single_file_read_error_skipped(self) -> None:
        manager = AsyncMock()
        list_result = {"content": [{"type": "text", "text": json.dumps(["bad.md", "good.md"])}]}
        good_result = {"content": [{"type": "text", "text": "Good content"}]}
        manager.call_tool.side_effect = [
            list_result,
            RuntimeError("read failed"),
            good_result,
        ]

        adapter = ObsidianMCPIngestAdapter(mcp_manager=manager)
        with patch("openeternal.adapters.obsidian.mcp_adapter.new_evidence") as mock_ne:
            mock_ne.return_value = MagicMock()
            result = await adapter.ingest()
            assert len(result) == 1

    async def test_file_read_iserror_skipped(self) -> None:
        manager = AsyncMock()
        list_result = {"content": [{"type": "text", "text": json.dumps(["bad.md"])}]}
        manager.call_tool.side_effect = [
            list_result,
            {"isError": True, "content": []},
        ]

        adapter = ObsidianMCPIngestAdapter(mcp_manager=manager)
        result = await adapter.ingest()
        assert result == []

    async def test_file_read_empty_content_skipped(self) -> None:
        manager = AsyncMock()
        list_result = {"content": [{"type": "text", "text": json.dumps(["empty.md"])}]}
        manager.call_tool.side_effect = [
            list_result,
            {"content": []},
        ]

        adapter = ObsidianMCPIngestAdapter(mcp_manager=manager)
        result = await adapter.ingest()
        assert result == []

    async def test_multiple_files_partial_failure(self) -> None:
        manager = AsyncMock()
        list_result = {"content": [{"type": "text", "text": json.dumps(["a.md", "b.md", "c.md"])}]}
        manager.call_tool.side_effect = [
            list_result,
            RuntimeError("fail a"),
            {"content": [{"type": "text", "text": "Content B"}]},
            {"content": [{"type": "text", "text": "Content C"}]},
        ]

        adapter = ObsidianMCPIngestAdapter(mcp_manager=manager)
        with patch("openeternal.adapters.obsidian.mcp_adapter.new_evidence") as mock_ne:
            mock_ne.return_value = MagicMock()
            result = await adapter.ingest()
            assert len(result) == 2


# ---------------------------------------------------------------------------
# check_available (async)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestCheckAvailable:
    async def test_no_manager(self) -> None:
        adapter = ObsidianMCPIngestAdapter(mcp_manager=None)
        assert await adapter.check_available() is False

    async def test_client_none(self) -> None:
        manager = MagicMock()
        manager.get_client.return_value = None
        adapter = ObsidianMCPIngestAdapter(mcp_manager=manager)
        assert await adapter.check_available() is False

    async def test_client_disconnected(self) -> None:
        client = MagicMock()
        client.is_connected = False
        manager = MagicMock()
        manager.get_client.return_value = client
        adapter = ObsidianMCPIngestAdapter(mcp_manager=manager)
        assert await adapter.check_available() is False

    async def test_client_connected(self) -> None:
        client = MagicMock()
        client.is_connected = True
        manager = MagicMock()
        manager.get_client.return_value = client
        adapter = ObsidianMCPIngestAdapter(mcp_manager=manager)
        assert await adapter.check_available() is True

    async def test_get_client_raises(self) -> None:
        manager = MagicMock()
        manager.get_client.side_effect = RuntimeError("connection error")
        adapter = ObsidianMCPIngestAdapter(mcp_manager=manager)
        assert await adapter.check_available() is False
