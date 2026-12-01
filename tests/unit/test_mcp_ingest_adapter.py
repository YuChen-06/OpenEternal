"""Tests for GenericMCPIngestAdapter with mocked MCP client."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from openeternal.adapters.mcp_adapter import GenericMCPIngestAdapter
from openeternal.infrastructure.mcp.client import IngestAdapterConfig


def _make_config(
    name: str = "test-adapter",
    mcp_server: str = "test-server",
    tools: list[str] | None = None,
    batch_size: int = 10,
) -> IngestAdapterConfig:
    return IngestAdapterConfig(
        name=name,
        mcp_server=mcp_server,
        tools=tools or ["list_items"],
        batch_size=batch_size,
        description="test",
    )


def _mock_manager(
    tool_results: dict[str, dict] | None = None,
    connected: bool = True,
) -> MagicMock:
    manager = MagicMock()
    client = MagicMock()
    client.is_connected = connected
    manager.get_client.return_value = client
    if tool_results is not None:
        manager.call_tool = AsyncMock(side_effect=lambda _s, t, _a: tool_results.get(t, {"content": []}))
    else:
        manager.call_tool = AsyncMock(
            return_value={"content": [{"type": "text", "text": "hello world"}]}
        )
    return manager


class TestIngest:
    @pytest.mark.asyncio
    async def test_single_tool_single_result(self) -> None:
        config = _make_config(tools=["list_items"])
        manager = _mock_manager()
        adapter = GenericMCPIngestAdapter(config, manager)

        result = await adapter.ingest()

        assert len(result) == 1
        ev = result[0]
        assert ev.content == "hello world"
        assert ev.source.startswith("mcp:test-adapter:list_items:")
        assert ev.type == "mcp-test-adapter"
        assert ev.metadata_json["adapter"] == "test-adapter"
        assert ev.metadata_json["tool"] == "list_items"

    @pytest.mark.asyncio
    async def test_multiple_tools(self) -> None:
        config = _make_config(tools=["tool_a", "tool_b"])
        manager = _mock_manager(
            tool_results={
                "tool_a": {"content": [{"type": "text", "text": "result A"}]},
                "tool_b": {"content": [{"type": "text", "text": "result B"}]},
            }
        )
        adapter = GenericMCPIngestAdapter(config, manager)

        result = await adapter.ingest()

        assert len(result) == 2
        contents = {ev.content for ev in result}
        assert contents == {"result A", "result B"}

    @pytest.mark.asyncio
    async def test_tool_error_skips(self) -> None:
        config = _make_config(tools=["good_tool", "bad_tool"])
        manager = _mock_manager(
            tool_results={
                "good_tool": {"content": [{"type": "text", "text": "ok"}]},
                "bad_tool": {"isError": True, "error_message": "timeout", "content": []},
            }
        )
        adapter = GenericMCPIngestAdapter(config, manager)

        result = await adapter.ingest()

        assert len(result) == 1
        assert result[0].content == "ok"

    @pytest.mark.asyncio
    async def test_empty_content_skips(self) -> None:
        config = _make_config(tools=["empty_tool"])
        manager = _mock_manager(
            tool_results={"empty_tool": {"content": []}}
        )
        adapter = GenericMCPIngestAdapter(config, manager)

        result = await adapter.ingest()

        assert len(result) == 0

    @pytest.mark.asyncio
    async def test_non_text_content_skips(self) -> None:
        config = _make_config(tools=["img_tool"])
        manager = _mock_manager(
            tool_results={
                "img_tool": {"content": [{"type": "image", "data": "base64..."}]}
            }
        )
        adapter = GenericMCPIngestAdapter(config, manager)

        result = await adapter.ingest()

        assert len(result) == 0

    @pytest.mark.asyncio
    async def test_not_connected_raises(self) -> None:
        config = _make_config()
        manager = _mock_manager(connected=False)
        adapter = GenericMCPIngestAdapter(config, manager)

        with pytest.raises(RuntimeError, match="not connected"):
            await adapter.ingest()

    @pytest.mark.asyncio
    async def test_tool_exception_skips(self) -> None:
        config = _make_config(tools=["crash_tool", "ok_tool"])
        manager = MagicMock()
        client = MagicMock()
        client.is_connected = True
        manager.get_client.return_value = client
        manager.call_tool = AsyncMock(
            side_effect=[
                RuntimeError("connection lost"),
                {"content": [{"type": "text", "text": "survived"}]},
            ]
        )
        adapter = GenericMCPIngestAdapter(config, manager)

        result = await adapter.ingest()

        assert len(result) == 1
        assert result[0].content == "survived"


class TestSourceKey:
    def test_deterministic(self) -> None:
        config = _make_config()
        manager = _mock_manager()
        adapter = GenericMCPIngestAdapter(config, manager)

        key1 = adapter._make_source_key("tool", 0, "some content")
        key2 = adapter._make_source_key("tool", 0, "some content")

        assert key1 == key2

    def test_unique_for_different_content(self) -> None:
        config = _make_config()
        manager = _mock_manager()
        adapter = GenericMCPIngestAdapter(config, manager)

        key1 = adapter._make_source_key("tool", 0, "content A")
        key2 = adapter._make_source_key("tool", 0, "content B")

        assert key1 != key2

    def test_unique_for_different_tools(self) -> None:
        config = _make_config()
        manager = _mock_manager()
        adapter = GenericMCPIngestAdapter(config, manager)

        key1 = adapter._make_source_key("tool_a", 0, "same content")
        key2 = adapter._make_source_key("tool_b", 0, "same content")

        assert key1 != key2

    def test_format(self) -> None:
        config = _make_config(name="my-adapter")
        manager = _mock_manager()
        adapter = GenericMCPIngestAdapter(config, manager)

        key = adapter._make_source_key("list_items", 0, "hello")

        assert key.startswith("mcp:my-adapter:list_items:")
        parts = key.split(":")
        assert len(parts) == 4
        assert len(parts[3]) == 12  # sha256 hex truncated to 12 chars


class TestExtractTextContent:
    def test_extracts_text_items(self) -> None:
        config = _make_config()
        manager = _mock_manager()
        adapter = GenericMCPIngestAdapter(config, manager)

        result = adapter._extract_text_content(
            {"content": [{"type": "text", "text": "hello"}, {"type": "text", "text": "world"}]}
        )

        assert result == "hello\nworld"

    def test_skips_non_text(self) -> None:
        config = _make_config()
        manager = _mock_manager()
        adapter = GenericMCPIngestAdapter(config, manager)

        result = adapter._extract_text_content(
            {"content": [{"type": "image", "data": "base64"}, {"type": "text", "text": "only this"}]}
        )

        assert result == "only this"

    def test_empty_content(self) -> None:
        config = _make_config()
        manager = _mock_manager()
        adapter = GenericMCPIngestAdapter(config, manager)

        result = adapter._extract_text_content({"content": []})

        assert result == ""
